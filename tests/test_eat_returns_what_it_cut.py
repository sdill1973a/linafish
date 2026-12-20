"""A text longer than one crystal holds is cut. Every way in says by how much (from #45)."""
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from linafish.converse import ConverseHandler
from linafish.crystallizer_v3 import MAX_CRYSTAL_TEXT
from linafish.engine import FishEngine
from linafish.http_server import FishHandler

LINE = "We mended the old boat at the river and wrote down what the water did to the rope. "
SHORT = LINE * 3
EXACT = (LINE * 600)[:MAX_CRYSTAL_TEXT]
LONG = (LINE * 600)[:MAX_CRYSTAL_TEXT + 1234]


@pytest.fixture
def engine(tmp_path):
    return FishEngine(state_dir=tmp_path, name="t", git_autocommit=False)


@pytest.mark.parametrize("text,cut", [(SHORT, None), (EXACT, None), (LONG, 1234)])
def test_eat(engine, text, cut):
    out = engine.eat(text, admit=False)
    assert out["crystals_added"] == 1
    assert out.get("chars_dropped") == cut
    assert len(engine.fish.crystals[-1].text) == len(text) - (cut or 0)


def test_a_batch_adds_them_up(engine):
    out = engine.eat_many([SHORT, LONG, "And another thing. " + LONG])
    assert out["crystals_added"] == 3
    assert out["chars_dropped"] == 1234 + 1234 + len("And another thing. ")
    assert "chars_dropped" not in engine.eat_many([SHORT + "Once more."])


@pytest.mark.parametrize("handler,path,body", [
    (ConverseHandler, "/eat", {"text": LONG, "admit": False}),
    (ConverseHandler, "/crystals", [{"text": LONG, "source": "a"}, {"text": SHORT, "source": "b"}]),
    (FishHandler, "/eat", {"text": LONG, "admit": False}),
])
def test_over_http(engine, monkeypatch, handler, path, body):
    monkeypatch.setattr(handler, "engine", engine, raising=False)
    monkeypatch.setattr(handler, "mind_name", "t", raising=False)
    monkeypatch.setattr(handler, "auth_token", None, raising=False)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}{path}", method="POST",
                                     data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        out = json.loads(urllib.request.urlopen(req, timeout=10).read())
    finally:
        srv.shutdown()
        srv.server_close()
    assert out["chars_dropped"] == 1234


def test_a_long_file_is_split_not_cut(engine, tmp_path):
    f = tmp_path / "in" / "long.txt"
    f.parent.mkdir()
    f.write_text(LONG, encoding="utf-8")
    out = engine.eat_path(f)
    assert out["crystals_added"] > 1 and "chars_dropped" not in out
