"""linafish#123 - the LEARNER keeps its whole pair table on disk; the basis stays a Counter.

What these pin, against a plain uncapped in-memory vectorizer fed the same text:
  * a small fish (under the bound) keeps today's file, byte for byte, and makes no sidecar;
  * past the bound nothing is dropped, mi() and get_vocab() are equal, no truncation warning;
  * an older linafish opening the new file sees an ordinary truncated learner, never an empty one;
  * a legacy JSON of any size still loads, by either read path;
  * a crash at any point of a save leaves the previous save or the new one, whole;
  * adoption builds the same basis from a disk learner as from an in-memory one.
Fixtures are generated neutral tokens.
"""
import json
import logging
import os
import random
from collections import Counter

import pytest

import linafish.crystallizer_v3 as cz
from linafish import pairfile
from linafish.crystallizer_v3 import MIVectorizer, UniversalFish
from linafish.pairfile import PairFile

WORDS = ["w" + chr(97 + i) * 3 for i in range(26)] + ["v" + chr(97 + i) * 4 for i in range(14)]


def _docs(n=40, seed=1, length=40):
    r = random.Random(seed)
    return [" ".join(r.choice(WORDS) for _ in range(length)) for _ in range(n)]


@pytest.fixture
def disk_env(monkeypatch):
    """Bound of 20 pairs, so a toy corpus is 'a large fish'."""
    monkeypatch.setenv("LINAFISH_MAX_PAIR_COUNTS", "20")
    monkeypatch.setenv("LINAFISH_LEARNER_DISK_MIN", "0")
    monkeypatch.delenv("LINAFISH_LEARNER_ON_DISK", raising=False)
    monkeypatch.setattr(cz, "_TRUNCATION_WARNED", set(), raising=False)
    monkeypatch.setattr(cz, "_PAIR_TRUNCATION_WARNED", set(), raising=False)


def _learner(docs, disk=True):
    v = MIVectorizer()
    v.disk_pairs = disk
    for d in docs:
        v.feed(d)
    return v


def _reference(docs):
    """Uncapped, in memory: what master computes when nothing is dropped."""
    return _learner(docs, disk=False)


def _all_pairs(ref):
    return list(ref.pair_counts.keys())


def _same_stats(v, ref):
    assert len(v.pair_counts) == len(ref.pair_counts)
    assert dict(v.pair_counts.items()) == dict(ref.pair_counts.items())
    for a, b in _all_pairs(ref):
        assert v.mi(a, b) == ref.mi(a, b), (a, b)          # exact, not approx
    assert v.mi("waaa", "nosuchword") == 0.0
    for size in (5, 12, 40):
        for d in (None, 4.0, 1.0):
            assert v.get_vocab(size=size, d=d) == ref.get_vocab(size=size, d=d)


def _sidecars(d):
    return sorted(x for x in os.listdir(d) if ".pairs-" in x or ".delta-" in x)


# ---- small fish: today's format, untouched ---------------------------------------

def test_small_fish_keeps_todays_file(tmp_path, monkeypatch):
    monkeypatch.delenv("LINAFISH_MAX_PAIR_COUNTS", raising=False)
    monkeypatch.delenv("LINAFISH_LEARNER_DISK_MIN", raising=False)
    docs = _docs()
    a, b = _learner(docs, disk=True), _learner(docs, disk=False)
    pa, pb = str(tmp_path / "a" / "live.json"), str(tmp_path / "b" / "live.json")
    a.save(pa); b.save(pb)
    assert open(pa, "rb").read() == open(pb, "rb").read()
    assert _sidecars(tmp_path / "a") == []
    assert isinstance(a.pair_counts, Counter)
    back = MIVectorizer(); back.disk_pairs = True; back.load(pa)
    assert isinstance(back.pair_counts, Counter)
    assert dict(back.pair_counts) == dict(b.pair_counts)


# ---- large fish: nothing dropped --------------------------------------------------

def test_large_learner_keeps_every_pair(tmp_path, disk_env, capsys, caplog):
    docs = _docs()
    ref = _reference(docs)
    assert len(ref.pair_counts) > 200
    v = _learner(docs)
    path = str(tmp_path / "mi_vectorizer_live.json")
    with caplog.at_level(logging.WARNING):
        v.save(path)
        assert isinstance(v.pair_counts, PairFile)
        _same_stats(v, ref)
        back = MIVectorizer(); back.disk_pairs = True
        back.load(path)
    assert isinstance(back.pair_counts, PairFile)
    _same_stats(back, ref)
    assert back.pair_mass_true_total == ref.pair_mass_true_total
    out = capsys.readouterr()
    assert "TRUNCATED" not in out.err and "TRUNCATED" not in out.out
    assert "dropped at save" not in caplog.text
    assert _sidecars(tmp_path)


