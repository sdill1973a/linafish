"""#91: _acquire_lock must check whether the lock holder is alive.

A lockfile left by a crashed writer used to stall every state write for the
full timeout and then fail. A confirmed-dead holder's lock is now stolen;
a live or unknown holder is waited on exactly as before.
"""
import logging
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from linafish import crystallizer_v3 as c3


def _dead_pid():
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def test_dead_pid_lock_is_stolen(tmp_path, caplog):
    lock = str(tmp_path / "x.json.lock")
    Path(lock).write_text(f"{_dead_pid()} 2020-01-01T00:00:00+00:00\n")
    with caplog.at_level(logging.WARNING):
        t0 = time.monotonic()
        c3._acquire_lock(lock, timeout=2.0)
        elapsed = time.monotonic() - t0
    assert elapsed < 1.5
    assert Path(lock).read_text().split()[0] == str(os.getpid())
    assert "stole stale lock" in caplog.text


def test_live_pid_lock_keeps_waiting(tmp_path):
    lock = str(tmp_path / "x.json.lock")
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        body = f"{child.pid} 2020-01-01T00:00:00+00:00\n"
        Path(lock).write_text(body)
        with pytest.raises(TimeoutError) as ei:
            c3._acquire_lock(lock, timeout=0.6)
        assert "is alive" in str(ei.value)
        assert Path(lock).read_text() == body
    finally:
        child.kill()
        child.wait()


def test_empty_lockfile_is_indeterminate_and_waits(tmp_path):
    lock = str(tmp_path / "x.json.lock")
    Path(lock).write_text("")
    with pytest.raises(TimeoutError) as ei:
        c3._acquire_lock(lock, timeout=0.4)
    assert "indeterminate" in str(ei.value)
    assert Path(lock).read_text() == ""


def test_pid_alive_called_at_most_once_per_second(tmp_path, monkeypatch):
    import linafish.locks as locks
    calls = []
    monkeypatch.setattr(locks, "pid_alive", lambda pid: calls.append(pid) or True)
    lock = str(tmp_path / "x.json.lock")
    Path(lock).write_text("12345 2020-01-01T00:00:00+00:00\n")
    with pytest.raises(TimeoutError):
        c3._acquire_lock(lock, timeout=1.3)
    assert 1 <= len(calls) <= 3


def test_release_after_steal_round_trip(tmp_path):
    lock = str(tmp_path / "x.json.lock")
    Path(lock).write_text(f"{_dead_pid()} 2020-01-01T00:00:00+00:00\n")
    c3._acquire_lock(lock, timeout=2.0)
    c3._release_lock(lock)
    assert not os.path.exists(lock)
    t0 = time.monotonic()
    c3._acquire_lock(lock, timeout=2.0)
    assert time.monotonic() - t0 < 0.5
    c3._release_lock(lock)


def test_parseable_pid_with_indeterminate_liveness_waits(tmp_path, monkeypatch):
    import linafish.locks as locks
    monkeypatch.setattr(locks, "pid_alive", lambda pid: None)
    lock = tmp_path / "x.json.lock"
    body = "12345 2020-01-01T00:00:00+00:00\n"
    lock.write_text(body)
    with pytest.raises(TimeoutError) as ei:
        c3._acquire_lock(str(lock), timeout=0.4)
    assert "indeterminate" in str(ei.value)
    assert lock.read_text() == body


def test_lock_replaced_between_judge_and_remove_is_not_removed(tmp_path, monkeypatch):
    """A slow pid_alive must not let us delete a NEW holder's lock."""
    import linafish.locks as locks
    lock = tmp_path / "x.json.lock"
    lock.write_text("11111 2020-01-01T00:00:00+00:00\n")
    new_body = f"{os.getpid()} 2030-01-01T00:00:00+00:00\n"

    def slow_judge(pid):
        lock.write_text(new_body)  # another process stole + took the lock
        return False

    monkeypatch.setattr(locks, "pid_alive", slow_judge)
    with pytest.raises(TimeoutError):
        c3._acquire_lock(str(lock), timeout=0.4)
    assert lock.read_text() == new_body
