"""relevance says which memory is nearest; loudness says whether it is near at all."""
import pytest
from linafish.engine import FishEngine
from linafish.sparse import SparseIndex

DOCS = [f"an ordinary day number {w} with the usual small things in it" for w in
        ("one two three four five six seven eight nine ten eleven twelve".split())] + [
        "we camped beside the creek under old cottonwood trees and the water ran all night",
        "herring came up once " + "and then we went on talking about the day " * 12 + "tariffs came up later"]


def _idx():
    return SparseIndex().build(DOCS)


def _loud(q, **k):
    return _idx().loudness(q, DOCS.__getitem__, **k)


def test_held_is_loud_and_never_touched_is_not():
    assert _loud("camped beside the creek")["share"] == 1.0
    assert _loud("zeppelin upholstery")["share"] == 0.0
    assert _loud("creek zeppelin upholstery")["share"] < 0.5        # words the fish never saw still count against it


def test_words_far_apart_in_one_memory_are_not_one_echo():
    near, far = _loud("herring tariffs", window=1000), _loud("herring tariffs")
    assert near["share"] == 1.0 and far["share"] < 0.6


def test_a_long_question_says_so_and_nothing_to_judge_is_none():
    assert _loud("creek water")["long"] is False
    assert _loud("we camped beside the creek under old cottonwood trees")["long"] is True
    assert _loud("") is None and SparseIndex().loudness("creek", DOCS.__getitem__) is None


@pytest.fixture
def engine(tmp_path, monkeypatch):
    monkeypatch.setenv("LINAFISH_TASTE_SPARSE", "on")
    e = FishEngine(state_dir=tmp_path, name="t", git_autocommit=False)
    for d in DOCS:
        e.eat(d)
    return e


def test_taste_keeps_relevance_and_adds_loudness_beside_it(engine):
    junk = engine.taste_dict("creek zeppelin upholstery", no_heat=True)
    true = engine.taste_dict("camped beside the creek", no_heat=True)
    assert junk["matches"][0]["relevance"] == true["matches"][0]["relevance"] == 1.0
    assert junk["loudness"]["share"] < 0.5 < true["loudness"]["share"]
    text = engine.taste("camped beside the creek", no_heat=True)
    assert "Loudness: 1.00" in text and "\n[1.000] src=" in text     # the score line hooks parse has not moved
