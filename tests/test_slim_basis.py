"""2.5.1: the basis is slimmed to its own vocab.

2.5 made the basis a second full copy of the vectorizer statistics (+~1.2 GB on a fish with
9.2M pair counts). Every basis read touches a pair only when one side is a vocab word, so a
basis holding only those pairs must give BIT-IDENTICAL vectors. These tests prove that, prove
the check can fail (slim to the wrong words and the vectors change), and cover the restart,
pre-2.5 and off-switch paths. Generic text; tmp_path only.
"""
import copy
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from linafish.engine import FishEngine
from linafish.crystallizer_v3 import MIVectorizer

from test_basis_drift import GARDEN, PLUMB, self_recall

PROBES = GARDEN + PLUMB + [
    "An unseen sentence about quartz, zeppelins and a violin.",
    "the the the and of a",
    "",
]


def _full_vectorizer():
    v = MIVectorizer()
    for t in GARDEN + PLUMB:
        v.feed(t)
    return v


def test_slim_vectors_bit_identical():
    full = _full_vectorizer()
    vocab = full.get_vocab(size=40)
    slim = copy.deepcopy(full)
    dropped = slim.slim_to(vocab)
    assert dropped > 0 and len(slim.pair_counts) < len(full.pair_counts)
    for p in PROBES:
        assert slim.vectorize(p, vocab) == full.vectorize(p, vocab)
        assert slim.mi_ache_vector(p, vocab) == full.mi_ache_vector(p, vocab)
        assert slim.ache_relevance(p) == full.ache_relevance(p)


def test_wrong_vocab_changes_vectors():
    """The check above can fail: slim to words that are not the vocab and vectors move."""
    full = _full_vectorizer()
    vocab = full.get_vocab(size=40)
    wrong = copy.deepcopy(full)
    wrong.slim_to([w for w in full.token_counts if w not in vocab][:5])
    assert any(wrong.vectorize(p, vocab) != full.vectorize(p, vocab) for p in GARDEN)


def test_mass_is_pinned():
    """Without the pinned pair mass, mi() would read a shrunken denominator."""
    full = _full_vectorizer()
    vocab = full.get_vocab(size=40)
    slim = copy.deepcopy(full)
    slim.pair_mass_true_total = 0          # as if never recorded
    slim.slim_to(vocab)
    assert slim.pair_mass_true_total == sum(full.pair_counts.values())


def test_slim_round_trip_quiet_and_identical(tmp_path, caplog):
    full = _full_vectorizer()
    vocab = full.get_vocab(size=40)
    slim = copy.deepcopy(full)
    slim.slim_to(vocab)
    path = tmp_path / "basis.json"
    slim.save(str(path))
    back = MIVectorizer()
    with caplog.at_level(logging.WARNING):
        back.load(str(path))
    assert "dropped at save" not in caplog.text
    assert back.basis_slim == sorted(set(vocab))
    for p in PROBES:
        assert back.vectorize(p, vocab) == full.vectorize(p, vocab)


def test_engine_basis_slim_learner_whole_and_restart(tmp_path):
    e = FishEngine(state_dir=tmp_path, name="t")
    for t in GARDEN:
        e.eat(t, source="a")
    for t in PLUMB:
        e.eat(t, source="b")
    basis, live = e.fish.vectorizer, e.fish.live_vectorizer
    assert basis.basis_slim
    assert len(basis.pair_counts) < len(live.pair_counts)
    assert not getattr(live, "basis_slim", None)
    assert self_recall(e, GARDEN) >= 13 and self_recall(e, PLUMB) >= 13
    vecs = {p: basis.vectorize(p, e.fish.vocab) for p in PROBES}

    on_disk = json.loads(Path(e.fish.vectorizer_path).read_text())
    assert on_disk["basis_slim"] and len(on_disk["pair_counts"]) == len(basis.pair_counts)
    live_disk = json.loads(Path(e.fish.live_vectorizer_path).read_text())
    assert len(live_disk["pair_counts"]) == len(live.pair_counts)

    e2 = FishEngine(state_dir=tmp_path, name="t")
    assert e2.fish.vocab == e.fish.vocab
    for p in PROBES:
        assert e2.fish.vectorizer.vectorize(p, e2.fish.vocab) == vecs[p]
    assert self_recall(e2, GARDEN) >= 13


def test_pre_25_fish_slims_in_memory_file_untouched(tmp_path, monkeypatch):
    monkeypatch.setenv("LINAFISH_SLIM_BASIS", "0")
    e = FishEngine(state_dir=tmp_path, name="t")
    for t in GARDEN + PLUMB:
        e.eat(t, source="a")
    # Make it look like a fish from before 2.5: one full stats file, no learner file.
    Path(e.fish.live_vectorizer_path).unlink()
    full_pairs = len(e.fish.vectorizer.pair_counts)
    before = Path(e.fish.vectorizer_path).read_bytes()
    vocab = list(e.fish.vocab)
    want = {p: e.fish.vectorizer.vectorize(p, vocab) for p in PROBES}

    monkeypatch.setenv("LINAFISH_SLIM_BASIS", "1")
    e2 = FishEngine(state_dir=tmp_path, name="t")
    assert e2.fish.vectorizer.basis_slim
    assert len(e2.fish.vectorizer.pair_counts) < full_pairs
    assert len(e2.fish.live_vectorizer.pair_counts) == full_pairs
    assert Path(e2.fish.vectorizer_path).read_bytes() == before
    for p in PROBES:
        assert e2.fish.vectorizer.vectorize(p, vocab) == want[p]


def test_adoption_writes_learner_before_slim_file(tmp_path, monkeypatch):
    """A pre-2.5 fish (no learner file) that adopts must not leave the learner to be rebuilt
    from the slimmed basis file on the next load."""
    monkeypatch.setenv("LINAFISH_SLIM_BASIS", "0")
    e = FishEngine(state_dir=tmp_path, name="t")
    for t in GARDEN:
        e.eat(t, source="a")
    Path(e.fish.live_vectorizer_path).unlink()
    monkeypatch.setenv("LINAFISH_SLIM_BASIS", "1")
    e.fish.vectorizer.basis_slim = None
    e.fish.adopt_basis(list(e.fish.vocab))
    assert Path(e.fish.live_vectorizer_path).exists()
    live_disk = json.loads(Path(e.fish.live_vectorizer_path).read_text())
    assert len(live_disk["pair_counts"]) == len(e.fish.live_vectorizer.pair_counts)
    assert json.loads(Path(e.fish.vectorizer_path).read_text())["basis_slim"]


def test_off_switch(tmp_path, monkeypatch):
    monkeypatch.setenv("LINAFISH_SLIM_BASIS", "0")
    e = FishEngine(state_dir=tmp_path, name="t")
    for t in GARDEN:
        e.eat(t, source="a")
    assert not e.fish.vectorizer.basis_slim
    vocab = set(e.fish.vocab)
    assert any(a not in vocab and b not in vocab for a, b in e.fish.vectorizer.pair_counts)


def test_tokenize_skips_encoded_blobs():
    import base64, os as _os
    blob = base64.b64encode(_os.urandom(3000)).decode()
    v = MIVectorizer()
    text = "The garden needs water. " + blob + " Prune the roses in winter."
    assert v.tokenize(text) == v.tokenize("The garden needs water. Prune the roses in winter.")
    # a long real path or URL under 200 chars still tokenizes
    url = "https://example.com/" + "a/" * 60
    assert "example" in v.tokenize(url)
