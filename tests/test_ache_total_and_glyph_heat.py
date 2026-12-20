"""Ache totals K for every text, and the glyph gate reads something that varies (#65)."""
import pytest

from linafish.crystallizer_v3 import UniversalFish
from linafish.glyph_evolution import GlyphEvolutionEngine
from linafish.metabolism import ACHE_K, MetabolicEngine
from linafish.moment import Moment


@pytest.mark.parametrize("text", [
    "banana",
    "purple",
    "I want to build this because the grief needs structure and a plan",
    "We decided to test the engine, and then I knew it was wrong.",
])
def test_ache_totals_k_whether_or_not_anything_fires(text):
    mc = MetabolicEngine().digest(Moment(text=text, source="t"))
    assert mc.ache == pytest.approx(ACHE_K)
    assert sum(r.ache for r in mc.residues.values()) == pytest.approx(ACHE_K)
    assert all(r.ache >= 0 for r in mc.residues.values())


def test_the_fish_hands_the_gate_each_crystals_own_ache(tmp_path):
    texts = [
        "I want to build the engine because I know the plan and we decided to test it.",
        "I want to mend the old boat because she knows the river and we decided to go there at dawn with rope.",
        "They want to learn the song since he knew the tune and decided to sing it twice before supper.",
    ]
    fish = UniversalFish(state_dir=str(tmp_path))
    for t in texts:
        fish.learn([t])
    fish.freeze()
    seen = []
    fish.glyph_evolution.observe = lambda crystals: seen.extend(crystals)
    made = fish.crystallize_batch(texts, source="t")
    assert made and [m.ache for m in seen] == [c.ache for c in made]
    assert len({round(m.ache, 6) for m in seen}) > 1      # it varies, so a gate can judge by it
    for c in made:                                       # and the conserved total is untouched
        assert c._metabolic.ache == pytest.approx(ACHE_K)


class _C:
    def __init__(self, chain, ache):
        self.chain, self.ache, self.dominant, self.top_operations = list(chain), ache, chain[0], []


def _old_state():
    """What a fish saved while the gate was fed the constant."""
    return {
        "cycle_count": 4,
        "evolved": [{"id": "KO>EW", "category": "KO", "source_chain": ["KO", "EW"], "usage_count": 9,
                     "born_at_cycle": 1, "ache_at_birth": 7.0}],
        "chain_frequency": {"KO>EW": 9, "IC>CR": 8},
        "chain_ache_sum": {"KO>EW": 63.0, "IC>CR": 56.0},
        "refused": {"IC>CR": 7.000000000000001},
        "repleaded": ["IC>CR"],
    }


def test_an_old_fish_keeps_its_words_and_drops_the_constant():
    eng = GlyphEvolutionEngine()
    assert eng.load_state(_old_state()) == 1
    assert "KO>EW" in eng.get_private_language()
    assert eng.chain_frequency[("IC", "CR")] == 8
    assert not eng.chain_ache_sum and not eng.refused and not eng.repleaded
    eng.observe([_C(("IC", "CR"), 5.0)])                  # heat read once: not enough to judge
    assert "IC>CR" not in eng.get_private_language() and not eng.refused
    eng.observe([_C(("IC", "CR"), 5.0)] * 2)
    assert "IC>CR" in eng.get_private_language()
    assert eng._cumulative_avg(("IC", "CR")) == 5.0


def test_the_gate_refuses_a_cool_chain_and_remembers_after_a_restart():
    eng = GlyphEvolutionEngine()
    eng.observe([_C(("KO", "EW"), 6.0)] * 3 + [_C(("TE", "SF"), 5.0)] * 3 + [_C(("IC", "CR"), 2.0)] * 3)
    assert "IC>CR" in eng.refused and "KO>EW" in eng.evolved
    again = GlyphEvolutionEngine()
    again.load_state(eng.to_state())
    assert again.refused == eng.refused
    assert again._cumulative_avg(("IC", "CR")) == 2.0
