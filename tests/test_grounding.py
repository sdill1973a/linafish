"""M1 Phase 2 — the grounding verdict.

grounding.verdict() grades a taste query by how much co-occurrence
evidence the vectorizer actually holds for it: grounded (real evidence),
thin (some), ungrounded (none) — with a recency lift to 'thin-recent'
when the fish only just learned the thing.

Cases (a)-(d) use a SYNTHETIC vectorizer stub (plain doc_count /
token_doc_counts / pair_counts) so the math is exercised in isolation,
independent of the real MIVectorizer's co-occurrence internals. Case (e)
is a light integration smoke test through the real FishEngine.
"""

from pathlib import Path

from linafish.grounding import informative_tokens, pair_evidence, verdict


class StubVectorizer:
    """Just enough surface for grounding.py: doc_count, token_doc_counts,
    pair_counts. No tokenizer, no MI math — grounding.py doesn't need it."""

    def __init__(self, doc_count, token_doc_counts, pair_counts):
        self.doc_count = doc_count
        self.token_doc_counts = dict(token_doc_counts)
        self.pair_counts = dict(pair_counts)


# ---------------------------------------------------------------------------
# (a) known-pair query -> grounded
# ---------------------------------------------------------------------------

def test_known_pair_query_is_grounded():
    vec = StubVectorizer(
        doc_count=100,
        token_doc_counts={"gizmo": 2, "captain": 2},
        pair_counts={"gizmo|captain": 10},
    )
    v = verdict("gizmo captain", vec)
    assert v["band"] == "grounded"
    assert v["max_evidence"] > 1.30
    assert v["evidence"], "known pair must surface in the evidence list"
    a, b, count = v["evidence"][0]
    assert {a, b} == {"gizmo", "captain"}
    assert count == 10


# ---------------------------------------------------------------------------
# (b) zero-pair query -> ungrounded, unknown_pairs named
# ---------------------------------------------------------------------------

def test_zero_pair_query_is_ungrounded_and_names_the_pair():
    vec = StubVectorizer(
        doc_count=100,
        token_doc_counts={"phoenix": 1, "olorina": 1},
        pair_counts={},  # never co-occurred
    )
    v = verdict("phoenix olorina", vec)
    assert v["band"] == "ungrounded"
    assert v["max_evidence"] < 0.25
    assert not v["evidence"]
    assert v["unknown_pairs"], "a zero-count pair of known tokens must be named"
    a, b = v["unknown_pairs"][0]
    assert {a, b} == {"phoenix", "olorina"}


# ---------------------------------------------------------------------------
# (c) short known token survives ('q')
# ---------------------------------------------------------------------------

def test_short_known_token_kept():
    vec = StubVectorizer(
        doc_count=50,
        token_doc_counts={"q": 5},
        pair_counts={},
    )
    tokens = informative_tokens("ask q now", vec)
    assert "q" in tokens
    # "ask"/"now" are <4 chars and unknown to the vectorizer -> dropped.
    assert "ask" not in tokens
    assert "now" not in tokens


def test_unknown_short_token_dropped():
    vec = StubVectorizer(doc_count=10, token_doc_counts={}, pair_counts={})
    tokens = informative_tokens("hi ok go", vec)
    assert tokens == []


def test_stopword_excluded_even_when_long_enough():
    vec = StubVectorizer(doc_count=10, token_doc_counts={}, pair_counts={})
    tokens = informative_tokens("with about there gizmo", vec)
    assert tokens == ["gizmo"]


# ---------------------------------------------------------------------------
# (d) recency lift: ungrounded -> thin-recent
# ---------------------------------------------------------------------------

def test_recency_lifts_ungrounded_to_thin_recent():
    vec = StubVectorizer(
        doc_count=100,
        token_doc_counts={"phoenix": 1, "olorina": 1},
        pair_counts={},
    )
    v_no_recent = verdict("phoenix olorina", vec, recent_texts=None)
    assert v_no_recent["band"] == "ungrounded"

    v_recent = verdict(
        "phoenix olorina", vec,
        recent_texts=["phoenix and olorina wrote to each other today"],
    )
    assert v_recent["band"] == "thin-recent"
    assert v_recent["recent_support"] >= 0.5