def test_feed_save_load_cycles_match_the_reference(tmp_path, disk_env):
    path = str(tmp_path / "mi_vectorizer_live.json")
    ref = MIVectorizer()
    v = MIVectorizer(); v.disk_pairs = True
    for round_ in range(6):
        for d in _docs(n=8, seed=round_):
            v.feed(d); ref.feed(d)
        if round_ == 3:
            v.pair_counts.fold_limit = 1          # force a fold on this save
        v.save(path)
        v = MIVectorizer(); v.disk_pairs = True
        v.load(path)
        _same_stats(v, ref)
    assert v.doc_count == ref.doc_count


# ---- an older linafish opening the new file ---------------------------------------

def test_old_reader_sees_an_ordinary_truncated_learner(tmp_path, disk_env, caplog):
    docs = _docs()
    ref = _reference(docs)
    v = _learner(docs)
    path = str(tmp_path / "mi_vectorizer_live.json")
    v.save(path)
    raw = json.load(open(path))
    # the plain keys an old version reads are all present and honest
    assert 0 < len(raw["pair_counts"]) <= 20
    assert raw["pair_counts_kept"] == len(raw["pair_counts"])
    assert raw["pair_counts_total"] == len(ref.pair_counts)
    assert raw["pair_counts_true_total"] == len(ref.pair_counts)
    assert raw["pair_mass_true_total"] == ref.pair_mass_true_total
    for k, c in raw["pair_counts"].items():
        a, b = k.split("|")
        assert ref.pair_counts[(a, b)] == c
    # exactly the pairs master's own valve keeps (by contribution; no ties in this corpus)
    legacy = str(tmp_path / "legacy.json")
    ref.save(legacy)
    assert set(raw["pair_counts"]) == set(json.load(open(legacy))["pair_counts"])
    # and the old code path loads it as it loads any truncated file
    old = MIVectorizer()                                   # disk_pairs off = the old reader
    with caplog.at_level(logging.WARNING):
        old.load(path)
    assert isinstance(old.pair_counts, Counter)
    assert len(old.pair_counts) == len(raw["pair_counts"])
    assert old.pair_counts_true_total == len(ref.pair_counts)
    assert old.doc_count == ref.doc_count
    assert "dropped at save" in caplog.text


def test_old_version_save_in_between_is_noticed(tmp_path, disk_env, caplog):
    """An old version loads and saves (the manifest is gone, the sidecar is still there)."""
    docs = _docs()
    ref = _reference(docs)
    path = str(tmp_path / "mi_vectorizer_live.json")
    _learner(docs).save(path)
    old = MIVectorizer(); old.load(path); old.save(path)      # old code: capped, no manifest
    assert "pairs_sidecar" not in json.load(open(path))
    new = MIVectorizer(); new.disk_pairs = True
    new.load(path)
    assert isinstance(new.pair_counts, PairFile)              # nothing learned in between:
    assert len(new.pair_counts) == len(ref.pair_counts)       # the sidecar is still current
    assert new.learner_gap_docs == 0
    # but if the old version also ATE, the sidecar is behind and that is said out loud
    old = MIVectorizer(); old.load(path)
    for d in _docs(n=30, seed=99):
        old.feed(d)
    old.save(path)
    newer = MIVectorizer(); newer.disk_pairs = True
    with caplog.at_level(logging.WARNING):
        newer.load(path)
    assert isinstance(newer.pair_counts, Counter)             # falls back to what the file holds
    assert newer.learner_gap_docs == 30
    assert "sidecar" in caplog.text and "revectorize" in caplog.text
    assert _sidecars(tmp_path)                                # and nothing was deleted


# ---- legacy JSON ------------------------------------------------------------------

@pytest.mark.parametrize("scan", [True, False])
def test_legacy_json_loads_by_either_path(tmp_path, monkeypatch, scan):
    docs = _docs(n=60)
    ref = _reference(docs)
    path = str(tmp_path / "mi_vectorizer_live.json")
    monkeypatch.setenv("LINAFISH_MAX_PAIR_COUNTS", "0")
    ref.save(path)                                            # today's format, complete
    legacy_bytes = open(path, "rb").read()
    monkeypatch.setenv("LINAFISH_LEARNER_DISK_MIN", "0")
    monkeypatch.setattr(cz, "_SCAN_MIN_BYTES", 0 if scan else 10 ** 12)
    v = MIVectorizer(); v.disk_pairs = True
    v.load(path)
    assert isinstance(v.pair_counts, PairFile if scan else Counter)
    _same_stats(v, ref)
    assert open(path, "rb").read() == legacy_bytes            # a load never rewrites
    v.save(path)
    again = MIVectorizer(); again.disk_pairs = True; again.load(path)
    assert isinstance(again.pair_counts, PairFile)
    _same_stats(again, ref)


