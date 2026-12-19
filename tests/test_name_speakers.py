"""Naming who said it on crystals a fish already holds (linafish#127). The caller decides; nothing else moves."""
import json
import subprocess
import sys
import urllib.error

import pytest

from test_speaker import LINE, SEED, _call, _serve, fish


def ids(e):
    return {c.text: c.id for c in e.fish.crystals}


def rows(e):
    return [json.loads(x) for x in open(e.fish.crystal_log_path, encoding="utf-8") if x.strip()]


def test_two_named_one_left_and_nothing_else_moves(tmp_path):
    e = fish(tmp_path)
    before, i = rows(e), ids(e)
    r = e.name_speakers({i[SEED[0]]: "Ada", i[SEED[1]]: "Ben"})
    assert r == {"named": 2, "unchanged": 0, "kept": [], "missing": [], "ambiguous": []}
    e = fish(tmp_path)                                  # from disk
    assert [c.speaker for c in e.fish.crystals] == ["Ada", "Ben", None, None]
    after = rows(e)
    for b, a in zip(before, after):
        for k in ("id", "ts", "text", "source", "source_mind", "miv_b32", "keywords", "ache"):
            assert a.get(k) == b.get(k), k
    assert "speaker" not in after[2]


def test_a_second_run_changes_nothing(tmp_path):
    e = fish(tmp_path)
    names = {ids(e)[SEED[0]]: "Ada"}
    e.name_speakers(names)
    raw = open(e.fish.crystal_log_path, "rb").read()
    r = e.name_speakers(names)
    assert (r["named"], r["unchanged"]) == (0, 1)
    assert open(e.fish.crystal_log_path, "rb").read() == raw


def test_an_existing_speaker_is_kept_unless_told(tmp_path):
    e = fish(tmp_path)
    i = ids(e)[SEED[0]]
    e.name_speakers({i: "Ada"})
    assert e.name_speakers({i: "Ben"})["kept"] == [i] and e.fish.crystals[0].speaker == "Ada"
    assert e.name_speakers({i: "Ben"}, overwrite=True)["named"] == 1 and e.fish.crystals[0].speaker == "Ben"


def test_missing_and_ambiguous_ids_are_said(tmp_path):
    e = fish(tmp_path)
    e.fish.crystals[1].id = e.fish.crystals[0].id
    twin = e.fish.crystals[0].id
    r = e.name_speakers({twin: "Ada", "nobody": "Ada"})
    assert r["ambiguous"] == [twin] and r["missing"] == ["nobody"] and r["named"] == 0
    assert all(c.speaker is None for c in e.fish.crystals)


@pytest.mark.parametrize("blank", ["", "  ", "unknown", None])
def test_a_blank_name_changes_nothing(tmp_path, blank):
    e = fish(tmp_path)
    i = ids(e)
    with pytest.raises(ValueError):
        e.name_speakers({i[SEED[0]]: "Ada", i[SEED[1]]: blank})
    assert all(c.speaker is None for c in e.fish.crystals)


def test_dedupe_follows_the_name(tmp_path):
    e = fish(tmp_path, dedupe=True)
    e.eat(LINE, admit=False)
    e.name_speakers({ids(e)[LINE]: "Ada"})
    assert e.eat(LINE, speaker="Ada", admit=False).get("reason") == "duplicate"
    assert e.eat(LINE, speaker="Ben", admit=False)["crystals_added"] == 1


def test_a_failed_write_leaves_memory_as_the_file_is(tmp_path, monkeypatch):
    e = fish(tmp_path)

    def boom():
        raise OSError("disk full")
    monkeypatch.setattr(e.fish, "_rewrite_crystal_log", boom)
    with pytest.raises(OSError):
        e.name_speakers({ids(e)[SEED[0]]: "Ada"})
    assert e.fish.crystals[0].speaker is None


def test_eating_goes_on_after_naming(tmp_path):
    e = fish(tmp_path)
    e.name_speakers({ids(e)[SEED[0]]: "Ada"})
    e.eat(LINE, speaker="Ben", admit=False)
    assert [c.speaker for c in fish(tmp_path).fish.crystals] == ["Ada", None, None, None, "Ben"]


def test_over_http(tmp_path):
    e = fish(tmp_path)
    s, u = _serve(e)
    try:
        assert _call(u + "/speakers", {"names": {ids(e)[SEED[0]]: "Ada"}})["named"] == 1
        for bad in ({}, {"names": []}, {"names": {"x": ""}}):
            with pytest.raises(urllib.error.HTTPError) as err:
                _call(u + "/speakers", bad)
            assert err.value.code == 400
    finally:
        s.shutdown()


def test_command_line(tmp_path):
    e = fish(tmp_path / "f")
    i = ids(e)[SEED[0]]
    names = tmp_path / "names.tsv"

    def run(text):
        names.write_text(text, encoding="utf-8")
        return subprocess.run([sys.executable, "-m", "linafish", "speakers", str(names), "-n", "t",
                               "--state-dir", str(tmp_path / "f")], capture_output=True, text=True, timeout=60)
    bad = run(f"{i}\tAda\nno tab here\n")
    assert bad.returncode and "line 2" in bad.stderr and fish(tmp_path / "f").fish.crystals[0].speaker is None
    ok = run(f"{i}\tAda\n")
    assert ok.returncode == 0 and "1 named" in ok.stdout, ok.stderr
    assert fish(tmp_path / "f").fish.crystals[0].speaker == "Ada"
    assert run("nobody\tAda\n").returncode == 1