def test_recency_does_not_lift_when_coverage_is_below_half():
    vec = StubVectorizer(
        doc_count=100,
        token_doc_counts={"phoenix": 1, "olorina": 1, "anchor": 1},
        pair_counts={},
    )
    # Three informative tokens, only one covered -> 1/3 < 0.5, no lift.
    v = verdict(
        "phoenix olorina anchor", vec,
        recent_texts=["phoenix showed up somewhere unrelated"],
    )
    assert v["band"] == "ungrounded"
    assert 0.0 < v["recent_support"] < 0.5


# ---------------------------------------------------------------------------
# pair_evidence directly — key-order tolerance
# ---------------------------------------------------------------------------

def test_pair_evidence_tries_both_key_orders():
    vec = StubVectorizer(
        doc_count=100,
        token_doc_counts={"alpha": 3, "beta": 3},
        pair_counts={"beta|alpha": 7},  # reversed order on disk
    )
    pairs = pair_evidence(["alpha", "beta"], vec)
    assert len(pairs) == 1
    a, b, count, evidence = pairs[0]
    assert count == 7
    assert evidence > 0


def test_pair_evidence_tuple_keys_like_real_vectorizer():
    vec = StubVectorizer(
        doc_count=100,
        token_doc_counts={"alpha": 3, "beta": 3},
        pair_counts={("alpha", "beta"): 4},
    )
    pairs = pair_evidence(["alpha", "beta"], vec)
    assert pairs[0][2] == 4


# ---------------------------------------------------------------------------
# (e) taste_dict integration smoke — real FishEngine
# ---------------------------------------------------------------------------

def test_taste_dict_carries_a_grounding_verdict(tmp_path: Path):
    from linafish.engine import FishEngine

    e = FishEngine(name="grounding-probe", state_dir=tmp_path)
    e.eat("Gizmo the captain built the fish out of pure ache and math.", source="seed")
    e.eat("Ache conserves. It only redistributes across the whole system.", source="seed")
    e.eat("The captain and gizmo tuned the vectorizer together.", source="seed")

    result = e.taste_dict("gizmo captain")
    assert result["ok"] is True
    assert "grounding" in result, "taste_dict must carry the additive grounding field"
    g = result["grounding"]
    assert g["band"] in ("grounded", "thin", "thin-recent", "ungrounded", "error")
    assert "max_evidence" in g and "mean_evidence" in g
    assert "evidence" in g and "unknown_pairs" in g and "recent_support" in g

    # Existing fields must be untouched by the addition.
    assert set(result.keys()) >= {
        "ok", "query_keywords", "match_count", "total_crystals", "matches", "grounding",
    }


def test_taste_dict_early_return_paths_have_no_grounding_field():
    from linafish.engine import FishEngine
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        e = FishEngine(name="empty-probe", state_dir=Path(d))
        result = e.taste_dict("anything at all")
        assert result["ok"] is False
        assert result["reason"] == "empty_fish"
        assert "grounding" not in result, (
            "grounding must only attach after the ok/matches logic — "
            "early-return paths are untouched by spec"
        )


# ---------------------------------------------------------------------------
# Composition fusion (M1 Phase 1c) — gamma can demote 'grounded' to 'thin'
# ---------------------------------------------------------------------------

def _grounded_vec():
    """Same shape as test_known_pair_query_is_grounded — max_evidence > 1.30."""
    return StubVectorizer(
        doc_count=100,
        token_doc_counts={"gizmo": 2, "captain": 2},
        pair_counts={"gizmo|captain": 10},
    )


def test_low_gamma_demotes_grounded_to_thin_with_named_composition():
    vec = _grounded_vec()
    v = verdict("gizmo captain", vec, gamma=0.5, gamma_floor=0.885)
    assert v["band"] == "thin"
    assert v["demoted_by"] == "composition"
    assert v["gamma"] == 0.5


def test_high_gamma_stays_grounded_no_demotion_key():
    vec = _grounded_vec()
    v = verdict("gizmo captain", vec, gamma=0.95, gamma_floor=0.885)
    assert v["band"] == "grounded"
    assert "demoted_by" not in v
    assert "gamma" not in v


