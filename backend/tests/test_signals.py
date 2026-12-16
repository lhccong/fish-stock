import pandas as pd
import pytest

from app.providers import bao
from app.quality import normalize, roster
from app.research import adjusted_ratio, evaluate, percentile

days = pd.bdate_range("2025-01-01", periods=61).strftime("%Y-%m-%d").tolist()


def panel(price=10.01, volume=120):
    rows = []
    for i, d in enumerate(days):
        for code in ["600001.SH", "000001.SZ", "000002.SZ"]:
            c = price if i == 60 else 10
            rows.append(
                [
                    d,
                    code,
                    c,
                    max(c, 10),
                    9.95,
                    c,
                    10,
                    volume if i == 60 else 100,
                    1000,
                    0.01,
                    c / 10 - 1,
                    1,
                    0,
                ]
            )
    return pd.DataFrame(
        rows,
        columns=[
            "date",
            "code",
            "open",
            "high",
            "low",
            "close",
            "preclose",
            "volume",
            "amount",
            "turn",
            "pct",
            "trading",
            "st",
        ],
    )


@pytest.mark.parametrize(
    "price,volume,hits", [(10, 120, False), (10.01, 119, False), (10.01, 120, True)]
)
def test_window(price, volume, hits):
    rep = evaluate(panel(price, volume), days, {})
    assert ("breakout" in rep.stocks.hits.iloc[0]) is hits
    assert rep.details.hh10.iloc[0] == 10
    assert rep.stocks.score.iloc[0] == pytest.approx(50)
    assert rep.summary["disabled"] == ["momentum"]


def test_consensus_and_pause():
    assert evaluate(panel(), days, {}).summary["consensus"] == 3
    assert evaluate(panel(), days, {}, ["platform"]).summary["consensus"] == 3
    assert evaluate(panel(), days, {}, ["platform", "pullback"]).summary["consensus"] == 0


def test_future_and_halt():
    bars = panel()
    bars.loc[0, "trading"] = 0
    bars.loc[len(bars) - 2, "st"] = 1
    future = bars.tail(3).assign(date="2099-01-01", close=5000)
    report = evaluate(pd.concat([bars, future]), days, {})
    assert report.summary["eligible"] == 1
    pd.testing.assert_frame_equal(report.stocks, evaluate(bars, days, {}).stocks)
    with pytest.raises(ValueError):
        evaluate(bars, days[1:], {})


def test_corrected_returns():
    close = pd.DataFrame([9.31, 8.85])
    result = adjusted_ratio(close, pd.DataFrame([9.16, 8.89])) * close.to_numpy()
    assert result[1, 0] / result[0, 0] == pytest.approx(8.85 / 8.89)
    assert percentile(pd.Series([1.0, 2.0, 2.0])).tolist() == [0.0, 0.75, 0.75]


def test_invalid_rows():
    d = days[-1]
    src = {"columns": ["code", "date", "adjustflag"], "rows": [["sh.600000", d, "3"]] * 2}
    with pytest.raises(ValueError, match="重复"):
        normalize(src, d)
    with pytest.raises(ValueError, match="日期"):
        normalize(src, days[0])
    with pytest.raises(ValueError, match="不一致"):
        roster({"columns": ["code"], "rows": [["sh.600001"]]}, panel().tail(3))


def test_rate_limit_is_not_retried(tmp_path, monkeypatch):
    monkeypatch.setattr(bao, "RAW", tmp_path)
    calls = []

    class Blocked:
        error_code = "10001011"

    def api():
        calls.append(1)
        return Blocked()

    with pytest.raises(PermissionError):
        bao.fetch("test", api)
    assert len(calls) == 1 and not list(tmp_path.iterdir())


def test_dividend_cross_check():
    from app.quality import check_adjustments

    bars = panel()
    prev = bars.iloc[-6:-3]
    daily = bars.iloc[-3:].copy()
    daily.loc[daily.code == "600001.SH", "preclose"] = 9
    events = {"columns": ["code", "dividOperateDate"], "rows": []}
    with pytest.raises(ValueError, match="除权"):
        check_adjustments(prev, daily, events)
    events["rows"].append(["sh.600001", days[-1]])
    assert check_adjustments(prev, daily, events) == 1
