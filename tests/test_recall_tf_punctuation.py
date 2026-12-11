"""recall() must count a query term that sits next to punctuation in the stored text.

Found 2026-12-11 (voltron key-into-fish count): recall located a term by substring, then took its
term frequency from `text.split()`, whose tokens still carry their punctuation. "garfunkel" was found
in "...Garfunkel, once..." and then counted against the token "garfunkel," -> tf = 0, so the rarest
word in the query scored nothing for the one document that held it. On 273 real messages a two-rare-word
key found its message 83.9% of the time with the bug and 97.8% without.
"""
from pathlib import Path

from linafish.engine import FishEngine

TARGET = "We heard Garfunkel, once, down by the water."
DOCS = [
    TARGET,
    "The harbor lights held steady through the fog.",
    "Boats left the harbor before the tide turned.",
    "Nobody at the harbor office answered the phone.",
]


def _engine(tmp_path: Path) -> FishEngine:
    e = FishEngine(name="probe", state_dir=tmp_path, no_heat=True)
    for line in DOCS:
        e.eat(line, source="seed")
    return e


def test_term_next_to_punctuation_scores_for_its_document(tmp_path):
    out = _engine(tmp_path).recall("garfunkel harbor", top=4, no_heat=True)
    assert "Garfunkel" in out, "the document holding the rare term must be returned"
    assert out.index("Garfunkel") < out.index("harbor lights"), (
        "the rare term next to a comma must outrank a common term: " + out[:300])


def test_clean_token_still_counts(tmp_path):
    """The other direction: a term with no punctuation beside it keeps scoring as before."""
    out = _engine(tmp_path).recall("fog", top=4, no_heat=True)
    assert "harbor lights" in out.split("\n\n")[1], "the one document holding the word comes first: " + out[:300]
