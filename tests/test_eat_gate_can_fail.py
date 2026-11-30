"""Organ 3: a vectorizer exception in the eat gate used to read as 'unpredictable' (admit, silently)."""
import logging
import sys

from linafish.crystallizer_v3 import MIVectorizer
from linafish.engine import FishEngine
from test_revectorize_persists import _grown_engine

NEW = "an entirely different sentence about boats and tides and the harbour wall at dusk"


def test_vectorizer_exception_is_loud_but_admits(tmp_path, monkeypatch, caplog):
    FishEngine._degraded_warned.clear()
    eng = _grown_engine(tmp_path)

    real = MIVectorizer.vectorize

    def boom(self, text, vocab=None):
        if sys._getframe(1).f_code.co_name == "mi_ache_vector":
            return real(self, text, vocab)     # crystallization still works; only the gate's probe breaks
        raise RuntimeError("vec-broke")

    monkeypatch.setattr(MIVectorizer, "vectorize", boom)
    with caplog.at_level(logging.WARNING):
        rs = [eng.eat(NEW + f" number {i} with unique words {i}x{i}", source="t") for i in range(3)]
    assert all(r["crystals_added"] == 1 for r in rs)        # fail-open: admission unchanged
    assert all("vec-broke" in r["gate_error"] for r in rs)
    assert eng.degraded["gate_error"] == 3
    assert len([r for r in caplog.records if "gate_error" in r.getMessage()]) == 1


def test_no_vocab_fish_is_unpredictable_without_error(tmp_path):
    eng = FishEngine(state_dir=tmp_path, name="nv")
    r = eng.eat(NEW, source="t")
    assert "gate_error" not in r
    assert eng.degraded["gate_error"] == 0


def test_happy_path_gate_dict_unchanged(tmp_path):
    eng = _grown_engine(tmp_path)
    r = eng.eat(NEW, source="t")
    assert "gate_error" not in r
    assert eng.degraded["gate_error"] == 0
