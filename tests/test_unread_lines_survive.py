"""A rewrite dropped every log line the loader could not read, and the next one overwrote the only backup (#148)."""
import glob
import json
import os
from pathlib import Path

import pytest

from linafish.engine import FishEngine
from linafish.__main__ import main

DOCS = [
    "the river runs past the old mill and the water is cold in the morning",
    "grain and olives and wine were counted at the palace stores",
    "the keeper walks the wall at night and counts the lanterns",
    "a letter arrived from the coast with news of the fleet",
    "the scribe pressed the tablet twice and sealed it with wax",
]


def _lines(path):
    return open(path, "rb").read().split(b"\n")[:-1]


@pytest.fixture
def fish(tmp_path):
    e = FishEngine(state_dir=tmp_path, name="t")
    for d in DOCS:
        e.eat(d, source="s")
    return e.fish.crystal_log_path


def _damage(log, at):
    """Cut one line in half, as a torn write does. Returns what is left of it."""
    rows = _lines(log)
    rows[at] = rows[at][:len(rows[at]) // 2]
    open(log, "wb").write(b"\n".join(rows) + b"\n")
    return rows[at]


def _load(log):
    return FishEngine(state_dir=Path(log).parent, name="t")


@pytest.mark.parametrize("at", [0, 2, -1])
def test_a_damaged_line_stays_where_it_was(fish, at):
    torn = _damage(fish, at)
    for _ in range(3):
        e = _load(fish)
        assert len(e.fish.crystals) == len(DOCS) - 1
        e.revectorize_all()
        assert _lines(fish)[at] == torn and len(_lines(fish)) == len(DOCS)
    assert len(_load(fish).fish.crystals) == len(DOCS) - 1


def test_json_that_is_not_a_crystal_stays(fish):
    rows = _lines(fish)
    rows[1:1] = [b"[1, 2]", b'{"id": "x", "couplings": [3]}']
    open(fish, "wb").write(b"\n".join(rows) + b"\n")
    _load(fish).revectorize_all()
    assert _lines(fish)[1:3] == rows[1:3]


def test_a_torn_last_line_without_its_newline(fish):
    _damage(fish, -1)
    open(fish, "r+b").truncate(os.path.getsize(fish) - 1)
    torn = open(fish, "rb").read().split(b"\n")[-1]
    e = _load(fish)
    e.revectorize_all()
    e.eat("wind moved through the orchard and the children counted apples", source="s")
    assert torn in _lines(fish)
    assert len(_load(fish).fish.crystals) == len(DOCS)


def test_a_new_basis_keeps_it_too(fish):
    """eat and re-eat adopt a basis on their own, and that rewrites the log without anyone asking."""
    torn = _damage(fish, 2)
    e = _load(fish)
    e._adopt_basis(e._candidate_vocab(), "drift")
    assert torn in _lines(fish)


def test_the_offsets_still_point_at_their_crystals(fish):
    _damage(fish, 1)
    e = _load(fish)
    e.revectorize_all()
    raw = open(fish, "rb").read()
    for c in e.fish.crystals:
        assert json.loads(raw[c._log_off:].split(b"\n")[0])["id"] == c.id


def test_a_byte_that_is_not_utf8_is_never_only_in_an_overwritten_backup(fish):
    raw = open(fish, "rb").read().replace(b"river", b"riv\xe9r", 1)
    assert b"\xe9" in raw
    open(fish, "wb").write(raw)
    for _ in range(3):
        _load(fish).revectorize_all()
    assert sum(b"\xe9" in open(p, "rb").read() for p in glob.glob(fish + "*")) == 1


def test_a_backup_with_a_crystal_the_log_lost_is_kept(fish):
    _load(fish).revectorize_all()
    lost = json.loads(_lines(fish)[3])["id"]
    rows = _lines(fish)
    open(fish, "wb").write(b"\n".join(rows[:3] + rows[4:]) + b"\n")
    for _ in range(2):
        _load(fish).revectorize_all()
    assert any(lost.encode() in open(p, "rb").read() for p in glob.glob(fish + ".bak-pre-rewrite-*"))


def test_a_whole_fish_still_has_one_backup(fish):
    for _ in range(3):
        _load(fish).revectorize_all()
    assert glob.glob(fish + ".bak*") == [fish + ".bak-pre-rewrite"]


def test_the_command_says_so(fish, capsys, monkeypatch):
    _damage(fish, 2)
    monkeypatch.setattr("sys.argv", ["linafish", "revectorize", "-n", "t", "--state-dir", os.path.dirname(fish)])
    main()
    assert "1 line(s) could not be read. They are still in the crystal log" in capsys.readouterr().out
