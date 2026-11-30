"""Organ 1: repersist_tail used to return 0 on every failure and no caller read it. The failure path must be visible."""
import builtins
import logging
import json
from pathlib import Path

from linafish.engine import FishEngine
from test_persist_after_eat import _disk

TEXTS = [
    "The river carried the lantern downstream past the old mill while the teacher wrote about memory.",
    "A compression protocol carries more with less: the key is small, the body is whole.",
    "Breakfast was eggs and coffee on the porch; the dog came home safe before noon.",
    "The harbour lights came on one by one as the ferry turned toward the quiet water.",
    "She tuned the radio until the static resolved into a voice reading weather for the plains.",
    "Granite steps led to a library where every book had been read by someone who cared.",
]


def _eng(tmp_path):
    return FishEngine(state_dir=tmp_path, name="rp")


def _skew(e, by=5):
    """Make the NEXT repersist_tail see a skewed offset (the verification must refuse)."""
    real = e.fish.repersist_tail

    def skewed(k):
        e.fish.crystals[-k]._log_off -= by
        return real(k)

    e.fish.repersist_tail = skewed


def _warnings(caplog):
    return [r for r in caplog.records if "repersist_tail" in r.getMessage()]


def test_id_mismatch_sets_reason_and_counter(tmp_path, caplog):
    FishEngine._degraded_warned.clear()
    e = _eng(tmp_path)
    for t in TEXTS[:3]:
        e.eat(t, source="test")
    assert e.degraded["repersist_tail"] == 0
    _skew(e)      # mid-line
    with caplog.at_level(logging.WARNING):
        r = e.eat(TEXTS[3], source="test")
    assert e.fish._last_repersist_reason == "unparseable_line"
    assert e.degraded["repersist_tail"] == 1
    assert r["repersisted"] is False
    assert r["crystals_added"] == 1
    assert len(_warnings(caplog)) == 1
    with caplog.at_level(logging.WARNING):
        e.eat(TEXTS[4], source="test")
    assert e.degraded["repersist_tail"] == 2
    assert len(_warnings(caplog)) == 1      # once per signature


def test_oserror_sets_reason(tmp_path, monkeypatch):
    FishEngine._degraded_warned.clear()
    e = _eng(tmp_path)
    e.eat(TEXTS[0], source="test")
    log = e.fish.crystal_log_path
    real_open = builtins.open

    def bad_open(f, mode="r", *a, **k):
        if str(f) == str(log) and mode == "r+":
            raise OSError(28, "No space left on device")
        return real_open(f, mode, *a, **k)

    monkeypatch.setattr(builtins, "open", bad_open)
    r = e.eat(TEXTS[1], source="test")
    monkeypatch.undo()
    assert e.fish._last_repersist_reason.startswith("oserror")
    assert e.degraded["repersist_tail"] == 1
    assert r["repersisted"] is False


def test_happy_path_unchanged(tmp_path):
    FishEngine._degraded_warned.clear()
    e = _eng(tmp_path)
    for t in TEXTS[:5]:
        r = e.eat(t, source="test")
        assert set(r) - {"drift"} == {"crystals_added", "total_crystals", "formations"}
        assert r.get("drift") is None or isinstance(r["drift"], dict)
    assert e.fish._last_repersist_reason is None
    assert e.degraded["repersist_tail"] == 0
    assert json.loads(e.health())["degraded"] == {k: 0 for k in
        ("repersist_tail", "revectorize_failed", "gate_error", "taste_probe_error")}
    disk = _disk(Path(tmp_path))
    assert [d["id"] for d in disk] == [c.id for c in e.fish.crystals]
    assert all(d.get("formation") for d in disk)           # the TAIL line itself carries formation
    assert any(d.get("couplings") for d in disk[-3:])


def test_id_mismatch_with_line_start_skew(tmp_path):
    FishEngine._degraded_warned.clear()
    e = _eng(tmp_path)
    for t in TEXTS[:3]:
        e.eat(t, source="test")
    prev_len = len(e.fish.crystals[-1].text)
    # land at the START of the previous crystal's line: parses fine, ids differ
    real = e.fish.repersist_tail

    def skewed(k):
        e.fish.crystals[-k]._log_off = e.fish.crystals[-k - 1]._log_off
        return real(k)

    e.fish.repersist_tail = skewed
    e.eat(TEXTS[3], source="test")
    assert e.fish._last_repersist_reason == "id_mismatch"


def test_zero_k_is_success_and_clears_reason(tmp_path):
    e = _eng(tmp_path)
    e.eat(TEXTS[0], source="test")
    e.fish._last_repersist_reason = "stale"
    assert e.fish.repersist_tail(0) == 0
    assert e.fish._last_repersist_reason is None


def test_undecodable_bytes_are_unparseable_line(tmp_path):
    e = _eng(tmp_path)
    e.eat(TEXTS[0], source="test")
    c = e.fish.crystals[-1]
    with open(e.fish.crystal_log_path, "r+b") as f:       # garbage where the tail line begins
        f.seek(c._log_off)
        f.write(b"\xff\xfe")
    assert e.fish.repersist_tail(1) == 0
    assert e.fish._last_repersist_reason == "unparseable_line"


def test_eat_many_skew_counted(tmp_path):
    FishEngine._degraded_warned.clear()
    e = _eng(tmp_path)
    e.eat(TEXTS[0], source="test")
    _skew(e)
    e.eat_many(TEXTS[1:4], source="batch")
    assert e.degraded["repersist_tail"] == 1


def test_eat_many_nothing_added_is_not_a_failure(tmp_path):
    e = _eng(tmp_path)
    e.eat_many(TEXTS[:2], source="batch")
    before = e.degraded["repersist_tail"]
    e.eat_many([], source="batch")
    assert e.degraded["repersist_tail"] == before == 0
