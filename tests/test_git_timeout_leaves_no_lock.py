"""A git command that times out must not leave .git/index.lock behind.

subprocess.run(timeout=...) SIGKILLs the child. A killed `git add` cannot remove
its lock, so every later commit in that fish fails until someone deletes it.
"""
import os
import subprocess
import sys

import pytest

from linafish.engine import FishEngine


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no SIGTERM to catch")
def test_timed_out_add_releases_index_lock(tmp_path):
    engine = FishEngine(state_dir=tmp_path, name="t")
    if not (tmp_path / ".git").exists():
        subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)

    # A clean filter that stalls keeps `git add` running with the lock held.
    marker = tmp_path / ".git" / "saw_lock"
    script = tmp_path / ".git" / "slow.sh"
    script.write_text(
        f'#!/bin/sh\n[ -e "{tmp_path}/.git/index.lock" ] && : > "{marker}"\nexec sleep 8\n')
    os.chmod(script, 0o755)
    subprocess.run(["git", "config", "filter.slow.clean", str(script)],
                   cwd=tmp_path, check=True)
    (tmp_path / ".gitattributes").write_text("slow.txt filter=slow\n")
    (tmp_path / "slow.txt").write_text("x\n")

    rc, _, err = engine._git_run("add", "slow.txt", timeout=2)

    assert rc == -1 and "timed out" in err
    assert marker.exists(), "the add never held the lock, so this proved nothing"
    assert not (tmp_path / ".git" / "index.lock").exists()

    (tmp_path / "after.txt").write_text("y\n")
    rc, _, err = engine._git_run("add", "after.txt")
    assert rc == 0, err
