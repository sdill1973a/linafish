"""A damaged growth record must not stop a fish from starting."""

import json
import os

import pytest

from linafish.engine import FishEngine


def _with_record(tmp_path):
    e = FishEngine(state_dir=tmp_path, name="t")
    e.maintain()
    return tmp_path / "t_growth.json"


def _aside(tmp_path):
    return list(tmp_path.glob("t_growth.json.unreadable-*"))


@pytest.mark.parametrize("damage", [
    lambda b: b[:len(b) // 2],                       # cut off mid-write
    lambda b: b"",
    lambda b: b"[]",
    lambda b: b"\xff\xfe\x00",
    lambda b: b'{"snapshots": [{"no_such_field": 1}]}',
])
def test_engine_starts_keeps_the_bad_file_and_records_again(tmp_path, damage):
    path = _with_record(tmp_path)
    bad = damage(path.read_bytes())
    path.write_bytes(bad)

    e = FishEngine(state_dir=tmp_path, name="t")

    assert e.tracker.snapshots == []
    assert [p.read_bytes() for p in _aside(tmp_path)] == [bad]
    e.maintain()
    assert len(json.loads(path.read_text())["snapshots"]) == 1


def test_a_good_record_is_left_alone(tmp_path):
    path = _with_record(tmp_path)
    before = path.read_bytes()
    assert len(FishEngine(state_dir=tmp_path, name="t").tracker.snapshots) == 1
    assert path.read_bytes() == before and _aside(tmp_path) == []


def test_a_save_stopped_before_the_swap_leaves_the_old_record_whole(tmp_path, monkeypatch):
    path = _with_record(tmp_path)
    before = path.read_bytes()
    tracker = FishEngine(state_dir=tmp_path, name="t").tracker
    tracker.snapshots.append(tracker.snapshots[-1])

    def stopped(*a):
        raise OSError("stopped here")
    monkeypatch.setattr(os, "replace", stopped)
    with pytest.raises(OSError, match="stopped here"):
        tracker.save(path)
    assert path.read_bytes() == before
    assert not list(tmp_path.glob("t_growth.json.tmp*"))
