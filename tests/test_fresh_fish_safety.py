"""A fresh fish must survive `go -> eat -> revert`, and the revert must say what it drops (2.5, B)."""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from linafish import quickstart
from linafish.engine import FishEngine

ROOT = Path(__file__).resolve().parents[1]

DOCS = [
    "Toast the cumin seeds dry until they crackle, then grind them coarse for the stew.",
    "A sourdough starter wants flour and water at the same weight every single morning.",
    "Brown butter smells of hazelnuts once the milk solids turn amber in the pan.",
]
EXTRA = "Braised short ribs need a low oven and most of an afternoon to turn tender."


@pytest.fixture(autouse=True)
def _fake_home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("USERPROFILE", str(h))


def _folder(tmp_path):
    d = tmp_path / "docs"
    d.mkdir(exist_ok=True)
    for i, t in enumerate(DOCS):
        (d / f"n{i}.txt").write_text(t + "\n", encoding="utf-8")
    return d


def _go(tmp_path):
    sd = tmp_path / "fish"
    quickstart.go(source=str(_folder(tmp_path)), name="t", state_dir=str(sd), serve=False)
    return sd


def _extra(tmp_path):
    f = tmp_path / "extra.txt"
    f.write_text(EXTRA + "\n", encoding="utf-8")
    return f


def _eng(sd, **kw):
    return FishEngine(state_dir=sd, name="t", **kw)


def test_go_commits_with_real_message(tmp_path):
    sd = _go(tmp_path)
    h = _eng(sd).history()
    assert len(h) >= 2, h
    assert re.search(r"go: t \|.*documents", h[0]), h
    _go(tmp_path)  # nothing new -> nothing to commit
    assert len(_eng(sd).history()) == len(h)


def test_eat_path_commit_message_names_source(tmp_path):
    sd = tmp_path / "fish"
    e = _eng(sd, git_autocommit=True)
    e.eat_path(_extra(tmp_path))
    h = e.history()
    assert re.search(r"ate: .* \| \d+c \d+f \| \+\d+", h[0]), h
    assert not any(re.fullmatch(r"\w+ \d+c \d+f", l) for l in h), h


def test_revert_after_go_then_eat_keeps_go_crystals(tmp_path):
    sd = _go(tmp_path)
    post_go = len(_eng(sd).fish.crystals)
    assert post_go > 0
    _eng(sd, git_autocommit=True).eat_path(_extra(tmp_path))
    assert len(_eng(sd).fish.crystals) > post_go
    r = _eng(sd).revert("HEAD")
    assert r["success"], r
    assert len(_eng(sd).fish.crystals) == post_go


def test_revert_preview_reports_removed_count_and_empty_warning(tmp_path, capsys):
    sd = _go(tmp_path)
    post_go = len(_eng(sd).fish.crystals)
    _eng(sd, git_autocommit=True).eat_path(_extra(tmp_path))
    total = len(_eng(sd).fish.crystals)
    p = _eng(sd).revert_preview("HEAD")
    assert p["crystals_total"] == total
    assert p["crystals_removed"] == total - post_go
    assert p["subject"].startswith("ate:")
    # master's shape: no go commit, the eat is the only content commit
    sd2 = tmp_path / "fish2"
    _eng_sd2 = FishEngine(state_dir=sd2, name="t", git_autocommit=True)
    _eng_sd2.eat_path(_extra(tmp_path))
    p2 = FishEngine(state_dir=sd2, name="t").revert_preview("HEAD")
    assert p2["crystals_removed"] == p2["crystals_total"] > 0
    from linafish.__main__ import cmd_revert
    cmd_revert(argparse.Namespace(ref="HEAD", yes=True, name="t", state_dir=str(sd2)))
    assert "THE FISH WILL BE EMPTY" in capsys.readouterr().out


def test_revert_cli_prompt_names_subject(tmp_path, capsys, monkeypatch):
    sd = _go(tmp_path)
    _eng(sd, git_autocommit=True).eat_path(_extra(tmp_path))
    from linafish.__main__ import cmd_revert
    monkeypatch.setattr("builtins.input", lambda *_: "n")
    with pytest.raises(SystemExit) as ei:
        cmd_revert(argparse.Namespace(ref="HEAD", yes=False, name="t", state_dir=str(sd)))
    assert ei.value.code == 1
    out = capsys.readouterr().out
    assert 'This will undo: "ate:' in out and "removes" in out
    assert "EMPTY" not in out


def test_revert_discovers_the_fish_without_n(tmp_path):
    sd = _go(tmp_path)
    post_go = len(_eng(sd).fish.crystals)
    _eng(sd, git_autocommit=True).eat_path(_extra(tmp_path))
    from linafish import __main__ as m
    assert m._resolve_engine(argparse.Namespace(name=None, state_dir=str(sd))).name == "t"
    env = {**os.environ, "HOME": str(tmp_path / "home"), "USERPROFILE": str(tmp_path / "home"), "PYTHONPATH": str(ROOT)}
    r = subprocess.run([sys.executable, "-m", "linafish", "revert", "-y", "--state-dir", str(sd)],
                       env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "removes" in r.stdout
    assert len(_eng(sd).fish.crystals) == post_go


def _git(sd, *a):
    return subprocess.run(["git", *a], cwd=sd, capture_output=True, text=True).stdout


def test_revert_preview_rewrite_commit_is_not_an_empty_fish(tmp_path, capsys):
    """A +N -N rewrite of the crystals file (revectorize/compact shape) removes nothing."""
    sd = _go(tmp_path)
    e = _eng(sd)
    cf = Path(sd) / "t_crystals.jsonl"
    lines = cf.read_text(encoding="utf-8").splitlines()
    assert lines
    cf.write_text("\n".join(l + " " for l in lines) + "\n", encoding="utf-8")  # same count, new bytes
    e._git_commit("revectorize-like rewrite")
    p = _eng(sd).revert_preview("HEAD")
    assert p["crystals_removed"] == 0, p
    from linafish.__main__ import cmd_revert
    monkey_in = argparse.Namespace(ref="HEAD", yes=True, name="t", state_dir=str(sd))
    cmd_revert(monkey_in)
    assert "EMPTY" not in capsys.readouterr().out


def test_go_noop_leaves_tree_clean_and_revert_keeps_go(tmp_path):
    sd = _go(tmp_path)
    post_go = len(_eng(sd).fish.crystals)
    n_hist = len(_eng(sd).history())
    _go(tmp_path)  # nothing new
    assert _git(sd, "status", "--porcelain").strip() == "", _git(sd, "status", "--porcelain")
    assert len(_eng(sd).history()) == n_hist
    _eng(sd, git_autocommit=True).eat_path(_extra(tmp_path))
    assert _eng(sd).revert("HEAD")["success"]
    assert len(_eng(sd).fish.crystals) == post_go


def test_go_incremental_rerun_with_one_new_doc_commits_once(tmp_path):
    sd = _go(tmp_path)
    n_hist = len(_eng(sd).history())
    (tmp_path / "docs" / "n9.txt").write_text(EXTRA + "\n", encoding="utf-8")
    _go(tmp_path)
    h = _eng(sd).history()
    assert len(h) == n_hist + 1, h
    assert re.search(r"go: t \| .* 1 new passages", h[0]), h


def test_eat_many_counts_skipped_duplicates(tmp_path):
    e = FishEngine(state_dir=tmp_path / "sd", name="t", dedupe=True)
    r = e.eat_many([DOCS[0], DOCS[0]], source="x")
    assert r["crystals_added"] == 1 and r["skipped_duplicates"] == 1, r
