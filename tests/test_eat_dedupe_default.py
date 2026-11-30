"""Bare `eat` dedupes by default; --allow-duplicates opts out (2.5, B / issue #54)."""
import os
import subprocess
import sys
from pathlib import Path

from linafish.engine import FishEngine

ROOT = Path(__file__).resolve().parents[1]
TEXT = ("Toast the cumin seeds dry until they crackle, then grind them coarse for the stew. "
        "A sourdough starter wants flour and water at the same weight every single morning.\n")


def _run(tmp_path, f, *extra):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "PYTHONPATH": str(ROOT)}
    return subprocess.run([sys.executable, "-m", "linafish", "eat", str(f), "-n", "t",
                           "--state-dir", str(tmp_path / "sd"), *extra],
                          env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300)


def _count(tmp_path):
    return len(FishEngine(state_dir=tmp_path / "sd", name="t").fish.crystals)


def _file(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text(TEXT, encoding="utf-8")
    return f


def test_bare_eat_dedupes_by_default(tmp_path):
    f = _file(tmp_path)
    assert _run(tmp_path, f).returncode == 0
    n = _count(tmp_path)
    assert n > 0
    r = _run(tmp_path, f)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _count(tmp_path) == n
    assert "already held (skipped)" in r.stdout
    assert "0 crystals added" not in r.stdout


def test_eat_allow_duplicates_opts_out(tmp_path):
    f = _file(tmp_path)
    assert _run(tmp_path, f).returncode == 0
    n = _count(tmp_path)
    assert n > 0
    assert _run(tmp_path, f, "--allow-duplicates").returncode == 0
    assert _count(tmp_path) == 2 * n


def test_eat_path_returns_skipped_duplicates(tmp_path):
    f = _file(tmp_path)
    e = FishEngine(state_dir=tmp_path / "sd", name="t", dedupe=True)
    first = e.eat_path(f)
    assert first["crystals_added"] > 0
    second = e.eat_path(f)
    assert second["crystals_added"] == 0
    assert second["skipped_duplicates"] == first["crystals_added"]
