"""Organ 2: revectorize_all swallowed per-crystal failures and reported success."""
import argparse
import pytest

from linafish.crystallizer_v3 import MIVectorizer
from linafish.engine import FishEngine
from linafish import __main__ as cli
from test_revectorize_persists import _grown_engine, DOCS

BAD = DOCS[1]


def _patch_bad(monkeypatch):
    real = MIVectorizer.mi_ache_vector

    def fake(self, text, vocab=None):
        if text == BAD:
            raise ValueError("boom-vec")
        return real(self, text, vocab)

    monkeypatch.setattr(MIVectorizer, "mi_ache_vector", fake)


def test_per_crystal_failure_is_counted(tmp_path, monkeypatch):
    FishEngine._degraded_warned.clear()
    eng = _grown_engine(tmp_path)
    before = {c.text: list(c.mi_vector) for c in eng.fish.crystals}
    _patch_bad(monkeypatch)
    out = eng.revectorize_all(vocab_size=24)
    assert out["revectorized"] is True
    assert out["failed"] == 1
    assert "boom-vec" in out["first_error"]
    assert eng.degraded["revectorize_failed"] == 1
    after = {c.text: list(c.mi_vector) for c in eng.fish.crystals}
    assert after[BAD] == before[BAD]
    assert any(after[t] != before[t] for t in after if t != BAD)


def test_cli_exit_2_on_partial(tmp_path, monkeypatch, capsys):
    eng = _grown_engine(tmp_path)
    _patch_bad(monkeypatch)
    monkeypatch.setattr(cli, "_resolve_engine", lambda a: eng)
    args = argparse.Namespace(vocab_size=24, d=None, subtract_centroid=False)
    with pytest.raises(SystemExit) as ei:
        cli.cmd_revectorize(args)
    assert ei.value.code == 2
    assert "kept their OLD vector" in capsys.readouterr().err
    assert eng.history()[0].split(None, 1)[-1].startswith("revectorize:") or \
        "revectorize:" in str(eng.history()[0])


def test_happy_path_failed_zero(tmp_path, monkeypatch, capsys):
    eng = _grown_engine(tmp_path)
    monkeypatch.setattr(cli, "_resolve_engine", lambda a: eng)
    args = argparse.Namespace(vocab_size=24, d=None, subtract_centroid=False)
    out = eng.revectorize_all(vocab_size=24)
    assert out["failed"] == 0 and out["first_error"] is None
    cli.cmd_revectorize(args)          # must not raise SystemExit
    assert "OLD vector" not in capsys.readouterr().err
    assert eng.degraded["revectorize_failed"] == 0


def test_warn_once_keyed_on_exception_type(tmp_path, monkeypatch, caplog):
    import logging
    FishEngine._degraded_warned.clear()
    eng = _grown_engine(tmp_path)
    real = MIVectorizer.mi_ache_vector
    victim = {"t": DOCS[1]}

    def fake(self, text, vocab=None):
        if text == victim["t"]:
            raise ValueError("bad " + text)      # message differs per run, type does not
        return real(self, text, vocab)

    monkeypatch.setattr(MIVectorizer, "mi_ache_vector", fake)
    with caplog.at_level(logging.WARNING):
        eng.revectorize_all(vocab_size=24)
        victim["t"] = DOCS[2]
        eng.revectorize_all(vocab_size=24)
    assert eng.degraded["revectorize_failed"] == 2
    assert len([r for r in caplog.records if "OLD vector" in r.getMessage()]) == 1
