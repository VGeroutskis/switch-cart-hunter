import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from switch_cart_hunter.web.server import CollectionHandler


@pytest.fixture
def base_url():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), CollectionHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
    srv.server_close()


def test_static_routes(base_url):
    with urllib.request.urlopen(base_url + "/static/app.css") as r:
        assert r.status == 200 and r.headers["Content-Type"] == "text/css; charset=utf-8"
    with urllib.request.urlopen(base_url + "/static/app.js") as r:
        assert r.headers["Content-Type"] == "application/javascript; charset=utf-8"
    for bad in ("/static/../db.py", "/static/%2e%2e/db.py", "/static/other.txt"):
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(base_url + bad)
        assert e.value.code == 404
