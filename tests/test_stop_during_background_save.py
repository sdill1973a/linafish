"""SIGTERM while the background flush thread is saving must still stop the daemon.

Seen 2026-12-06 on a 25K-crystal fish: the stop landed during the timer's save. The signal
handler deferred to that save, whose finally-block called sys.exit() -- on the FLUSH THREAD,
where it ends only the thread. The server kept serving until systemd's 90s SIGKILL.

Real servers in a subprocess, with the save slowed so the signal lands inside it.
"""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

CHILD = r"""
import sys, time, threading
from pathlib import Path
from linafish.engine import FishEngine
kind, state, fail = sys.argv[1], Path(sys.argv[2]), sys.argv[3] == "fail"
real = FishEngine._save_state_impl
def slow(self, commit=None):
    if threading.current_thread().name == "linafish-flush":
        print("SAVING", flush=True)
        time.sleep(2)
        if fail:
            raise OSError("planted save failure")
    return real(self, commit=commit)
FishEngine._save_state_impl = slow
init = FishEngine.__init__
def dirty(self, *a, **k):
    init(self, *a, **k)
    self._eat_count_since_save = 1          # something for the timer to save
FishEngine.__init__ = dirty
if kind == "converse":
    from linafish import converse
    converse.serve_converse(**{STATE}, flush_interval_secs=0.3)
else:
    from linafish import http_server
    http_server.serve_http(**{STATE}, flush_interval_secs=0.3)
"""


def _free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.skipif(os.name == "nt", reason="POSIX signals")
@pytest.mark.parametrize("kind", ["converse", "http"])
@pytest.mark.parametrize("outcome,code", [("ok", 0), ("fail", 1)])
def test_sigterm_mid_background_save_exits(tmp_path, kind, outcome, code):
    src = CHILD.replace("{STATE}", "dict(state_dir=state, name='t', port=%d)" % _free_port())
    p = subprocess.Popen([sys.executable, "-c", src, kind, str(tmp_path / "fish"), outcome],
                         cwd=REPO, env={**os.environ, "PYTHONPATH": str(REPO)},
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        for line in p.stdout:
            if "SAVING" in line:
                break
        else:
            pytest.fail("the flush thread never saved: " + p.stderr.read()[-2000:])
        time.sleep(0.3)
        p.send_signal(signal.SIGTERM)
        try:
            _, err = p.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            pytest.fail("still running 20s after SIGTERM")
        assert p.returncode == code, err[-2000:]
        log = subprocess.run(["git", "-C", str(tmp_path / "fish"), "log", "--oneline"],
                             capture_output=True, text=True).stdout
        assert ("shutdown" in log) == (outcome == "ok"), (log, err[-2000:])
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