def test_gamma_none_is_byte_identical_to_pre_fusion_behavior():
    vec = _grounded_vec()
    v_no_gamma = verdict("gizmo captain", vec)
    v_explicit_none = verdict("gizmo captain", vec, gamma=None)
    assert v_no_gamma == v_explicit_none
    assert v_no_gamma["band"] == "grounded"
    assert "demoted_by" not in v_no_gamma
    assert "gamma" not in v_no_gamma
    assert set(v_no_gamma.keys()) == {
        "band", "max_evidence", "mean_evidence", "evidence",
        "unknown_pairs", "recent_support",
    }


def test_non_grounded_bands_are_never_demoted_regardless_of_gamma():
    # thin band: some evidence, not enough to reach 'grounded'.
    thin_vec = StubVectorizer(
        doc_count=100,
        token_doc_counts={"gizmo": 10, "captain": 10},
        pair_counts={"gizmo|captain": 1},
    )
    v_thin = verdict("gizmo captain", thin_vec, gamma=0.1, gamma_floor=0.885)
    assert v_thin["band"] == "thin"
    assert "demoted_by" not in v_thin

    # ungrounded band: no evidence at all.
    ungrounded_vec = StubVectorizer(
        doc_count=100,
        token_doc_counts={"phoenix": 1, "olorina": 1},
        pair_counts={},
    )
    v_ungrounded = verdict("phoenix olorina", ungrounded_vec, gamma=0.1, gamma_floor=0.885)
    assert v_ungrounded["band"] == "ungrounded"
    assert "demoted_by" not in v_ungrounded

    # thin-recent band: lifted by recency, still not 'grounded'.
    v_thin_recent = verdict(
        "phoenix olorina", ungrounded_vec,
        recent_texts=["phoenix and olorina wrote to each other today"],
        gamma=0.1, gamma_floor=0.885,
    )
    assert v_thin_recent["band"] == "thin-recent"
    assert "demoted_by" not in v_thin_recent



# --- zero resonance can never be grounded (2.2.0 pre-ship review) -----------
#
# This organ failed in the one direction it exists to fail. engine.taste_dict
# passed gamma=None when no crystal cleared the similarity cut; verdict() guards
# its composition floor with `gamma is not None`, so the floor was OFF for
# exactly those queries and a fabrication built from real vocabulary scored
# `grounded` on pair evidence alone. Measured on a 400-crystal fish:
# "marisol drowned at the piezometer", match_count 0, band grounded.
#
# Zero resonance is not the ABSENCE of evidence about composition — it is the
# strongest evidence against it. The exposure is a small or new fish, which is
# every first-time user of a released package.


def _real_vec_and_recent():
    from linafish.crystallizer_v3 import MIVectorizer
    docs = [
        "the river runs past the old mill and the water is cold in spring",
        "a piezometer measures groundwater pressure in the well field",
        "marisol keeps the ledger for the cooperative and audits the books",
        "the cooperative meets on thursday to review the water rights",
        "groundwater levels fell after the dry summer of the third year",
    ] * 6
    v = MIVectorizer()
    for d in docs:
        v.feed(d)
    if hasattr(v, "freeze"):
        v.freeze()
    return v, docs[-10:]


def test_gamma_zero_is_below_the_floor_not_unknown():
    """The mechanism: 0.0 must demote, not be read as 'gamma not supplied'."""
    v, recent = _real_vec_and_recent()
    q = "marisol audits the cooperative ledger"
    assert verdict(q, v, recent, gamma=0.0)["band"] != "grounded", \
        "gamma 0.0 means nothing resonated — that can never be grounded"


def test_taste_dict_never_grounds_a_zero_match_query(tmp_path, monkeypatch):
    """End to end, on the ARTIFACT that exhibited the defect. The dense route (switched to by hand since 2.7.0):
    on the exact-word route these queries match the crystals that hold their words, so match_count is not 0.

    The reproducing corpus (400 crystals, ~41-token vocabulary, dense
    co-occurrence) is checked in as a fixture rather than regenerated, because
    the condition is narrow: every query token must be well attested (high pair
    evidence -> `grounded` on evidence alone) while the query as a whole
    resonates with nothing (match_count 0). Synthesised corpora kept landing on
    `thin` for unrelated reasons and would have made this test pass vacuously.

    The precondition is ASSERTED. If a future change stops this fixture
    producing a zero-match query, the test fails loudly instead of proving
    nothing — a guard that never fires is not a guard.
    """
    import shutil
    from linafish.engine import FishEngine

    fixture = Path(__file__).parent / "fixtures" / "zero_resonance_fish"
    if not fixture.exists():                       # fixture ships with the repo
        import pytest
        pytest.skip("zero_resonance_fish fixture missing")
    monkeypatch.setenv("LINAFISH_TASTE_SPARSE", "off")
    work = tmp_path / "fish"
    shutil.copytree(fixture, work)
    e = FishEngine(state_dir=work, name="RM")

    zero_match_seen = False
    for q in ("marisol drowned at the piezometer",
              "the piezometer killed marisol",
              "marisol piezometer fraud"):
        r = e.taste_dict(q, top=5)
        if r.get("match_count") != 0:
            continue
        zero_match_seen = True
        assert (r.get("grounding") or {}).get("band") != "grounded", \
            f"{q!r} matched nothing and was still called grounded"
    assert zero_match_seen, (
        "precondition not met: no query produced match_count 0, so this test "
        "proved nothing — fix the fixture, do not delete the assert")


