"""The word index finds quotes on a fish of any size, and never makes an ask wait for a build (#141)."""
import random

import pytest

from linafish.engine import FishEngine

WORDS = ("river stone lantern market kettle window garden engine winter ladder copper bridge harbor paper "
         "the and of on in a to it was").split()


def _level(fish):
    fish.warm_index()
    fish._index_warmer.join(30)
    assert fish._ready_index() is not None


@pytest.fixture
def fish(tmp_path):
    rng = random.Random(4)
    e = FishEngine(state_dir=tmp_path, name="t", git_autocommit=False)
    for i in range(60):
        e.eat(" ".join(rng.choices(WORDS, k=40)).capitalize() + f", entry {i}.", source="log")
    e.eat("He counted Seven-Lanterns on the North pier, 1912, before last_boot and the fog.", source="k")
    return e


def test_same_answers_as_reading_every_text(fish):
    rng = random.Random(5)
    asks = ["seven lanterns on the north pier 1912 before", "1912 before last_boot and the fog",
            "nothing here says any of this at all today"]
    for c in rng.sample(list(fish.fish.crystals), 25):
        w = c.text.split()
        i = rng.randrange(max(1, len(w) - 8))
        asks.append(" ".join(w[i:i + 8]))
    read = [[id(c) for c in fish._quoted(q, 4)] for q in asks]
    assert fish._sparse is None                     # asking did not build it
    _level(fish)
    assert [[id(c) for c in fish._quoted(q, 4)] for q in asks] == read
    assert sum(map(bool, read)) >= 25 and read[0] and not read[2]


def test_size_limit_does_not_bind_with_the_index_and_zero_still_turns_it_off(fish):
    q = "seven lanterns on the north pier 1912 before"
    fish.quote_max_mb = 1e-6
    assert fish._quoted(q, 3) == []                 # over the limit, no index: as in #140
    _level(fish)
    assert fish._quoted(q, 3)
    fish.quote_max_mb = 0
    assert fish._quoted(q, 3) == []


def test_zero_builds_nothing(fish):
    fish.quote_max_mb = 0
    fish.warm_index()
    assert fish._index_warmer is None and fish._sparse is None


def test_a_new_memory_is_found_at_once(fish):
    _level(fish)
    fish.eat("Blue herons stood in the shallow water by the mill at dawn.", source="k")
    assert "herons" in fish._quoted("herons stood in the shallow water by the mill", 3)[0].text


def test_far_behind_or_shrunk_goes_to_a_thread_and_comes_back(fish):
    q = "seven lanterns on the north pier 1912 before"
    _level(fish)
    fish.INDEX_LAG = 0
    fish.eat("Another line about copper and the harbor bridge in winter.", source="k")
    assert fish._quoted(q, 3)                       # answered by reading, meanwhile the index catches up
    fish._index_warmer.join(30)
    assert fish._ready_index() is not None
    del fish.fish.crystals[0]
    assert fish._quoted(q, 3)
    fish._index_warmer.join(30)
    assert fish._ready_index().n_docs == len(fish.fish.crystals) and fish._quoted(q, 3)


def test_numbers_are_answered_by_the_index(fish):
    # Before 2026-12-31 the index kept letters only and this fell back to reading every text.
    fish.eat("Codes 11 22 33 44 55 66 77 were on the crate.", source="k")
    _level(fish)
    near = fish._may_hold([("11", "22", "33"), ("22", "33", "44"), ("33", "44", "55")], 2)
    assert near is not None and len(near) == 1 and "crate" in fish.fish.crystals[near[0]].text
    assert fish._quoted("11 22 33 44 55 66", 3)


def test_words_the_index_cannot_hold_fall_back_to_reading(fish):
    fish.eat("Flags aa_1 bb_2 cc_3 dd_4 ee_5 ff_6 gg_7 were on the crate.", source="k")
    _level(fish)
    assert fish._may_hold([("aa_1", "bb_2", "cc_3"), ("bb_2", "cc_3", "dd_4"), ("cc_3", "dd_4", "ee_5")], 2) is None
    assert fish._quoted("aa_1 bb_2 cc_3 dd_4 ee_5 ff_6", 3)


def test_reading_stops_at_the_cap_with_the_likeliest_first(fish):
    _level(fish)
    q = "seven lanterns on the north pier 1912 before"
    want = fish._quoted(q, 1)[0]
    fish.INDEX_READ_MB = (len(want.text) + 1) / 1e6      # room for one text only
    assert fish._quoted(q, 3) == [want]
    fish.INDEX_READ_MB = 0
    assert fish._quoted(q, 3) == []


def test_a_sparse_ask_need_not_wait_for_the_slow_build(fish, monkeypatch):
    import linafish.engine as eng
    import threading
    rest = threading.Event()

    class Clock:
        """Every step is over time, so the thread adds one crystal and then rests until told."""
        n = 0

        def __getattr__(self, k):
            return getattr(time, k)

        def monotonic(self):
            Clock.n += 1
            return float(Clock.n)

        def sleep(self, s):
            rest.wait(20)

    import time
    monkeypatch.setattr(eng, "time", Clock())
    fish.warm_index()
    for _ in range(200):
        if fish._sparse is not None and fish._sparse.n_docs:
            break
        time.sleep(0.01)
    assert fish._sparse.n_docs < len(fish.fish.crystals)
    assert fish._sparse_index().n_docs == len(fish.fish.crystals)
    rest.set()
    fish._index_warmer.join(20)
    assert not fish._index_warmer.is_alive() and fish._sparse.n_docs == len(fish.fish.crystals)
