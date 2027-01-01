"""A fish served by converse gets the scheduled upkeep too (#159).

#48 gave ``serve_http`` a background thread that calls ``engine.maintain()``.
``serve_converse`` never got it, and ``GET /growth`` told people to
``POST /re-eat``, a route the converse server did not have.
"""

import json
import signal
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from linafish import converse, http_server

SAMPLE = ("This is a sufficiently long sample passage number {} written so the "
          "crystallizer has real text to chew on and will emit a crystal.")


def _upkeep_threads():
    return {t for t in threading.enumerate() if t.name == "linafish-maintenance"}


def _wait(cond, secs=10.0):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def start(tmp_path, monkeypatch):
    """Start serve_converse with the accept loop stubbed; hand back what it built."""
    handlers = {}
    monkeypatch.setattr(signal, "signal", lambda sig, fn: handlers.update({sig: fn}))
    monkeypatch.setattr(ThreadingHTTPServer, "serve_forever", lambda self, *a, **k: None)

    def _start(**kw):
        before = _upkeep_threads()
        converse.serve_converse(name="t", state_dir=tmp_path, port=0,
                                flush_interval_secs=0, **kw)
        return converse.ConverseHandler.engine, _upkeep_threads() - before, handlers
    yield _start
    fn = handlers.get(signal.SIGTERM)
    if fn:
        with pytest.raises(SystemExit):
            fn(signal.SIGTERM, None)


def test_upkeep_thread_is_on_by_default(start):
    _, threads, _ = start()
    assert len(threads) == 1
    assert all(t.daemon for t in threads), "a failed start must not leave an upkeep-only process"


def test_zero_turns_it_off(start):
    _, threads, _ = start(re_eat_interval_hours=0)
    assert threads == set()


def test_a_cycle_writes_the_growth_file(start, tmp_path):
    engine, _, _ = start(re_eat_interval_hours=1.5 / 3600)
    engine.eat(SAMPLE.format(1), admit=False)
    assert _wait((tmp_path / "t_growth.json").exists), "no upkeep cycle ran"


def test_the_thread_ends_on_shutdown(start):
    _, threads, handlers = start()
    assert threads
    with pytest.raises(SystemExit):
        handlers[signal.SIGTERM](signal.SIGTERM, None)
    assert _wait(lambda: not any(t.is_alive() for t in threads), 5)


@pytest.mark.parametrize("module,handler", [
    (converse, "ConverseHandler"), (http_server, "FishHandler")])
def test_growth_advice_can_be_followed(module, handler, tmp_path, monkeypatch):
    """/growth says POST /re-eat; do exactly that, and /growth has an answer."""
    from linafish.engine import FishEngine
    engine = FishEngine(state_dir=tmp_path, name="t")
    engine.eat(SAMPLE.format(1), admit=False)
    cls = type("H", (getattr(module, handler),), {"engine": engine, "auth_token": None})
    server = ThreadingHTTPServer(("127.0.0.1", 0), cls)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def call(path, data=None):
        req = urllib.request.Request(base + path, data=data,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read().decode()
    try:
        assert "POST /re-eat" in call("/growth")
        assert json.loads(call("/re-eat", b"{}"))["maintained"] is True
        assert "No growth data yet" not in call("/growth")
    finally:
        server.shutdown()
        server.server_close()
