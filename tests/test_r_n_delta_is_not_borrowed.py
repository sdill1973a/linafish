"""The formative log put ``r_n_delta`` beside ``r_n``, but it was the change in crystals per formation (#41)."""
from linafish.engine import FishEngine

FIRST = ["The harbour crew logged the engine trouble before dawn and told nobody about it.",
         "My sister painted the kitchen yellow because our mother always loved lemons."]
LATER = ["The harbour crew checked the engine again and the trouble was worse than before.",
         "We argued about the budget until the rain stopped and then we laughed about it.",
         "The old dog waits at the gate every evening for the school bus to come home."]


def test_every_logged_delta_is_the_change_in_what_it_names(tmp_path):
    engine = FishEngine(state_dir=tmp_path, name="t")
    for text in FIRST + LATER:
        engine.eat(text * 3, source="s")
        engine._formative_assess()
    log = [e for e in engine.assessment_log if e.get("type") == "formative"]
    assert len(log) >= 2, "no formative entries, so nothing was tested"
    for before, now in zip(log, log[1:]):
        if "r_n_delta" in now:
            assert abs(now["r_n_delta"] - (now["r_n"] - before["r_n"])) < 1e-3
        ratio = [e["crystal_count"] / e["formation_count"] if e["formation_count"] else 0.0 for e in (before, now)]
        if "crystals_per_formation_delta" in now:
            assert abs(now["crystals_per_formation_delta"] - (ratio[1] - ratio[0])) < 2e-3
    assert any("crystals_per_formation_delta" in e for e in log)
