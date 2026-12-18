"""The basis is never cut by the pair cap (linafish#124).

The cap bounds the LEARNER. A slimmed basis holds only the pairs touching its vocab, which is already the small set
every vector is scored with; cutting it again loses scoring pairs. Adoption had the worse form: it capped the whole
learner first and slimmed what was left, so a basis could come out with none of its pairs.
"""
import json
import os

import pytest

from linafish.crystallizer_v3 import MIVectorizer, UniversalFish

CAP = 20
TEXTS = [" ".join("w" + chr(97 + (i * 7 + j * 3) % 26) + chr(97 + (i + j) % 26) for j in range(12)) for i in range(60)]


def _fish(tmp_path, name):
    d = tmp_path / name
    d.mkdir()
    fish = UniversalFish(state_dir=str(d))
    for t in TEXTS:
        fish.live_vectorizer.feed(t)
    return fish


def _learner():
    v = MIVectorizer()
    for t in TEXTS:
        v.feed(t)
    return v


def test_slimmed_basis_larger_than_the_cap_round_trips_whole(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("LINAFISH_MAX_PAIR_COUNTS", str(CAP))
    v = _learner()
    v.slim_to(v.get_vocab(size=8))
    want = dict(v.pair_counts)
    assert len(want) > CAP
    v.save(str(tmp_path / "b.json"))
    w = MIVectorizer()
    w.load(str(tmp_path / "b.json"))
    assert dict(w.pair_counts) == want
    assert "TRUNCATED" not in caplog.text


def test_the_learner_is_still_capped(tmp_path, monkeypatch):
    monkeypatch.setenv("LINAFISH_MAX_PAIR_COUNTS", str(CAP))
    _learner().save(str(tmp_path / "l.json"))
    assert len(json.load(open(tmp_path / "l.json"))["pair_counts"]) == CAP


def test_adopting_under_a_cap_gives_the_uncapped_basis(tmp_path, monkeypatch):
    got = {}
    for name, cap in (("open", "0"), ("capped", str(CAP))):
        monkeypatch.setenv("LINAFISH_MAX_PAIR_COUNTS", cap)
        fish = _fish(tmp_path, name)
        vocab = fish.live_vectorizer.get_vocab(size=8)
        fish.adopt_basis(vocab)
        on_disk = MIVectorizer()
        on_disk.load(fish.vectorizer_path)
        assert dict(on_disk.pair_counts) == dict(fish.vectorizer.pair_counts), "file and memory must agree"
        got[name] = (vocab, dict(fish.vectorizer.pair_counts), fish.vectorizer.pair_mass_true_total,
                     fish.vectorizer.pair_counts_true_total, fish.vectorizer.basis_slim,
                     [fish.vectorizer.mi_ache_vector(t, vocab) for t in TEXTS[:10]])
    assert len(got["open"][1]) > CAP
    assert got["capped"] == got["open"]


def test_adoption_never_parses_a_full_copy_of_the_learner(tmp_path, monkeypatch):
    """The basis is written from the live table already slimmed, so nothing reads the whole learner back."""
    monkeypatch.setenv("LINAFISH_MAX_PAIR_COUNTS", "0")
    fish = _fish(tmp_path, "f")
    sizes, real = [], MIVectorizer.load

    def spy(self, path, *a, **k):
        r = real(self, path, *a, **k)
        sizes.append(len(self.pair_counts))
        return r
    monkeypatch.setattr(MIVectorizer, "load", spy)
    fish.adopt_basis(fish.live_vectorizer.get_vocab(size=8))
    assert sizes and max(sizes) < len(fish.live_vectorizer.pair_counts)


def test_slim_off_keeps_the_old_capped_behaviour(tmp_path, monkeypatch):
    monkeypatch.setenv("LINAFISH_SLIM_BASIS", "0")
    monkeypatch.setenv("LINAFISH_MAX_PAIR_COUNTS", str(CAP))
    fish = _fish(tmp_path, "f")
    fish.adopt_basis(fish.live_vectorizer.get_vocab(size=8))
    assert len(fish.vectorizer.pair_counts) == CAP and not fish.vectorizer.basis_slim
