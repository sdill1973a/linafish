"""A field written by a newer linafish survives an older one's load and rewrite (linafish#128)."""
import json
from dataclasses import fields

from linafish.crystallizer_v3 import Crystal, _RECORD_KEYS
from linafish.engine import FishEngine

TEXTS = [f"the lantern by the harbour wall was lit on night {i} and the winter barrel stood beside it" for i in range(6)]


def _fish(tmp_path):
    e = FishEngine(state_dir=tmp_path, name="f")
    for t in TEXTS:
        e.eat(t, source="s", admit=False)
    return e


def _records(e):
    return [json.loads(x) for x in open(e.fish.crystal_log_path, encoding="utf-8") if x.strip()]


def _edit(e, change):
    rows = _records(e)
    for i, r in enumerate(rows):
        change(i, r)
    with open(e.fish.crystal_log_path, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)
    return rows


def test_an_unknown_key_survives_load_rewrite_load(tmp_path):
    e = _fish(tmp_path)
    _edit(e, lambda i, r: r.update(mood={"a": [1, None]}, zeta=i) if i % 2 else None)
    for _ in range(2):
        e = FishEngine(state_dir=tmp_path, name="f")
        e.fish._rewrite_crystal_log()
    rows = _records(e)
    assert len(rows) == len(TEXTS)
    for i, r in enumerate(rows):
        assert (r.get("mood"), r.get("zeta")) == (({"a": [1, None]}, i) if i % 2 else (None, None))
        assert "unknown_fields" not in r


def test_a_record_without_one_keeps_its_exact_shape(tmp_path):
    e = _fish(tmp_path)
    before = _records(e)
    e = FishEngine(state_dir=tmp_path, name="f")
    assert all(c.unknown_fields is None for c in e.fish.crystals)
    e.fish._rewrite_crystal_log()
    assert [set(r) for r in _records(e)] == [set(r) for r in before]
    assert [r.get("miv_b32") for r in _records(e)] == [r.get("miv_b32") for r in before]


def test_a_kept_key_never_shadows_a_field(tmp_path):
    e = _fish(tmp_path)
    c = e.fish.crystals[-1]
    c.mi_vector = [0.5, 0.25]
    c.unknown_fields = {"text": "not this", "source_mind": "nor this", "miv_b32": "", "mood": "kept"}
    d = c.to_dict()
    assert d["text"] == c.text and "source_mind" not in d and d["miv_b32"] and d["mood"] == "kept"


def test_the_old_vector_and_alias_keys_are_not_unknown():
    assert {"mi_vector", "miv_b32", "resonance"} <= _RECORD_KEYS
    assert {f.name for f in fields(Crystal)} - _RECORD_KEYS == {"unknown_fields"}
