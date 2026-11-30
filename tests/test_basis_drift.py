"""The second-eat burial (CHANGELOG 2.4.2 "Known"; 2.5 spec A).

Feed batch A, then batch B on another topic: on 2.4.2 every A note stopped finding itself
(30/30 -> 0/30). Mechanism: positions were re-elected on every eat AND the vectorizer
statistics the vectors read were live, so a stored vector was "this text against the
statistics of the minute it was eaten" and a query probe was "this text against today's".

2.5 holds ONE basis = (vocab, a snapshot of the vectorizer statistics). Stored vectors, new
vectors and query probes all read the same object, so exact self-match is 1.0 by
construction; a sampled self-gamma drift check decides when a fish that changed topic earns
a new basis (one primitive: FishEngine._adopt_basis), and a large fish says it is stale
instead of silently serving old vectors.

All text is generic. Every run uses tmp_path; HOME is not touched.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from linafish.engine import FishEngine
from linafish.crystallizer_v3 import (
    MIVectorizer, UniversalFish, crystallize as v3_crystallize, gamma,
)

GARDEN = [
    "Tomato seedlings need a sunny window and a pot with good drainage holes.",
    "Compost made from kitchen scraps feeds the soil when it is turned weekly.",
    "Prune the roses in late winter before the new buds begin to swell.",
    "Mulch around the beans keeps the roots cool and holds moisture in summer.",
    "Carrots grow straight in loose sandy soil that has no stones in it.",
    "Water the lettuce early in the morning so the leaves dry before the heat.",
    "Marigolds planted between the rows help keep aphids away from the peppers.",
    "A raised bed warms quickly in spring and drains better than flat ground.",
    "Sow the sunflower seeds after the last frost along the sunny fence line.",
    "Basil and parsley thrive in pots beside the kitchen door all summer long.",
    "Spread leaf mold over the perennial border to feed the worms through winter.",
    "Pinch the tips of the young herbs so the plants grow bushy instead of tall.",
    "Garlic cloves go into the ground in autumn and are harvested the next July.",
    "Squash vines sprawl across the garden bed and need plenty of room to roam.",
    "Rain barrels collect water from the shed roof for the thirsty tomato plants.",
]
PLUMB = [
    "Shut off the main valve before you cut into the copper supply line.",
    "A leaking compression fitting usually needs a quarter turn on the wrench.",
    "Wrap the threaded joint with plumber tape before you screw on the adapter.",
    "The drain trap under the sink holds a small plug of water against sewer gas.",
    "PVC cement sets in seconds so dry fit every pipe before applying any glue.",
    "A running toilet is often just a worn flapper that no longer seals the tank.",
    "Water hammer in the walls comes from fast closing valves and loose pipe straps.",
    "Snake the clogged drain slowly and pull the hair out instead of pushing it.",
    "Sweat the copper joint evenly until the solder is drawn in around the fitting.",
    "The pressure regulator on the main line keeps the faucets from straining hard.",
    "Insulate the pipes in the crawlspace so they do not freeze during a cold snap.",
    "Replace the washer inside the faucet handle when the spout keeps on dripping.",
    "A vent stack lets air into the drain system so the water flows without gurgling.",
    "Flush the water heater each year to clear the mineral sediment from the tank.",
    "Use a basin wrench to reach the nuts hidden behind the bathroom sink bowl.",
]


def _ramp_text(i: int) -> str:
    """Distinct same-topic (garden) sentences without personal content."""
    plants = ["tomato", "pepper", "bean", "squash", "lettuce", "carrot", "basil", "onion", "cucumber", "radish"]
    acts = ["water", "mulch", "prune", "weed", "stake", "thin", "feed", "sow", "harvest", "transplant"]
    places = ["raised bed", "sunny fence line", "kitchen window", "greenhouse shelf", "back border",
              "clay pot", "cold frame", "south slope"]
    times = ["early in spring", "after the last frost", "during the dry summer", "once the soil warms",
             "before the autumn rain", "in the cool of the morning"]
    return (f"Remember to {acts[i % 10]} the {plants[(i * 3) % 10]} plants in the "
            f"{places[(i * 5) % 8]} {times[(i * 7) % 6]} so the garden soil stays healthy "
            f"(note {i}).")


def self_recall(engine, texts) -> int:
    by_text = {c.text.strip(): c.id for c in engine.fish.crystals}
    hit = 0
    for t in texts:
        d = engine.taste_dict(t, top=1)
        m = d.get("matches") or []
        hit += bool(m and by_text.get(t.strip()) == m[0]["id"])
    return hit


def _drifts(results):
    return [r["drift"] for r in results if isinstance(r, dict) and r.get("drift")]


# ---------------------------------------------------------------- 1
def test_two_batch_repro_self_recall_holds(tmp_path):
    e = FishEngine(state_dir=tmp_path / "single", name="t")
    ra = [e.eat(t, source="a") for t in GARDEN]
    assert self_recall(e, GARDEN) >= 13
    rb = [e.eat(t, source="b") for t in PLUMB]
    assert self_recall(e, GARDEN) >= 13, "batch A was buried by batch B"
    assert self_recall(e, PLUMB) >= 13
    assert e.fish.vectors_stale is None
    checked = [d for d in _drifts(rb) if d.get("checked")]
    assert checked, "the drift check never fired during batch B"
    print("drift scores seen during B (single eats):", [round(d["drift"], 3) for d in checked])


def test_two_batch_repro_through_eat_path(tmp_path):
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("\n\n".join(GARDEN) + "\n")
    b.write_text("\n\n".join(PLUMB) + "\n")
    e = FishEngine(state_dir=tmp_path / "path", name="t")
    e.eat_path(a)
    assert self_recall(e, GARDEN) >= 13
    rb = e.eat_path(b)
    assert self_recall(e, GARDEN) >= 13, "batch A was buried by batch B"
    assert self_recall(e, PLUMB) >= 13
    assert e.fish.vectors_stale is None
    assert (rb.get("drift") or {}).get("checked"), "eat_path did not run the drift check once at batch end"
    print("drift after eat_path B:", rb.get("drift"))


# ---------------------------------------------------------------- 2
def test_same_basis_exact_self_match_is_one(tmp_path):
    e = FishEngine(state_dir=tmp_path, name="t")
    for t in GARDEN:
        e.eat(t, source="a")
    f = e.fish
    for c in f.crystals[1:4] + f.crystals[-1:]:
        again = v3_crystallize(c.text, f.vectorizer, vocab=f.vocab)
        assert gamma(again.mi_vector, c.mi_vector) == pytest.approx(1.0)


# ---------------------------------------------------------------- 3
_CLOSED = ("seed soil water root leaf stem bloom petal vine bean tomato pepper squash herb basil mint "
           "sage thyme rake spade hoe trowel shed fence bed row plot pot tray frost rain sun shade heat "
           "cool dry wet damp mulch compost manure sand clay loam stone path gate arch trellis stake "
           "twine bud shoot sprout grow plant sow reap pick prune weed water").split()


def _closed_text(rnd):
    return " ".join(rnd.choices(_CLOSED, k=14)) + "."


def test_stable_topic_many_eats_zero_adoptions(tmp_path, monkeypatch):
    import random
    rnd = random.Random(0)
    monkeypatch.setenv("LINAFISH_DRIFT_MIN_DOCS", "4")
    e = FishEngine(state_dir=tmp_path, name="t")
    for _ in range(80):
        e.eat(_closed_text(rnd), source="g")
    epoch0 = e.fish.epoch
    results = [e.eat(_closed_text(rnd), source="g") for _ in range(100)]
    drifts = _drifts(results)
    checked = [d for d in drifts if d.get("checked")]
    gate = max(4, -(-5 * e.fish.vectorizer.doc_count // 100))
    assert 5 <= len(checked) <= 100 // 4 + 2, f"gate not re-armed: {len(checked)} checks in 100 eats"
    assert not any(d.get("adopted") for d in drifts)
    assert e.fish.epoch == epoch0
    print(f"stable closed-vocab: {len(checked)} checks/100 eats (gate~{gate}), min drift "
          f"{min(d['drift'] for d in checked):.3f}")


def test_gate_persists_across_reload(tmp_path):
    e = FishEngine(state_dir=tmp_path, name="t")
    for t in GARDEN:
        e.eat(t, source="a")
    e._save_state()
    e2 = FishEngine(state_dir=tmp_path, name="t")
    assert e2.fish.last_drift_check_docs == e.fish.last_drift_check_docs is not None


# ---------------------------------------------------------------- 4
def _stale_fish(tmp_path):
    e = FishEngine(state_dir=tmp_path, name="t", revec_sync_max=10)
    for t in GARDEN:
        e.eat(t, source="a")
    for t in PLUMB:
        e.eat(t, source="b")
    return e


def test_large_fish_marks_stale_and_revectorize_clears(tmp_path):
    e = _stale_fish(tmp_path)
    vs = e.fish.vectors_stale
    assert isinstance(vs, dict) and vs.get("reason")
    d = e.taste_dict(GARDEN[0], top=1)
    assert d["stale"] is True and d.get("stale_reason")
    assert e.taste(GARDEN[0], top=1).startswith("[stale]")
    assert "vectors_stale" in json.loads(e.health())
    assert json.loads(e.health())["vectors_stale"]["reason"]

    assert self_recall(e, GARDEN) >= 13, "a large fish buried batch A while stale (it must keep its old basis)"
    e2 = FishEngine(state_dir=tmp_path, name="t", revec_sync_max=10)
    assert e2.fish.vectors_stale, "stale did not persist across reload"

    r = e2.revectorize_all()
    assert r["revectorized"] and e2.fish.vectors_stale is None
    assert e2.taste_dict(GARDEN[0], top=1)["stale"] is False
    assert self_recall(e2, GARDEN) >= 13


# ---------------------------------------------------------------- 5
def test_stale_does_not_clear_when_revectorize_fails(tmp_path, monkeypatch):
    e = _stale_fish(tmp_path)
    assert e.fish.vectors_stale
    victim = GARDEN[3]
    orig = MIVectorizer.mi_ache_vector

    def boom(self, text, vocab):
        if text == victim:
            raise RuntimeError("synthetic failure")
        return orig(self, text, vocab)

    monkeypatch.setattr(MIVectorizer, "mi_ache_vector", boom)
    r = e.revectorize_all()
    assert r["failed"] == 1
    assert e.fish.vectors_stale, "stale cleared although a crystal failed to revectorize"


# ---------------------------------------------------------------- 6
def test_old_fish_without_live_file_loads_as_basis_not_stale(tmp_path):
    e = FishEngine(state_dir=tmp_path, name="t")
    for t in GARDEN:
        e.eat(t, source="a")
    live = Path(e.fish.live_vectorizer_path)
    assert live.exists() and live.name == "mi_vectorizer_live.json"
    live.unlink()
    e2 = FishEngine(state_dir=tmp_path, name="t")
    assert e2.fish.vectors_stale is None
    assert e2.fish.live_vectorizer.doc_count == e2.fish.vectorizer.doc_count > 0
    assert e2.taste_dict(GARDEN[0], top=1)["ok"] is True


# ---------------------------------------------------------------- 7
def test_re_eat_and_go_batch_route_through_adopt(tmp_path, monkeypatch):
    from linafish import quickstart

    calls = []
    orig = FishEngine._adopt_basis

    def spy(self, candidate_vocab, reason, drift=None, revectorize=None):
        calls.append(reason)
        return orig(self, candidate_vocab, reason, drift, revectorize)

    monkeypatch.setattr(FishEngine, "_adopt_basis", spy)

    stray = []
    real_vocab = UniversalFish.__dict__.get("vocab")
    assert real_vocab is None  # plain attribute on master / 2.5; we install a recording property

    def _get(self):
        return self.__dict__.get("_vocab_v", [])

    def _set(self, v):
        caller = sys._getframe(1).f_code.co_name
        if caller not in ("__init__", "_load_state", "adopt_basis", "_adopt_basis"):
            stray.append(caller)
        self.__dict__["_vocab_v"] = v

    monkeypatch.setattr(UniversalFish, "vocab", property(_get, _set), raising=False)

    # --- _re_eat_locked
    e = FishEngine(state_dir=tmp_path / "re", name="t")
    for t in GARDEN:
        e.eat(t, source="a")
    n0 = len(calls)
    pend = tmp_path / "re" / "t_pending.jsonl"
    pend.write_text("".join(json.dumps({"text": t, "source": "p"}) + "\n" for t in PLUMB))
    e._re_eat_locked()
    assert "re_eat" in calls[n0:], calls

    # --- quickstart.go batch path (>= 200 passages)
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    for i in range(210):
        (corpus / f"n{i:03d}.md").write_text(_ramp_text(i) + " " + _ramp_text(i + 300) + "\n")
    n1 = len(calls)
    quickstart.go(source=str(corpus), name="g", state_dir=str(tmp_path / "go"), serve=False)
    assert "first" in calls[n1:], calls
    assert not stray, f"fish.vocab assigned outside the adoption primitive by: {stray}"


# ---------------------------------------------------------------- 8
def test_cli_eat_prints_revectorize_hint_when_stale(tmp_path):
    fa = tmp_path / "a.txt"
    fb = tmp_path / "b.txt"
    fa.write_text("\n\n".join(GARDEN) + "\n")
    fb.write_text("\n\n".join(PLUMB) + "\n")
    home = tmp_path / "home"
    home.mkdir()
    env = dict(os.environ, HOME=str(home), LINAFISH_REVEC_SYNC_MAX="5", LINAFISH_DRIFT_MIN_DOCS="4",
               PYTHONIOENCODING="utf-8")
    sd = tmp_path / "state"
    cmd = [sys.executable, "-m", "linafish", "eat"]
    r1 = subprocess.run(cmd + [str(fa), "-n", "t", "--state-dir", str(sd)], env=env, capture_output=True,
                        text=True, stdin=subprocess.DEVNULL, timeout=300)
    r2 = subprocess.run(cmd + [str(fb), "-n", "t", "--state-dir", str(sd)], env=env, capture_output=True,
                        text=True, stdin=subprocess.DEVNULL, timeout=300)
    assert r1.returncode == 0 and r2.returncode == 0, (r1.stderr, r2.stderr)
    assert "linafish revectorize" not in r1.stdout
    assert "basis re-elected" not in r1.stdout, r1.stdout
    assert "linafish revectorize" in r2.stdout, r2.stdout


# ---------------------------------------------------------------- 9
def test_compact_still_clears_stale(tmp_path):
    """compact() reuses revectorize_all; it must clear the stale flag the same way."""
    e = _stale_fish(tmp_path)
    assert e.fish.vectors_stale
    r = e.compact()
    assert r.get("revectorized") and e.fish.vectors_stale is None


# ---------------------------------------------------------------- 10
def test_new_topic_without_self_gamma_drift_still_adapts(tmp_path):
    """Topic lock guard: self-gamma over OLD crystals cannot see a new topic; the novelty signal
    (tokens of recent docs the basis never saw) must adopt (small fish) or flag stale (large)."""
    import random
    rnd = random.Random(1)
    pool = ("pipe valve wrench flange gasket solder flux drain trap vent faucet washer coupling "
            "elbow union torch putty fitting pressure leak seal thread copper brass joint").split()
    e = FishEngine(state_dir=tmp_path, name="t")
    for t in GARDEN * 3:
        e.eat(t + f" {rnd.random():.4f}".replace(".", "x") if False else t, source="a")
    results = [e.eat(" ".join(rnd.choices(pool, k=14)) + ".", source="b") for _ in range(40)]
    fired = [d for d in _drifts(results) if d.get("adopted") or d.get("stale")]
    assert fired and fired[0].get("novel", 0) >= 0.15


# ---------------------------------------------------------------- 11
def test_log_offsets_survive_an_in_eat_adoption(tmp_path):
    """An adoption rewrites the crystal log; every crystal's _log_off must follow, or the next
    repersist_tail (eat_many tail) refuses and formations/couplings never reach disk."""
    e = FishEngine(state_dir=tmp_path, name="t", drift_floor=1.01, drift_min_docs=1, drift_min_frac=0.0)
    for t in GARDEN[:3]:
        e.eat(t, source="a")
    r = e.eat(GARDEN[3], source="a")
    assert (r.get("drift") or {}).get("adopted"), r
    data = open(e.fish.crystal_log_path, "rb").read()
    starts, pos = [], 0
    for line in data.splitlines(keepends=True):
        starts.append(pos)
        pos += len(line)
    assert [c._log_off for c in e.fish.crystals] == starts
    e.eat_many(GARDEN[4:7], source="b")
    assert e.degraded["repersist_tail"] == 0


# ---------------------------------------------------------------- 12
def test_duplicate_does_not_feed_learner_or_open_a_check(tmp_path):
    e = FishEngine(state_dir=tmp_path, name="t", dedupe=True)
    for t in GARDEN[:5]:
        e.eat(t, source="a")
    n = e.fish.live_vectorizer.doc_count
    r = e.eat(GARDEN[0], source="a")
    assert r["crystals_added"] == 0 and r["reason"] == "duplicate" and "drift" not in r
    assert e.fish.live_vectorizer.doc_count == n
    e.eat_many(GARDEN[:5], source="a")
    assert e.fish.live_vectorizer.doc_count == n