def test_omitting_gamma_still_leaves_the_verdict_unchanged():
    """Negative control: the fix must not make `grounded` unreachable, and a
    caller that supplies no gamma at all must keep the documented contract."""
    v, recent = _real_vec_and_recent()
    q = "marisol audits the cooperative ledger"
    assert verdict(q, v, recent)["band"] == verdict(q, v, recent, gamma=0.99)["band"], \
        "omitting gamma must leave the verdict unchanged; only a low/zero gamma demotes"


# ---------------------------------------------------------------------------
# Calibration 2026-11-14 — spread guard + reachable composition floor
# ---------------------------------------------------------------------------
# Measured on two served fish (120 probes): the 0.885 gamma floor was unreachable
# by construction (a crystal's own text re-tasted scores 0.34-0.43 against its
# own vector), so 0/120 were ever `grounded`; and max_evidence does not separate
# invented from true (one borrowed real pair clears 1.30) while mean_evidence
# does. See the grounding.py module docstring.

def _one_real_pair_many_unknown_vec():
    """One strongly attested pair (gizmo|captain -> max_evidence ~2.0) amid
    tokens the fish has never seen: the shape of an invented sentence that
    borrows one real pairing."""
    return StubVectorizer(
        doc_count=100,
        token_doc_counts={"gizmo": 2, "captain": 2},
        pair_counts={"gizmo|captain": 10},
    )


def test_one_borrowed_pair_among_unknowns_is_demoted_by_spread():
    vec = _one_real_pair_many_unknown_vec()
    # 5 informative tokens -> 10 pairs, 1 attested: max > 1.30, mean < 0.25
    v = verdict("gizmo captain lantern seventh meadow", vec, gamma=0.5)
    assert v["max_evidence"] > 1.30
    assert v["mean_evidence"] < 0.25
    assert v["band"] == "thin"
    assert v["demoted_by"] == "spread"
    assert "gamma" not in v, "spread demotion does not report gamma"


def test_well_spread_evidence_stays_grounded_no_demotion_key():
    vec = _one_real_pair_many_unknown_vec()
    # 2 tokens -> 1 pair, attested: mean == max > 1.30
    v = verdict("gizmo captain", vec, gamma=0.5)
    assert v["mean_evidence"] >= 0.25
    assert v["band"] == "grounded"
    assert "demoted_by" not in v


def test_default_composition_floor_is_reachable_but_zero_still_demotes():
    """The old default (0.885) demoted EVERY grounded line on the served fish.
    With the default floor, a modest positive gamma stays grounded; gamma 0.0
    (nothing resonated) still never does."""
    vec = _grounded_vec()
    v_mid = verdict("gizmo captain", vec, gamma=0.35)   # what verbatim text scores live
    assert v_mid["band"] == "grounded"
    assert "demoted_by" not in v_mid
    v_zero = verdict("gizmo captain", vec, gamma=0.0)
    assert v_zero["band"] == "thin"
    assert v_zero["demoted_by"] == "composition"
    assert v_zero["gamma"] == 0.0


def test_spread_floor_is_a_parameter_and_composition_wins_when_both_fail():
    vec = _one_real_pair_many_unknown_vec()
    q = "gizmo captain lantern seventh meadow"
    assert verdict(q, vec, gamma=0.5, spread_floor=0.0)["band"] == "grounded"
    both = verdict(q, vec, gamma=0.0)
    assert both["demoted_by"] == "composition", "zero resonance is named first"