def test_scan_falls_back_on_keys_it_does_not_understand(tmp_path, monkeypatch):
    """The streaming reader only trusts itself when its count equals the file's own."""
    path = str(tmp_path / "live.json")
    data = {"token_counts": {"alpha": 3, "beta": 3, "x1": 2},
            "pair_counts": {"alpha|beta": 2, "alpha|x1": 1, "beta|x1": 1},
            "doc_count": 2, "token_doc_counts": {"alpha": 2, "beta": 2, "x1": 1},
            "token_last_doc": {}, "pair_counts_kept": 3, "pair_counts_total": 3}
    json.dump(data, open(path, "w"))
    monkeypatch.setenv("LINAFISH_LEARNER_DISK_MIN", "0")
    monkeypatch.setattr(cz, "_SCAN_MIN_BYTES", 0)
    v = MIVectorizer(); v.disk_pairs = True
    v.load(path)
    assert dict(v.pair_counts.items()) == {("alpha", "beta"): 2, ("alpha", "x1"): 1, ("beta", "x1"): 1}


# ---- crash points through the real save --------------------------------------------

@pytest.mark.parametrize("point", ["base_tmp_written", "base_written", "delta_written",
                                   "manifest_written"])
def test_crash_during_save_leaves_old_or_new_whole(tmp_path, disk_env, monkeypatch, point):
    path = str(tmp_path / "mi_vectorizer_live.json")
    docs_a, docs_b = _docs(n=30, seed=1), _docs(n=10, seed=2)
    ref_a = _reference(docs_a)
    ref_b = _reference(docs_a + docs_b)
    v = _learner(docs_a)
    v.save(path)
    v.pair_counts.fold_limit = 10 ** 9
    for d in _docs(n=1, seed=50):                 # a committed delta on top of the base
        v.feed(d); ref_a.feed(d); ref_b.feed(d)
    v.save(path)
    for d in docs_b:
        v.feed(d)
    if point.startswith("base"):
        v.pair_counts.fold_limit = 1

    class Died(Exception):
        pass

    def die(p):
        if p == point:
            raise Died(p)
    monkeypatch.setattr(pairfile, "_fault", die)
    with pytest.raises(Died):
        v.save(path)
    monkeypatch.setattr(pairfile, "_fault", lambda p: None)
    del v

    back = MIVectorizer(); back.disk_pairs = True
    back.load(path)
    assert isinstance(back.pair_counts, PairFile)
    want = ref_b if point == "manifest_written" else ref_a
    _same_stats(back, want)
    assert back.doc_count == want.doc_count
    back.feed(docs_b[0])
    back.save(path)                               # and the next save is clean
    assert not [x for x in os.listdir(tmp_path) if x.endswith(".tmp") and "pairs" in x]


def test_damaged_sidecar_is_loud_and_falls_back(tmp_path, disk_env, caplog):
    docs = _docs()
    ref = _reference(docs)
    path = str(tmp_path / "mi_vectorizer_live.json")
    _learner(docs).save(path)
    man = json.load(open(path))["pairs_sidecar"]
    p = os.path.join(tmp_path, man["base"])
    data = open(p, "rb").read()
    open(p, "wb").write(data[:-12])
    v = MIVectorizer(); v.disk_pairs = True
    with caplog.at_level(logging.WARNING):
        v.load(path)
    assert "sidecar" in caplog.text
    assert isinstance(v.pair_counts, Counter)                 # the block in the JSON, honestly short
    assert 0 < len(v.pair_counts) <= 20
    assert v.pair_counts_true_total == len(ref.pair_counts)


# ---- the fish: learner on disk, basis a Counter -------------------------------------

def _fish(tmp_path, name, docs, on_disk, monkeypatch):
    monkeypatch.setenv("LINAFISH_LEARNER_ON_DISK", "1" if on_disk else "0")
    f = UniversalFish(state_dir=str(tmp_path / name))
    f.learn(docs)
    f._save_state()
    return f


