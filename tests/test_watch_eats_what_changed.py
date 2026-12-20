"""watch adds what is new in a saved file, not the whole file again (#54)."""
import os
from types import SimpleNamespace

import pytest

from linafish import __main__ as cli

ONE = "The garden needs water and the tomato plants need string before the weekend storm."
TWO = "Her sister baked rye bread on Sunday and left two loaves by the kitchen window."
THREE = "The engine coughed twice on the hill and the mechanic blamed the old fuel pump."


def _watch(monkeypatch, capsys, src, fish, *steps):
    """Run watch for real; each step happens during one wait, then Ctrl+C."""
    import time
    steps, clock = list(steps), [2_000_000_000]

    real_sleep = time.sleep

    def wait(seconds):
        if seconds != 1:                    # not the loop under test: subprocess sleeps too while git runs
            return real_sleep(seconds)
        if not steps:
            raise KeyboardInterrupt
        f, text = steps.pop(0)
        f.write_bytes(text) if isinstance(text, bytes) else f.write_text(text, encoding="utf-8")
        clock[0] += 10
        os.utime(f, (clock[0], clock[0]))

    monkeypatch.setattr(time, "sleep", wait)
    cli.cmd_watch(SimpleNamespace(source=str(src), state_dir=str(fish), name="t", interval=1))
    texts = [l for l in (fish / "t_crystals.jsonl").read_text(encoding="utf-8").splitlines()]
    return capsys.readouterr().out, texts


def test_a_journal_that_grows_is_not_eaten_again(tmp_path, monkeypatch, capsys):
    src = tmp_path / "src"
    src.mkdir()
    day = src / "day.md"
    entries = [f"## Day {i}\n\n" + " ".join(f"{t} That was day {i}, part {j}." for j in range(12))
               for i, t in enumerate((ONE, TWO, THREE), 1)]
    day.write_text(entries[0], encoding="utf-8")
    grown = "\n\n".join(entries[:2])
    out, rows = _watch(monkeypatch, capsys, src, tmp_path / "fish",
                       (day, entries[0]),                      # saved, nothing changed
                       (day, grown),                           # a new entry
                       (src / "new.md", entries[2]))           # a new file
    for i in (1, 2, 3):
        assert sum(f"That was day {i}, part 0." in r for r in rows) == 1, (i, out)
    assert "+0 new" in out and "already held" in out


def test_a_file_that_cannot_be_eaten_is_named_and_the_watch_goes_on(tmp_path, monkeypatch, capsys):
    from linafish.engine import FishEngine
    real = FishEngine.eat_path

    def eat_path(self, path, **k):
        if path.name == "bad.md":
            raise OSError("locked by another program")
        return real(self, path, **k)

    monkeypatch.setattr(FishEngine, "eat_path", eat_path)
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.md").write_text(ONE, encoding="utf-8")
    out, rows = _watch(monkeypatch, capsys, src, tmp_path / "fish", (src / "bad.md", TWO), (src / "c.md", THREE))
    assert "could NOT eat bad.md: locked by another program" in out
    assert len(rows) == 2 and any("fuel pump" in r for r in rows)


def _listen(monkeypatch, capsys, src, fish, *steps):
    from linafish import listener as mod
    from linafish.engine import FishEngine
    e = FishEngine(state_dir=fish, name="t", git_autocommit=False, dedupe=True)
    ear = mod.FishListener(e)
    steps, clock = list(steps), [2_000_000_000]

    real_sleep = mod.time.sleep

    def wait(seconds):
        if seconds != 1:                    # not the loop under test: subprocess sleeps too while git runs
            return real_sleep(seconds)
        if not steps:
            ear.running = False
            return
        f, text = steps.pop(0)
        f.write_text(text, encoding="utf-8")
        clock[0] += 10
        os.utime(f, (clock[0], clock[0]))

    monkeypatch.setattr(mod.time, "sleep", wait)
    ear.listen_folder(str(src), interval=1)
    return capsys.readouterr().out, [c.text for c in e.fish.crystals]


