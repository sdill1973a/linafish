"""Upkeep is due by the fish's own record, not by process uptime (#161)."""

import threading
import time
from types import SimpleNamespace

import pytest

from linafish import http_server
from linafish.engine import FishEngine
from linafish.http_server import _first_maintenance_wait, _maintenance_loop

HOUR = 3600
SETTLE = http_server._MAINTENANCE_SETTLE_SECS


def _stamp(age_secs):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - age_secs))


def _fish(*stamps):
    return SimpleNamespace(tracker=SimpleNamespace(
        snapshots=[SimpleNamespace(timestamp=s) for s in stamps]))


@pytest.mark.parametrize("ages,expected", [
    ([], SETTLE),                  # never had a cycle
    ([7 * HOUR], SETTLE),          # overdue
    ([2 * HOUR], 4 * HOUR),        # waits out the rest
    ([9 * HOUR, HOUR], 5 * HOUR),  # the last one counts
    ([-50 * HOUR], 6 * HOUR),      # clock moved back
])
def test_first_wait(ages, expected):
    fish = _fish(*map(_stamp, ages))  # stamped here: at collection they would age with the suite
    assert _first_maintenance_wait(fish, 6 * HOUR) == pytest.approx(expected, abs=3)


@pytest.mark.parametrize("fish", [SimpleNamespace(tracker=None), _fish("not a date")])
def test_no_readable_record_is_due_now(fish):
    assert _first_maintenance_wait(fish, 6 * HOUR) == SETTLE


def test_settle_never_exceeds_a_short_interval():
    assert _first_maintenance_wait(_fish(), 5) == 5


def _run(engine, cond, secs=5.0):
    stop = threading.Event()
    t = threading.Thread(target=_maintenance_loop, args=(engine, stop, 6.0), daemon=True)
    t.start()
    end = time.time() + secs
    while time.time() < end and not cond():
        time.sleep(0.02)
    stop.set()
    t.join(timeout=5)
    assert not t.is_alive()


def test_restarted_server_runs_the_overdue_cycle_once(tmp_path, monkeypatch):
    """Through disk: the record is written by one engine and read by the next."""
    monkeypatch.setattr(http_server, "_MAINTENANCE_SETTLE_SECS", 0.05)
    first = FishEngine(state_dir=tmp_path, name="t")
    first.maintain()
    first.tracker.snapshots[-1].timestamp = _stamp(7 * HOUR)
    first.tracker.save(tmp_path / "t_growth.json")

    second = FishEngine(state_dir=tmp_path, name="t")
    assert len(second.tracker.snapshots) == 1
    _run(second, lambda: False, secs=1.0)
    assert len(second.tracker.snapshots) == 2, "one cycle, then a full interval"

    third = FishEngine(state_dir=tmp_path, name="t")
    _run(third, lambda: False, secs=0.5)
    assert len(third.tracker.snapshots) == 2, "a fresh record must not run again"


def test_a_cycle_skipped_during_a_save_is_tried_again_soon(monkeypatch):
    monkeypatch.setattr(http_server, "_MAINTENANCE_SETTLE_SECS", 0.05)
    calls = []
    engine = _fish()
    engine._save_in_progress = True
    engine.maintain = lambda: calls.append(1) or {"maintained": False}
    threading.Timer(0.3, lambda: setattr(engine, "_save_in_progress", False)).start()
    _run(engine, lambda: calls)
    assert calls


def test_a_failing_cycle_waits_the_full_interval(monkeypatch):
    monkeypatch.setattr(http_server, "_MAINTENANCE_SETTLE_SECS", 0.05)
    calls = []
    engine = _fish()

    def boom():
        calls.append(1)
        raise RuntimeError("x")
    engine.maintain = boom
    _run(engine, lambda: False, secs=0.6)
    assert len(calls) == 1
