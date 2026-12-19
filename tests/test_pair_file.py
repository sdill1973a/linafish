"""linafish#123 - the learner's pair table on disk (``linafish.pairfile.PairFile``).

The store holds co-occurrence pairs as sorted columns in a memory-mapped generation
file plus a small in-memory delta. These tests compare it with a plain ``Counter``
fed the same stream, and each one is written so that a broken store FAILS it:

  * pairs lost at fold      -> test_fold_keeps_every_pair, test_matches_counter_through_folds
  * torn read during a fold -> test_reader_never_sees_a_torn_fold
  * tie order               -> test_top_by_contribution_tie_order_is_by_token
  * a crash between writes  -> test_crash_between_writes_leaves_a_whole_table

Fixtures are neutral generated tokens; nothing here is personal content.
"""
import os
import random
import sys
import threading
import time
from collections import Counter

import pytest

from linafish import pairfile
from linafish.pairfile import PairFile, PairFileError


def _tok(i):
    # distinct lowercase tokens: 'taaa', 'taab', ... (17,576 of them)
    return "t" + chr(97 + (i // 676) % 26) + chr(97 + (i // 26) % 26) + chr(97 + i % 26)


def _stream(n, vocab=120, seed=7):
    r = random.Random(seed)
    out = []
    while len(out) < n:
        a, b = _tok(r.randrange(vocab)), _tok(r.randrange(vocab))
        if a != b:
            out.append((a, b) if a < b else (b, a))
    return out


def _plain(store):
    return {k: v for k, v in store.items()}


def _prefix(tmp_path):
    return str(tmp_path / "mi_vectorizer_live.json")


# ---- behaviour equals a Counter -------------------------------------------------

def test_matches_counter_through_folds(tmp_path):
    store = PairFile.create(_prefix(tmp_path), fold_limit=50)
    ref = Counter()
    for i, (a, b) in enumerate(_stream(4000)):
        store.incr(a, b)
        ref[(a, b)] += 1
        if i % 137 == 0:
            store.checkpoint(stamp=i)          # folds when the delta passes 50
    assert len(store) == len(ref)
    assert store.mass == sum(ref.values())
    assert _plain(store) == dict(ref)
    for (a, b), c in ref.items():
        assert store.get((a, b)) == c
        assert store.get((b, a)) == c           # either order
        assert store.get(f"{a}|{b}") == c       # the 'a|b' string form
        assert store[(a, b)] == c
        assert (a, b) in store
    assert store.get(("zzz", "taaa"), 0) == 0
    assert ("zzz", "taaa") not in store
    assert sum(store.values()) == store.mass
    assert set(store) == set(ref)


def test_fold_keeps_every_pair(tmp_path):
    """1000 new pairs go through a fold and must all still be there, in memory and on disk."""
    store = PairFile.create(_prefix(tmp_path), fold_limit=10 ** 9)
    pairs = [(_tok(i), _tok(i + 1)) for i in range(0, 2000, 2)]
    for n, (a, b) in enumerate(pairs):
        store.incr(a, b, n + 1)
    assert store.delta_len == 1000
    store.fold(stamp=1)
    assert store.delta_len == 0
    assert len(store) == 1000
    for n, (a, b) in enumerate(pairs):
        assert store.get((a, b)) == n + 1
    # a second batch lands on top of the first, half new and half old
    for n, (a, b) in enumerate(pairs[:500]):
        store.incr(a, b, 10)
    for i in range(500):
        store.incr("zz" + _tok(i), "zy" + _tok(i))
    man = store.checkpoint(stamp=2)
    store.fold(stamp=3)
    man = store.checkpoint(stamp=3)
    again = PairFile.open(_prefix(tmp_path), man)
    assert len(again) == 1500
    for n, (a, b) in enumerate(pairs):
        assert again.get((a, b)) == n + 1 + (10 if n < 500 else 0)
    assert again.mass == store.mass == sum(again.values())


def test_empty_store_is_falsy_and_reopens(tmp_path):
    store = PairFile.create(_prefix(tmp_path))
    assert not store and len(store) == 0
    man = store.checkpoint(stamp=0)
    again = PairFile.open(_prefix(tmp_path), man)
    assert len(again) == 0 and again.mass == 0


def test_create_from_pairs(tmp_path):
    ref = Counter(_stream(3000))
    store = PairFile.create(_prefix(tmp_path), pairs=ref.items(), fold_limit=200)
    assert _plain(store) == dict(ref)
    assert store.mass == sum(ref.values())


# ---- the delta is durable without a fold ----------------------------------------

def test_delta_file_round_trip(tmp_path):
    store = PairFile.create(_prefix(tmp_path), fold_limit=10 ** 9)
    ref = Counter()
    for a, b in _stream(500):
        store.incr(a, b); ref[(a, b)] += 1
    store.fold(stamp=1)
    for a, b in _stream(300, vocab=200, seed=9):      # new terms too
        store.incr(a, b); ref[(a, b)] += 1
    man = store.checkpoint(stamp=2)
    assert man["delta"] is not None
    again = PairFile.open(_prefix(tmp_path), man)
    assert _plain(again) == dict(ref)
    assert again.mass == sum(ref.values())
    # and it keeps working after the reopen
    again.incr("taaa", "taab", 5); ref[("taaa", "taab")] += 5
    man2 = again.checkpoint(stamp=3)
    third = PairFile.open(_prefix(tmp_path), man2)
    assert _plain(third) == dict(ref)


# ---- torn read ------------------------------------------------------------------

def test_reader_never_sees_a_torn_fold(tmp_path):
    """A lookup thread runs while the writer folds. Every count is its key's own number,
    so a count read at a shifted position is visibly wrong."""
    old = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        store = PairFile.create(_prefix(tmp_path), fold_limit=10 ** 9)
        n = 3000
        for i in range(n):
            store.incr("k%05d" % (2 * i + 1), "zz", 2 * i + 1)
        store.fold(stamp=0)
        wrong, errors, stop = [], [], []
        keys = [("k%05d" % (2 * i + 1), "zz") for i in range(0, n, 7)]

        def reader():
            while not stop:
                for k in keys:
                    try:
                        v = store.get(k, 0)
                        if v != int(k[0][1:]):
                            wrong.append((k, v))
                    except Exception as e:            # noqa: BLE001
                        errors.append(repr(e))

        t = threading.Thread(target=reader)
        t.start()
        j = 0
        deadline = time.time() + 4.0
        folds = 0
        while time.time() < deadline and folds < 400:
            for _ in range(20):
                a = 2 * ((j * 7919) % n) + 1
                b = 2 * ((j * 104729 + 1) % n) + 1
                j += 1
                if a != b:
                    # a new pair between existing ids: every later position shifts
                    store.incr("k%05d" % a, "k%05d" % b)
            store.fold(stamp=folds)
            folds += 1
        stop.append(1)
        t.join()
        assert folds > 20
        assert errors == []
        assert wrong == []
    finally:
        sys.setswitchinterval(old)


# ---- tie order ------------------------------------------------------------------

def _uniform(tokens):
    return Counter({t: 10 for t in tokens})


def test_top_by_contribution_tie_order_is_by_token(tmp_path):
    """Equal contributions are ordered by the token pair, never by insertion order."""
    toks = [_tok(i) for i in range(12)]
    pairs = [(toks[i], toks[j]) for i in range(12) for j in range(i + 1, 12)]   # 66 pairs
    tc = _uniform(toks)

    def build(order, sub):
        s = PairFile.create(str(tmp_path / sub / "live.json"), fold_limit=17)
        for a, b in order:
            s.incr(a, b, 3)                    # all equal: every contribution ties
        s.incr(toks[4], toks[9], 50)           # one clear winner
        s.checkpoint(stamp=0)
        return s

    fwd = build(pairs, "fwd")
    rev = build(list(reversed(pairs)), "rev")
    total = sum(tc.values())
    top_f = fwd.top_by_contribution(10, tc, total, fwd.mass)
    top_r = rev.top_by_contribution(10, tc, total, rev.mass)
    assert top_f == top_r
    assert top_f[0] == ((toks[4], toks[9]), 53)
    rest = sorted(p for p in pairs if p != (toks[4], toks[9]))
    assert [k for k, _ in top_f[1:]] == rest[:9]
    # asking for more than there is returns everything
    assert len(fwd.top_by_contribution(1000, tc, total, fwd.mass)) == 66


# ---- crash points ---------------------------------------------------------------

@pytest.mark.parametrize("point", ["base_tmp_written", "base_written", "delta_written"])
@pytest.mark.parametrize("fold", [True, False])
def test_crash_between_writes_leaves_a_whole_table(tmp_path, monkeypatch, point, fold):
    """Die at each point of a checkpoint. The last manifest handed back must still open
    to exactly the table it described; nothing it names may have been changed."""
    if point.startswith("base") and not fold:
        pytest.skip("no base is written without a fold")
    if point == "delta_written" and fold:
        pytest.skip("a fold leaves no delta to write")
    prefix = _prefix(tmp_path)
    store = PairFile.create(prefix, fold_limit=10 ** 9)
    ref = Counter()
    for a, b in _stream(800):
        store.incr(a, b); ref[(a, b)] += 1
    store.fold(stamp=1)
    for a, b in _stream(100, seed=3):
        store.incr(a, b); ref[(a, b)] += 1
    committed = store.checkpoint(stamp=2)        # state A, "the JSON on disk"
    state_a = dict(ref)

    for a, b in _stream(300, vocab=300, seed=5):
        store.incr(a, b); ref[(a, b)] += 1
    if fold:
        store.fold_limit = 1                     # the next checkpoint folds

    class Died(Exception):
        pass

    def die(p):
        if p == point:
            raise Died(p)
    monkeypatch.setattr(pairfile, "_fault", die)
    with pytest.raises(Died):
        store.checkpoint(stamp=3)
    monkeypatch.setattr(pairfile, "_fault", lambda p: None)
    del store

    survivor = PairFile.open(prefix, committed)
    assert _plain(survivor) == state_a
    assert survivor.mass == sum(state_a.values())
    # life goes on: the next save works and clears what the crash left behind
    survivor.incr("taaa", "taab", 2)
    man = survivor.checkpoint(stamp=4)
    survivor.sweep(man)
    names = set(os.listdir(tmp_path))
    assert not [x for x in names if x.endswith(".tmp")]
    keep = {man["base"], man.get("delta"), man.get("prev_base"), man.get("prev_delta")} - {None}
    assert {x for x in names if ".pairs-" in x or ".delta-" in x} == keep
    final = PairFile.open(prefix, man)
    state_a[("taaa", "taab")] = state_a.get(("taaa", "taab"), 0) + 2
    assert _plain(final) == state_a


def test_sweep_keeps_the_previous_generation(tmp_path):
    """A mirror that copied the JSON a moment ago must still find the file it names."""
    prefix = _prefix(tmp_path)
    store = PairFile.create(prefix, fold_limit=1)
    store.incr("taaa", "taab")
    m1 = store.checkpoint(stamp=1); store.sweep(m1)
    store.incr("taaa", "taac")
    m2 = store.checkpoint(stamp=2); store.sweep(m2)
    assert m2["base"] != m1["base"] and m2["prev_base"] == m1["base"]
    assert os.path.exists(os.path.join(tmp_path, m1["base"]))
    assert len(PairFile.open(prefix, m1)) == 1       # the older manifest still opens
    store.incr("taaa", "taad")
    m3 = store.checkpoint(stamp=3); store.sweep(m3)
    assert not os.path.exists(os.path.join(tmp_path, m1["base"]))


# ---- a damaged file is refused, never read short ---------------------------------

def _committed(tmp_path):
    prefix = _prefix(tmp_path)
    store = PairFile.create(prefix, fold_limit=10 ** 9)
    for a, b in _stream(600):
        store.incr(a, b)
    store.fold(stamp=1)
    store.incr("taaa", "taab")
    return prefix, store.checkpoint(stamp=2)


def test_truncated_base_is_refused(tmp_path):
    prefix, man = _committed(tmp_path)
    p = os.path.join(tmp_path, man["base"])
    data = open(p, "rb").read()
    open(p, "wb").write(data[:-12])              # one whole row short
    with pytest.raises(PairFileError):
        PairFile.open(prefix, man)


def test_flipped_byte_is_refused(tmp_path):
    prefix, man = _committed(tmp_path)
    for name in (man["base"], man["delta"]):
        p = os.path.join(tmp_path, name)
        data = bytearray(open(p, "rb").read())
        data[-5] ^= 0x40
        open(p, "wb").write(bytes(data))
        with pytest.raises(PairFileError):
            PairFile.open(prefix, man)
        data[-5] ^= 0x40
        open(p, "wb").write(bytes(data))
    assert len(PairFile.open(prefix, man)) > 0   # restored: opens again


def test_missing_file_is_refused(tmp_path):
    prefix, man = _committed(tmp_path)
    os.rename(os.path.join(tmp_path, man["delta"]), os.path.join(tmp_path, "gone"))
    with pytest.raises(PairFileError):
        PairFile.open(prefix, man)


def test_manifest_totals_are_checked(tmp_path):
    prefix, man = _committed(tmp_path)
    bad = dict(man); bad["n"] = man["n"] + 1
    with pytest.raises(PairFileError):
        PairFile.open(prefix, bad)
    bad = dict(man); bad["mass"] = man["mass"] - 1
    with pytest.raises(PairFileError):
        PairFile.open(prefix, bad)


# ---- count width ----------------------------------------------------------------

def test_count_saturates_instead_of_raising(tmp_path):
    store = PairFile.create(_prefix(tmp_path), fold_limit=10 ** 9)
    store.incr("taaa", "taab", 2 ** 32 + 5)
    store.incr("taaa", "taac", 7)
    store.fold(stamp=1)                           # must not raise
    assert store.get(("taaa", "taab")) == 2 ** 32 - 1
    assert store.get(("taaa", "taac")) == 7
    assert store.saturated == 1
    store.incr("taaa", "taab")                      # stays pinned
    man = store.checkpoint(stamp=2)
    store.fold(stamp=3)
    assert store.get(("taaa", "taab")) == 2 ** 32 - 1
    assert store.mass == sum(store.values())


def test_newline_in_a_term_is_rejected(tmp_path):
    store = PairFile.create(_prefix(tmp_path))
    with pytest.raises(ValueError):
        store.incr("a\nb", "c")


# ---- recovery without a manifest --------------------------------------------------

def test_recover_finds_the_newest_whole_generation(tmp_path):
    prefix = _prefix(tmp_path)
    store = PairFile.create(prefix, fold_limit=10 ** 9)
    ref = Counter()
    for a, b in _stream(400):
        store.incr(a, b); ref[(a, b)] += 1
    store.fold(stamp=11)
    for a, b in _stream(50, seed=2):
        store.incr(a, b); ref[(a, b)] += 1
    store.checkpoint(stamp=12)
    got = PairFile.recover(prefix)
    assert got is not None
    found, stamp = got
    assert stamp == 12
    assert _plain(found) == dict(ref)
    assert PairFile.recover(str(tmp_path / "nothing_here.json")) is None
