"""#138: a fish whose stored vectors do not match its own basis must say so when it loads.

The flag used to be set only by the code that changes a basis. A fish that was already out of
step when 2.5 first opened it was taken as healthy, and ``taste`` answered every question with
nearly the same few crystals.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from linafish.engine import FishEngine
from tests.test_basis_drift import GARDEN, PLUMB


def _grown(d, n=15):
    e = FishEngine(state_dir=d, name="t")
    for t in (GARDEN + PLUMB)[:n]:
        e.eat(t, source="notes")
    e._save_state()
    assert e.fish.vectors_stale is None
    return e


def _knock_out_of_step(d):
    """Rotate every stored vector: right shape, right size, wrong axes."""
    log = Path(d) / "t_crystals.jsonl"
    rows = []
    for line in log.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        r.pop("miv_b32", None)
        rows.append(r)
    live = {c.id: list(c.mi_vector) for c in FishEngine(state_dir=d, name="t").fish.crystals}
    for r in rows:
        v = live[r["id"]]
        k = len(v) // 2
        r["mi_vector"] = [float(x) for x in v[k:] + v[:k]]
    log.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_out_of_step_fish_is_marked_on_load(tmp_path):
    _grown(tmp_path, 30)
    _knock_out_of_step(tmp_path)
    before = (tmp_path / "t_crystals.jsonl").read_bytes(), (tmp_path / "t_v3_state.json").read_bytes()
    e = FishEngine(state_dir=tmp_path, name="t")
    assert e.fish.vectors_stale and e.fish.vectors_stale["reason"] == FishEngine.OUT_OF_STEP
    assert e.taste_dict(GARDEN[0], no_heat=True)["stale"] is True
    # it only marks: loading rewrites nothing
    assert before == ((tmp_path / "t_crystals.jsonl").read_bytes(),
                      (tmp_path / "t_v3_state.json").read_bytes())


def test_healthy_fish_is_not_marked(tmp_path):
    _grown(tmp_path, 30)
    assert FishEngine(state_dir=tmp_path, name="t").fish.vectors_stale is None


def test_too_few_to_judge_is_not_marked(tmp_path):
    _grown(tmp_path, 3)
    _knock_out_of_step(tmp_path)
    assert FishEngine(state_dir=tmp_path, name="t").fish.vectors_stale is None


def test_revectorize_clears_it(tmp_path):
    _grown(tmp_path, 30)
    _knock_out_of_step(tmp_path)
    e = FishEngine(state_dir=tmp_path, name="t")
    assert e.fish.vectors_stale
    e.revectorize_all()
    assert e.fish.vectors_stale is None
    assert FishEngine(state_dir=tmp_path, name="t").fish.vectors_stale is None


def test_the_mark_does_not_stop_a_small_fish_mending_itself(tmp_path):
    """A small fish re-elects its basis as it grows. The new mark must not switch that off."""
    _grown(tmp_path, 15)
    _knock_out_of_step(tmp_path)
    e = FishEngine(state_dir=tmp_path, name="t")
    assert e.fish.vectors_stale
    for t in PLUMB:
        e.eat(t, source="notes")
    assert e.fish.vectors_stale is None
    assert e.taste_dict(GARDEN[0], no_heat=True)["matches"][0]["text"].startswith(GARDEN[0][:30])


def test_empty_basis_is_marked(tmp_path):
    """A vocabulary over an empty basis: every fresh vector is zeros. The furthest out of step
    a fish can be, so it must count as 0.0 and not be skipped as "nothing to compare"."""
    _grown(tmp_path, 6)
    f = tmp_path / "mi_vectorizer.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    for k, v in d.items():
        if isinstance(v, dict) and k in ("token_counts", "pair_counts", "doc_freq", "df"):
            d[k] = {}
    d["doc_count"] = 0
    for k in ("total_tokens", "total_pairs"):
        if k in d:
            d[k] = 0
    f.write_text(json.dumps(d), encoding="utf-8")
    e = FishEngine(state_dir=tmp_path, name="t")
    assert e.fish.vectorizer.doc_count == 0 and e.fish.vocab
    c = next(c for c in e.fish.crystals if c.text and any(c.mi_vector or []))
    assert not any(e.fish.vectorizer.mi_ache_vector(c.text, e.fish.vocab))   # the case itself
    assert e.fish.vectors_stale and e.fish.vectors_stale["reason"] == FishEngine.OUT_OF_STEP