@pytest.mark.parametrize("cap", ["0", "20"])
def test_adoption_builds_the_same_basis(tmp_path, monkeypatch, cap):
    monkeypatch.setenv("LINAFISH_MAX_PAIR_COUNTS", cap)
    monkeypatch.setenv("LINAFISH_LEARNER_DISK_MIN", "0")
    docs = _docs(n=50)
    disk = _fish(tmp_path, "disk", docs, True, monkeypatch)
    mem = _fish(tmp_path, "mem", docs, False, monkeypatch)
    assert isinstance(disk.live_vectorizer.pair_counts, PairFile)
    assert isinstance(mem.live_vectorizer.pair_counts, Counter)
    vocab = mem.live_vectorizer.get_vocab(size=10, d=4.0)
    assert disk.live_vectorizer.get_vocab(size=10, d=4.0) == vocab
    monkeypatch.setenv("LINAFISH_LEARNER_ON_DISK", "1"); disk.adopt_basis(vocab)
    monkeypatch.setenv("LINAFISH_LEARNER_ON_DISK", "0"); mem.adopt_basis(vocab)
    assert isinstance(disk.vectorizer.pair_counts, Counter)   # the basis stays a Counter
    assert dict(disk.vectorizer.pair_counts) == dict(mem.vectorizer.pair_counts)
    assert disk.vectorizer.basis_slim == mem.vectorizer.basis_slim
    assert disk.vectorizer.pair_mass_true_total == mem.vectorizer.pair_mass_true_total
    assert disk.vectorizer.pair_counts_true_total == mem.vectorizer.pair_counts_true_total
    assert disk.epoch == mem.epoch and disk.frozen
    for text in docs[:5]:
        assert disk.vectorizer.vectorize(text, vocab) == mem.vectorizer.vectorize(text, vocab)
    if disk.parser is not None:
        assert disk.parser.mi_context == mem.parser.mi_context
    # the basis FILE is what a restart reads: same pairs there too
    bd = json.load(open(disk.vectorizer_path)); bm = json.load(open(mem.vectorizer_path))
    assert bd["pair_counts"] == bm["pair_counts"]
    assert bd["basis_epoch"] == bm["basis_epoch"] and bd["doc_count"] == bm["doc_count"]
    assert isinstance(disk.live_vectorizer.pair_counts, PairFile)
    assert len(disk.live_vectorizer.pair_counts) == len(mem.live_vectorizer.pair_counts) or cap != "0"


def test_fish_restart_keeps_the_whole_learner(tmp_path, disk_env, monkeypatch):
    docs = _docs(n=50)
    ref = _reference(docs)
    f = _fish(tmp_path, "one", docs, True, monkeypatch)
    f.adopt_basis(f.live_vectorizer.get_vocab(size=10, d=4.0))
    f._save_state()
    g = UniversalFish(state_dir=str(tmp_path / "one"))
    assert isinstance(g.live_vectorizer.pair_counts, PairFile)
    assert isinstance(g.vectorizer.pair_counts, Counter)
    _same_stats(g.live_vectorizer, ref)
    more = _docs(n=5, seed=77)
    g.learn(more); g._save_state()
    for d in more:
        ref.feed(d)
    h = UniversalFish(state_dir=str(tmp_path / "one"))
    _same_stats(h.live_vectorizer, ref)


def test_grounding_reads_the_disk_learner(tmp_path, disk_env):
    from linafish import grounding
    docs = _docs()
    ref = _reference(docs)
    v = _learner(docs)
    v.save(str(tmp_path / "mi_vectorizer_live.json"))
    toks = WORDS[:6]
    assert grounding.pair_evidence(toks, v) == grounding.pair_evidence(toks, ref)
    assert grounding.verdict(" ".join(toks), v) == grounding.verdict(" ".join(toks), ref)


def test_switch_off_keeps_master_behaviour(tmp_path, monkeypatch):
    monkeypatch.setenv("LINAFISH_MAX_PAIR_COUNTS", "20")
    monkeypatch.setenv("LINAFISH_LEARNER_DISK_MIN", "0")
    f = _fish(tmp_path, "off", _docs(), False, monkeypatch)
    assert isinstance(f.live_vectorizer.pair_counts, Counter)
    assert _sidecars(tmp_path / "off") == []
    assert len(json.load(open(f.live_vectorizer_path))["pair_counts"]) == 20


def test_a_disk_learner_past_the_cap_gives_the_uncapped_basis(tmp_path, monkeypatch):
    """linafish#124 on this path too: the cap bounds the learner's file, never the basis."""
    monkeypatch.setenv("LINAFISH_LEARNER_DISK_MIN", "0")
    docs, got = _docs(n=50), {}
    for cap in ("0", "20"):
        monkeypatch.setenv("LINAFISH_MAX_PAIR_COUNTS", cap)
        f = _fish(tmp_path, "cap" + cap, docs, True, monkeypatch)
        assert isinstance(f.live_vectorizer.pair_counts, PairFile)
        f.adopt_basis(f.live_vectorizer.get_vocab(size=10, d=4.0))
        got[cap] = dict(f.vectorizer.pair_counts)
        on_disk = MIVectorizer(); on_disk.load(f.vectorizer_path)
        assert dict(on_disk.pair_counts) == got[cap], "file and memory must agree"
    assert len(got["0"]) > 20 and got["20"] == got["0"]
