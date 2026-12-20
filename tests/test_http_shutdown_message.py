"""#55: /shutdown must not claim a supervisor that may not exist."""
import os
import threading
import urllib.request

from http.server import ThreadingHTTPServer

from linafish import http_server


class _StubEngine:
    def flush(self):
        pass

    def flush_commit(self, *a, **k):
        pass


def test_shutdown_body_does_not_promise_a_restart(monkeypatch):
    done = threading.Event()
    monkeypatch.setattr(os, "_exit", lambda code: done.set())
    monkeypatch.setattr(http_server.FishHandler, "engine", _StubEngine(), raising=False)
    server = ThreadingHTTPServer(("127.0.0.1", 0), http_server.FishHandler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/shutdown", data=b"", method="POST")
        with urllib.request.urlopen(req, timeout=5) as r:
            body = r.read().decode("utf-8")
        assert done.wait(5)
    finally:
        # the shutdown thread has called the stubbed os._exit by now
        for t in threading.enumerate():
            if t is not threading.current_thread() and isinstance(t, threading.Timer):
                t.join(5)
        server.shutdown()
        server.server_close()
    assert "nssm will restart" not in body
    assert "supervisor" in body
    body.encode("ascii")


def test_help_page_does_not_promise_a_restart(monkeypatch):
    """The endpoint list at / made the same claim the reply used to make."""
    monkeypatch.setattr(http_server.FishHandler, "engine", _StubEngine(), raising=False)
    server = ThreadingHTTPServer(("127.0.0.1", 0), http_server.FishHandler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as r:
            body = r.read().decode("utf-8")
    finally:
        server.shutdown()
        server.server_close()
    line = next(l for l in body.splitlines() if l.startswith("POST /shutdown"))
    assert "nssm" not in line.lower()
    assert "supervisor" in line
