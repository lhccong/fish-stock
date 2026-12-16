"""Optional academic research snapshots. Never infer a seal time from daily bars."""

import argparse
import gzip
import json
import os
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(os.environ.get("XINGPAN_DATA", Path(__file__).resolve().parents[3] / "data")) / "raw"


def download_seals(dates, progress=print):
    import akshare as ak

    ROOT.mkdir(exist_ok=True, parents=True)
    for day in reversed(dates):
        path = ROOT / f"seals-{day}.json.gz"
        if path.exists():
            continue
        df = ak.stock_zt_pool_em(date=day.replace("-", ""))
        if df.empty:
            progress(f"{day} 暂无涨停明细")
            break
        keep = df[["代码", "最新价", "首次封板时间", "最后封板时间", "炸板次数", "所属行业", "总市值"]]
        payload = {
            "source": "AKShare · 东方财富",
            "date": day,
            "fetched_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),
            "rows": json.loads(keep.to_json(orient="records", force_ascii=False)),
        }
        temp = path.with_suffix(".part")
        with gzip.open(temp, "wt", encoding="utf8") as stream:
            json.dump(payload, stream, ensure_ascii=False)
        temp.replace(path)
        progress(f"{day} · {len(df)} 条涨停明细")
        time.sleep(1.2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=10)
    parser.add_argument(
        "--dates", nargs="+", type=lambda d: datetime.strptime(d, "%Y-%m-%d").date().isoformat()
    )
    args = parser.parse_args()
    download_seals(
        args.dates or sorted(p.name[5:15] for p in ROOT.glob("list-????-??-??.json.gz"))[-args.days :]
    )
