"""An operator can see the fish grow, and see when it can't (#86)."""
import io
import json
import sys
from datetime import datetime, timedelta, timezone

import pytest

from linafish import __main__ as cli
from linafish.engine import FishEngine
from linafish.listener import FishListener

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
TEXTS = ["The garden needs water and the tomato plants need string before the weekend storm.",
         "Her sister baked rye bread on Sunday and left two loaves by the kitchen window.",
         "The engine coughed twice on the hill and the mechanic blamed the old fuel pump.",
         "We walked to the market and bought onions, rope and a blue enamel kettle."]


def _run(monkeypatch, capsys, *argv):
    monkeypatch.setattr(sys, "argv", ["linafish", *map(str, argv)])
    code = 0
    try:
        cli.main()
    except SystemExit as e:
        code = e.code or 0
    out = capsys.readouterr()
    return code, out.out, out.err


def test_growth_counts_by_age_and_names_the_newest():
    g = cli._Growth(now=NOW)
    for hours, src in ((0.05, "stdin"), (5, "a.txt"), (50, "b.txt"), (500, "c.txt")):
        g.add((NOW - timedelta(hours=hours)).isoformat(), src)
    g.add("", "no time"), g.add(None), g.add("not a time")
    assert g.line() == "grew: 1 in the last hour, 2 in the last 24 hours, 3 in the last 7 days; newest 3 minutes ago, from stdin"


def test_growth_shows_a_fish_that_stopped_and_one_with_no_times():
    g = cli._Growth(now=NOW)
    assert "unknown" in g.line()
    g.add("2026-11-20T12:00:00", "old")          # no zone on it: read as UTC
    assert g.line().startswith("grew: 0 in the last hour, 0 in the last 24 hours, 0 in the last 7 days; newest 30 days ago")


def test_doctor_says_it_and_writes_nothing(tmp_path, monkeypatch, capsys):
    e = FishEngine(state_dir=tmp_path, name="t", git_autocommit=False)
    for t in TEXTS:
        e.eat(t, source="notes")
    e.flush(commit=False)
    before = {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*") if p.is_file()}
    _, out, _ = _run(monkeypatch, capsys, "doctor", "--name", "t", "--state-dir", tmp_path)
    assert "grew: 4 in the last hour" in out and "from notes" in out
    assert {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*") if p.is_file()} == before


def test_listen_ends_with_what_landed(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n\n".join([*TEXTS[:3], TEXTS[0], "too short"]) + "\n"))
    _, out, _ = _run(monkeypatch, capsys, "listen", "stdin", "-n", "t", "--state-dir", tmp_path)
    ids = [json.loads(l)["id"] for l in (tmp_path / "t_crystals.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(ids) == 3
    assert f"landed this session: 3 crystals, last {ids[-1]}" in out
    assert "1 duplicate" in out and "1 too_short" in out


def test_listen_says_nothing_landed_and_why(tmp_path):
    e = FishEngine(state_dir=tmp_path, name="t", git_autocommit=False, max_crystals=1)
    e.eat(TEXTS[0], source="a")
    heard = FishListener(e)
    heard.feed(TEXTS[1], source="stdin")
    assert heard.landed_summary() == "landed this session: nothing"
    assert "1 ceiling" in heard.refusal_summary()


@pytest.mark.parametrize("already", [0, 2])
def test_eat_stops_at_the_ceiling_and_says_so(tmp_path, monkeypatch, capsys, already):
    fish, src = tmp_path / "fish", tmp_path / "src"
    src.mkdir()
    for i, t in enumerate(TEXTS):
        (src / f"{i}.txt").write_text(t, encoding="utf-8")
    e = FishEngine(state_dir=fish, name="t", git_autocommit=False)
    for i in range(already):
        e.eat(f"An older note, number {i}, about the harbor and the winter ice on the rails.", source="old")
    e.flush(commit=False)
    monkeypatch.setenv("LINAFISH_MAX_CRYSTALS", "2")
    code, out, err = _run(monkeypatch, capsys, "eat", src, "-n", "t", "--state-dir", fish, "-o", tmp_path / "o.md")
    held = len((fish / "t_crystals.jsonl").read_text(encoding="utf-8").splitlines())
    assert held == 2
    assert f"{4 - (2 - already)} passages REFUSED" in out + err
    assert code == (1 if already else 0)
    if not already:
        assert "2 crystals added" in out and ", last c3_" in out


def test_batches_stop_at_the_ceiling_too(tmp_path):
    e = FishEngine(state_dir=tmp_path, name="t", git_autocommit=False, max_crystals=3)
    r = e.eat_many(TEXTS)
    assert r["crystals_added"] == 3 and r["refused_at_ceiling"] == 1 and len(e.fish.crystals) == 3
    r = e.eat_many(TEXTS[:2])
    assert r["crystals_added"] == 0 and r["refused_at_ceiling"] == 2


def _go(monkeypatch, capsys, src, fish):
    from linafish.quickstart import go
    go(source=str(src), name="t", state_dir=str(fish), serve=False)
    out = capsys.readouterr().out
    return out, len((fish / "t_crystals.jsonl").read_text(encoding="utf-8").splitlines())


@pytest.mark.parametrize("n", [4, 230])            # one at a time, and the batch path from 200 up
def test_go_tells_refused_from_already_held(tmp_path, monkeypatch, capsys, n):
    src, fish = tmp_path / "src", tmp_path / "fish"
    src.mkdir()
    for i in range(n):
        (src / f"{i:03}.txt").write_text(f"Letter {i}: " + TEXTS[i % 4] + f" It was day {i} of the {i * 7} we counted.",
                                         encoding="utf-8")
    monkeypatch.setenv("LINAFISH_MAX_CRYSTALS", "3")
    out, held = _go(monkeypatch, capsys, src, fish)
    assert held == 3 and "3 new passages added; 0 already held" in out
    assert f"{n - 3} passages REFUSED" in out
    out, held = _go(monkeypatch, capsys, src, fish)     # full from the start
    assert held == 3 and "Nothing new" not in out and f"{n} passages REFUSED" in out
    monkeypatch.delenv("LINAFISH_MAX_CRYSTALS")
    out, held = _go(monkeypatch, capsys, src, fish)     # limit lifted: the refused ones come in
    assert held == n and f"{n - 3} new passages added; 3 already held" in out
    out, _ = _go(monkeypatch, capsys, src, fish)
    assert f"Nothing new — all {n} passages" in out
