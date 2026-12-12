"""The idle kick, proved both ways: it fires when due and stays quiet otherwise."""
import json
import subprocess
import sys

import pytest

from linafish.heart import HeartConfig, idle_wait, kick, read_idle_log, turn

T = 1_000_000.0


def write(tmp_path, body):
    (tmp_path / "heart.toml").write_text(body, encoding="utf-8")


def test_idle_wait():
    assert idle_wait(0) == 300
    assert idle_wait(2) == 420
    assert idle_wait(-5) == 300
    assert idle_wait(3, first=10, step=5) == 25


def test_defaults_without_config_and_exact_mark(tmp_path):
    turn(tmp_path, now=T)
    assert kick(tmp_path, now=T + 299) is None
    out = kick(tmp_path, now=T + 300)
    assert out == {
        "text": "idle 5 min (kick 1). Nothing asked for this. If something "
                "open is yours, do it; if not, say nothing.",
        "level": "local", "n": 1, "idle_s": 300}


def test_repeats_back_off_and_turn_resets(tmp_path):
    turn(tmp_path, now=T)
    at = T
    for n, wait in enumerate((300, 360, 420), start=1):
        assert kick(tmp_path, now=at + wait - 1) is None
        at += wait
        assert kick(tmp_path, now=at)["n"] == n
    turn(tmp_path, now=at)
    assert kick(tmp_path, now=at + 299) is None
    assert kick(tmp_path, now=at + 300)["n"] == 1


def test_log_holds_fired_kicks_only_and_beat_log_is_untouched(tmp_path):
    beat_log = tmp_path / "heart_beat_log.jsonl"
    turn(tmp_path, now=T)
    kick(tmp_path, now=T + 1)
    assert read_idle_log(tmp_path) == []
    kick(tmp_path, now=T + 300)
    assert [r["n"] for r in read_idle_log(tmp_path)] == [1]
    assert not beat_log.exists()
    beat_log.write_text("{}\n", encoding="utf-8")
    kick(tmp_path, now=T + 900)
    assert beat_log.read_text(encoding="utf-8") == "{}\n"


def test_edited_settings_are_honoured_without_a_family(tmp_path):
    write(tmp_path, '[idle]\nfirst = 10\nstep = 5\nlevel = "big"\n'
                    'prompt = "wake {n} after {minutes}"\n')
    turn(tmp_path, now=T)
    assert kick(tmp_path, now=T + 9) is None
    out = kick(tmp_path, now=T + 10)
    assert (out["text"], out["level"]) == ("wake 1 after 0", "big")
    assert kick(tmp_path, now=T + 24) is None
    assert kick(tmp_path, now=T + 25)["n"] == 2


def test_explicit_config_path(tmp_path):
    other = tmp_path / "other.toml"
    other.write_text("[idle]\nfirst = 1\n", encoding="utf-8")
    turn(tmp_path, now=T)
    assert kick(tmp_path, config_path=other, now=T + 1)["n"] == 1


@pytest.mark.parametrize("body", [
    "[idle]\nenabled = false\n",
    "[idle\n",
    'idle = "yes"\n',
    '[idle]\nenabled = "false"\n',
    '[idle]\nfirst = "soon"\n',
    "[idle]\nfirst = nan\n",
    "[idle]\nstep = -1000\n",
    '[idle]\nprompt = "{unknown}"\n',
])
def test_disabled_or_broken_config_is_quiet(tmp_path, body):
    write(tmp_path, body)
    turn(tmp_path, now=T)
    assert kick(tmp_path, now=T + 10_000) is None
    assert read_idle_log(tmp_path) == []


def test_bad_idle_table_does_not_break_the_heart_config(tmp_path):
    write(tmp_path, '[family]\nnotes = { dir = "notes" }\n[idle]\nfirst = "x"\n')
    cfg = HeartConfig(tmp_path / "heart.toml")
    assert cfg.error is None and cfg.family


def test_no_state_is_inert(tmp_path):
    assert kick(tmp_path, now=T) is None
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("body", [
    "not json", "[]", "{}", '{"since": "x", "repeats": 0}',
    '{"since": NaN, "repeats": 0}',
])
def test_corrupt_state_is_quiet(tmp_path, body):
    (tmp_path / "heart_idle.json").write_text(body, encoding="utf-8")
    assert kick(tmp_path, now=T) is None


def test_cli(tmp_path):
    def run(*extra):
        return subprocess.run(
            [sys.executable, "-m", "linafish", "kick",
             "--state-dir", str(tmp_path), *extra],
            capture_output=True, text=True, timeout=60)

    assert run().stdout == ""
    assert run("--turn").returncode == 0
    assert run().stdout == ""
    write(tmp_path, "[idle]\nfirst = 0\n")
    assert "(kick 1)" in run().stdout
    out = run("--json")
    assert out.returncode == 0 and out.stderr == ""
    # step defaults to 60, so the second kick is not due yet
    assert out.stdout == ""
    run("--turn")
    assert json.loads(run("--json").stdout)["n"] == 1
