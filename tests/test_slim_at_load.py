"""2.5.2: a basis slimmed AS it loads must equal one loaded whole and then slimmed."""
from linafish.crystallizer_v3 import MIVectorizer


def _fed():
    v = MIVectorizer()
    for t in ["caroline river bridge memory", "amy rock love life", "fish memory ache conserves",
              "bridge ache river", "rock fish caroline", "memory love conserves bridge"] * 3:
        v.feed(t)
    return v


def test_slim_at_load_equals_load_then_slim(tmp_path):
    p = tmp_path / "v.json"
    _fed().save(str(p))
    keep = {"caroline", "ache", "rock"}
    a = MIVectorizer(); a.load(str(p)); a.slim_to(keep)
    b = MIVectorizer(); b.load(str(p), keep=keep)
    assert dict(a.pair_counts) == dict(b.pair_counts)
    assert a.pair_mass_true_total == b.pair_mass_true_total
    assert a.pair_counts_true_total == b.pair_counts_true_total
    assert a.basis_slim == b.basis_slim
    assert all(a.mi(x, y) == b.mi(x, y) for x in keep for y in ["river", "love", "fish", "bridge"])


def test_slim_at_load_can_fail(tmp_path):
    """The check above can fail: a wrong keep-set gives a different table."""
    p = tmp_path / "v.json"
    _fed().save(str(p))
    a = MIVectorizer(); a.load(str(p)); a.slim_to({"caroline"})
    b = MIVectorizer(); b.load(str(p), keep={"rock"})
    assert dict(a.pair_counts) != dict(b.pair_counts)


def test_shared_parse_feeds_both(tmp_path):
    import json
    p = tmp_path / "v.json"
    _fed().save(str(p))
    data = json.load(open(p))
    full = MIVectorizer(); full.load(str(p), data=data)
    ref = MIVectorizer(); ref.load(str(p))
    assert dict(full.pair_counts) == dict(ref.pair_counts) and full.basis_slim is None
