"""Organ 4: a probe/gamma exception in the sparse route read as an ordinary 'no match'."""
import linafish.engine as E
from linafish.engine import FishEngine
from test_revectorize_persists import _grown_engine

Q = "the keeper counts the lanterns on the wall"


def test_gamma_exception_yields_error_band_not_no_match(tmp_path, monkeypatch):
    monkeypatch.setenv("LINAFISH_TASTE_SPARSE", "on")
    eng = _grown_engine(tmp_path)

    def boom(*a, **k):
        raise RuntimeError("gamma-broke")

    monkeypatch.setattr(E, "gamma", boom)
    res = eng.taste_dict(Q)
    assert res["ok"] is True
    assert res["grounding"]["band"] == "error"
    assert "gamma-broke" in res["grounding"]["error"]
    assert res["grounding"]["route"] == "sparse"
    assert "gamma-broke" in res["probe_error"]
    assert eng.degraded["taste_probe_error"] == 1


def test_sparse_happy_path_band_not_error(tmp_path, monkeypatch):
    monkeypatch.setenv("LINAFISH_TASTE_SPARSE", "on")
    eng = _grown_engine(tmp_path)
    res = eng.taste_dict(Q)
    assert res["ok"] is True
    assert res["grounding"]["band"] != "error"
    assert "probe_error" not in res
    assert eng.degraded["taste_probe_error"] == 0