def test_listen_folder_hears_what_was_added_at_the_end(tmp_path, monkeypatch, capsys):
    """The repeat check read the first 500 characters, so a journal that grew at the end looked like a repeat."""
    src = tmp_path / "src"
    src.mkdir()
    day = src / "day.md"
    entries = [f"## Day {i}\n\n" + " ".join(f"{t} That was day {i}, part {j}." for j in range(12))
               for i, t in enumerate((ONE, TWO, THREE), 1)]
    out, texts = _listen(monkeypatch, capsys, src, tmp_path / "fish",
                         *[(day, "\n\n".join(entries[:n])) for n in (1, 2, 3)])
    for i in (1, 2, 3):
        assert sum(f"That was day {i}, part 0." in t for t in texts) == 1, (i, out)
    assert "already held" in out


def test_watch_says_when_the_fish_is_full(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("LINAFISH_MAX_CRYSTALS", "1")
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.md").write_text(ONE, encoding="utf-8")
    out, rows = _watch(monkeypatch, capsys, src, tmp_path / "fish", (src / "b.md", TWO))
    assert len(rows) == 1 and "+0 new, 0 already held, 1 REFUSED at the size limit" in out


SHORT = ["I said no.", "Sat. Quiet.", "Amy called. She is well.", "He died on the fourth of May, 1998."]


@pytest.mark.parametrize("how", [_watch, _listen])
@pytest.mark.parametrize("where", ["among", "first"])
@pytest.mark.parametrize("head", ["", "## Friday\n\n"])
def test_a_short_paragraph_is_kept(tmp_path, monkeypatch, capsys, how, where, head):
    """Dropped without a word before: 20 characters or fewer by the reader, under 30 by listen."""
    src = tmp_path / "src"
    src.mkdir()
    parts = [x for s, long in zip(SHORT, (ONE, TWO, THREE, ONE + " Again.")) for x in (s, long)]
    if where == "among":
        parts = [TWO + " Early."] + parts
    _, texts = how(monkeypatch, capsys, src, tmp_path / "fish", (src / "day.md", head + "\n\n".join(parts)))
    for s in SHORT:
        assert sum(s in t for t in texts) == 1, s


def test_short_lines_join_and_marks_and_bare_headings_stay_out(tmp_path):
    from linafish.ingest import ingest_file
    f = tmp_path / "a.txt"
    f.write_text(f"No.\n\n{ONE}\n\n* * *\n\nYes.\n\n{TWO}", encoding="utf-8")
    assert [c.text for c in ingest_file(f)] == [f"No.\n\n{ONE}\n\nYes.", TWO]
    f = tmp_path / "b.md"
    f.write_text(f"# Notes\n\n## Fri\n\n{ONE}\n\n## Sat\n\nQuiet.\n\n## Sun\n\n## Mon\n\n{TWO}", encoding="utf-8")
    assert [c.text for c in ingest_file(f)] == [f"## Fri\n\n{ONE}\n\n## Sat\n\nQuiet.", f"## Mon\n\n{TWO}"]
    f = tmp_path / "c.txt"
    f.write_text("One.\n\nTwo.\n\nThree.\n\nFour.\n\nFive.", encoding="utf-8")
    assert " ".join(c.text for c in ingest_file(f)).split() == ["One.", "Two.", "Three.", "Four.", "Five."]
    f.write_text("One.\n\nTwo.", encoding="utf-8")
    assert ingest_file(f) == []                     # eat_path then takes the whole text, as before


def test_watch_says_what_changed_while_it_was_off(tmp_path, monkeypatch, capsys):
    src, fish = tmp_path / "src", tmp_path / "fish"
    src.mkdir()
    (src / "a.md").write_text(ONE, encoding="utf-8")
    out, _ = _watch(monkeypatch, capsys, src, fish)
    assert "changed since" not in out
    os.utime(src / "a.md", (1_000_000_000, 1_000_000_000))
    (src / "b.md").write_text(TWO, encoding="utf-8")
    os.utime(src / "b.md", (2_100_000_000, 2_100_000_000))
    out, rows = _watch(monkeypatch, capsys, src, fish)
    assert "1 files changed since this fish last grew" in out and f"eat {src} -n t --state-dir {fish}" in out
    assert len(rows) == 1
