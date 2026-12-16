"""Create a separate local database for browser tests."""

import os
import tempfile
from pathlib import Path

import uvicorn

if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="xingpan-test-") as tmp:
        os.environ["XINGPAN_DATA"] = tmp
        from app.storage import Store
        from tests.sample import fixture

        store = Store()
        store.build(fixture(Path(tmp), 480, with_limits=True), 70)
        store.conn.close()
        port = int(os.getenv("XINGPAN_TEST_PORT", "8766"))
        if port == 8765:
            raise ValueError("测试服务不可占用本机正式端口")
        uvicorn.run("app.main:app", host="127.0.0.1", port=port, access_log=False)
