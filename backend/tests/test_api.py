from fastapi.testclient import TestClient

from app import main, quality
from app.storage import Store
from tests.sample import fixture


def test_end_to_end(tmp_path, monkeypatch):
    dates = fixture(tmp_path)
    monkeypatch.setattr(quality, "RAW", tmp_path / "raw")
    db = Store(tmp_path)
    ids = db.build(dates, 70, 2)
    assert len(ids) == 2
    assert db.build(dates, 70, 2) == ids
    assert db.query("select count(*) n from signals")[0]["n"] == 160
    monkeypatch.setattr(main, "Store", lambda: db)
    with TestClient(main.app) as client:
        path = "/api/v1/"

        def get(endpoint):
            res = client.get(path + endpoint)
            assert res.status_code == 200
            return res.json()

        assert get("calendar")["dates"] == dates[-2:]
        m = get("market/overview")
        key = m["run_id"]
        result = get("signals?run_id=" + key + "&size=2")
        assert result["total"] == m["consensus"] > 2
        assert len(result["items"]) == 2
        code = result["items"][0]["code"]
        notes = get("mentors/yeren?run_id=" + key)
        assert notes["day"] == m["date"] and len(notes["modes"]) == 13
        assert not notes["groups"] and not notes["segments"]
        assert notes["stats"]["classified"] == 0
        prefix = f"mentors/yeren/screen?run_id={key}&"
        assert get(prefix + "mode=gainers")["total"] == 50
        assert get(prefix + "mode=gainers&page=5")["total"] == 50
        assert len(get(prefix + "mode=gainers&page=5")["items"]) == 2
        assert get(prefix + "code=" + code)["items"][0]["code"] == code
        assert get(prefix + "mode=arc")["total"] == 0
        assert client.get(path + prefix + "mode=bogus").status_code == 422
        assert len(get(f"signals/{code}?run_id={key}")["bars"]) == 61
        assert len(get(f"signals/{code}?run_id={key}&continuous=true")["bars"]) == 70
        assert get("stocks/search?q=slkj")["items"]
        assert client.put(path + "watchlist/" + code).status_code == 403
        client.headers.update({"x-xingpan": "local"})
        assert client.put(path + "watchlist/" + code).json()["codes"] == [code]
        assert get("signals?run_id=" + key + "&strategy=watch")["total"] == 1
        assert get(prefix + "mode=watch")["items"][0]["code"] == code
        assert client.delete(path + "watchlist/" + code).json()["codes"] == []
        new = db.recompute(m, ["breakout"])
        assert new != key and get("market/overview")["counts"]["breakout"] == 0
        assert get("market/overview?run_id=" + key)["counts"] == m["counts"]
        assert db.build(dates, 70, 2)[-1] == new
