"""LINAFISH_LOCK_TRACE=1 records eat-lock wait/hold; off records nothing."""
import json

from linafish.engine import FishEngine

T = ("A sufficiently long sample passage number {} written so the "
     "crystallizer has real text to chew on and emit a crystal.")


def _eat(tmp_path):
    e = FishEngine(state_dir=tmp_path, name="lt", git_autocommit=False)
    for i in range(3):
        e.eat(T.format(i))
    return e


def test_trace_on_records_hold(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("LINAFISH_LOCK_TRACE", "1")
    e = _eat(tmp_path)
    lt = json.loads(e.health())["lock_trace"]
    assert lt["count"] >= 3
    assert lt["hold_ms_max"] > 0
    assert "wait_ms_avg" in lt
    assert "[lock-trace]" in capsys.readouterr().err


def test_trace_off_records_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("LINAFISH_LOCK_TRACE", raising=False)
    e = _eat(tmp_path)
    assert "lock_trace" not in json.loads(e.health())
    assert "[lock-trace]" not in capsys.readouterr().err
