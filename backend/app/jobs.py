import argparse
import subprocess
from datetime import date
from pathlib import Path
from threading import Lock, Thread
from uuid import uuid4

from filelock import Timeout

from .providers.bao import RAW, cutoff, download, now, read, repair_adjustments
from .providers.intel import collect
from .quality import check
from .storage import Store


def local_dates(end, days):
    path = RAW / f"dates-{end}-{days}.json.gz"
    if not path.exists():
        raise ValueError("没有该区间的本地日历，请先更新数据")
    return [d for d, t in read(path)["rows"] if t == "1"][-days:]


class Jobs:
    def __init__(self, store):
        self.db = store
        self.active = None
        self.lock = Lock()
        self.collection = Lock()
        store.query(
            "update jobs set status='failed',message='上次进程中断，可重新更新' where status='running'"
        )

    def start(self, kind, params):
        with self.lock:
            if self.active:
                return self.active
            key = uuid4().hex
            self.active = key
            self.record(key, "running", "正在准备任务")
            Thread(target=self.run, args=(key, kind, params), daemon=True).start()
            return key

    def record(self, key, status, message):
        self.db.query(
            "insert or replace into jobs values (?,?,?,?)", [key, status, message, now().isoformat()]
        )

    def run(self, key, kind, params):
        with self.collection:
            self._run(key, kind, params)

    def _run(self, key, kind, params):
        def report(msg):
            self.record(key, "running", msg)

        try:
            if kind == "intel":
                m = self.db.meta(params.run_id)
                issues = collect([m["date"]], params.kinds, report, True)
                if issues:
                    raise ValueError(" / ".join(issues))
                ids = [params.run_id]
            elif kind == "sync":
                days = params.days
                publish = min(params.publish, days - 60)
                dates = download(params.end, days, publish, report, params.refresh)
                missing = [
                    d for d in dates[-(publish + 1) :] if not (RAW / f"seals-{d}.json.gz").exists()
                ]
                if params.seals and missing:
                    report("补充东方财富近期封板时点（可选）")
                    try:
                        subprocess.run(
                            [
                                "uv",
                                "run",
                                "--no-project",
                                "--python",
                                "3.11",
                                "--with",
                                "akshare==1.20.78",
                                "python",
                                "-m",
                                "app.providers.seals",
                                "--dates",
                                *missing,
                            ],
                            cwd=Path(__file__).resolve().parents[1],
                            check=True,
                            timeout=60,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                        )
                    except (OSError, subprocess.SubprocessError):
                        report("封板明细不可用，继续计算日线")
                ids = self.db.build(dates, days, publish, report, repair_adjustments=repair_adjustments)
                if params.intel:
                    try:
                        collect(dates[-publish:], params.intel, report)
                    except (Timeout, OSError):
                        report("可选快照未更新，收盘结果已保留")
            else:
                old = self.db.meta(params.run_id)
                ids = [self.db.recompute(old, params.disabled, report)]
            self.record(key, "success", ids[-1])
        except Timeout:
            self.record(key, "failed", "另一个采集进程正在运行，请稍后更新")
        except Exception as e:  # noqa: BLE001 - surface unexpected background errors to the local operator
            self.record(key, "failed", str(e)[:260])
        finally:
            with self.lock:
                self.active = None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="本地行情数据管理")
    parser.add_argument("action", choices=["check", "sync", "build"])
    parser.add_argument("--end", type=date.fromisoformat, default=cutoff())
    parser.add_argument("--days", type=int, default=90)
    parser.add_argument("--publish", type=int, default=10)
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    if args.action == "check":
        print(check(args.end.isoformat()))
    else:
        if args.action == "sync":
            dates = download(args.end, args.days, args.publish, refresh=args.refresh)
        else:
            dates = local_dates(args.end, args.days)
        db = Store()
        ids = db.build(
            dates,
            args.days,
            args.publish,
            repair_adjustments=repair_adjustments if args.action == "sync" else None,
        )
        print("已发布", len(ids), "个收盘快照", ids[-1])
