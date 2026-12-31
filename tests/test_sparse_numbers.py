"""exp/fish-eval-2026-12-31: the exact-word index keeps numbers.

Found by three evaluators the same day: a question whose only telling words are numbers ("412 of 412") found
nothing, because both tokenizers kept letters only. Editing sparse.py alone changed nothing: the engine handed the
index the crystallizer's letters-only tokenizer. What these tests pin: (1) the index's own tokenizer keeps digits;
(2) a run of 200+ characters without a space (a picture stored as text) still becomes no words, digits or not;
(3) the blob rule here and in the crystallizer are one pattern, so they cannot drift; (4) the ENGINE's index finds
a crystal by a number, which is the path that runs; (5) a vectorizer whose tokenizer was replaced (a non-text
fish) still has its own tokenizer used for the index.
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from linafish import crystallizer_v3, sparse  # noqa: E402
from linafish.sparse import SparseIndex, default_tokenize  # noqa: E402
from linafish.engine import FishEngine  # noqa: E402


NOTES = [
    "The inventory count came back 412 of 412 on the second shelf walk, nothing missing.",
    "The inventory count came back 398 of 412 on the first shelf walk, fourteen missing.",
    "The orchard fence was mended before the frost and the gate now swings clean.",
]


def test_index_tokenizer_keeps_digits():
    # a joined word (letters and digits together) is kept whole AND as its parts of two or more characters
    assert default_tokenize("Build 412 of v2 passed") == ["build", "412", "of", "v2", "passed"]
    assert default_tokenize("turn37 at 7pm") == ["turn37", "turn", "37", "at", "7pm", "pm"]


JOINED = [
    "The model was moved to Qwen3 last August.",
    "Dinner is at 7pm at the hall.",
    "Camera4 lost its feed after the storm.",
    "The reply at turn37 was the one he kept.",
    "A 40lb bag of feed is in the shed.",
    "The orchard fence was mended before the frost.",
]


def test_a_name_with_a_number_stuck_to_it_is_found_by_its_parts():
    """THX, T13, 2026-12-31: keeping digits made 'Qwen3' one word, so 'qwen' found nothing.
    All five came first on 2.6.0 (letters only). The whole word and its parts are both indexed."""
    idx = SparseIndex().build(JOINED)
    for question, doc in [("qwen", 0), ("7 pm", 1), ("camera", 2), ("turn 37", 3), ("40 lb", 4)]:
        ranked = idx.score(question, top=3)
        assert ranked and ranked[0][0] == doc, question
    for question, doc in [("qwen3", 0), ("7pm", 1), ("camera4", 2), ("turn37", 3), ("40lb", 4)]:
        ranked = idx.score(question, top=3)       # the whole name still finds it, and first
        assert ranked and ranked[0][0] == doc, question
    assert idx.score("zebra9", top=3) == []                                          # still a loud nothing
    assert default_tokenize("plain words 412") == ["plain", "words", "412"]          # nothing added to plain words


def test_number_only_phrase_finds_its_note():
    idx = SparseIndex().build(NOTES)
    ranked = idx.score("398", top=3)
    assert ranked and ranked[0][0] == 1
    assert idx.candidates("398") == 1
    assert idx.score("777", top=3) == []          # a number nobody wrote is still a loud nothing


def test_long_run_with_digits_is_not_words():
    blob = "iVBORw0KGgo4AAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk" * 5
    assert len(blob) >= 200
    assert default_tokenize(blob) == []
    assert default_tokenize("picture " + blob + " end 42") == ["picture", "end", "42"]


def test_blob_rule_matches_the_crystallizer():
    assert sparse._BLOB_RUN.pattern == crystallizer_v3._BLOB_RUN.pattern


def _engine(tmp):
    eng = FishEngine(state_dir=Path(tmp), name="numbers")
    for n in NOTES:
        eng.eat(n, source="test")
    return eng


def test_engine_index_finds_a_crystal_by_its_number():
    with tempfile.TemporaryDirectory() as tmp:
        eng = _engine(tmp)
        out = eng.taste_sparse("398", top=3)
        assert out["match_count"] == 1
        assert "398 of 412" in out["matches"][0]["text"]


def test_replaced_tokenizer_is_still_used_for_the_index():
    with tempfile.TemporaryDirectory() as tmp:
        eng = _engine(tmp)
        eng.fish.vectorizer.tokenize = lambda text: ["only"]      # a non-text fish brings its own
        eng._sparse = None
        idx = eng._sparse_index()
        assert idx.tokenize("412 anything") == ["only"]


def test_a_one_character_part_is_not_indexed():
    """Olorina, 2026-12-31: parts brought single letters and digits in ("s465" gave "s"; "zzq9" gave "9").
    A made-up joined name then matched every note holding that one character, where 2.6.0 and 7e66ddc
    both said nothing. A part must be two characters or more; the whole word is always kept."""
    assert default_tokenize("s465 T-39 v2.6.0") == ["s465", "465", "t", "39", "v2", "6", "0"]
    idx = SparseIndex().build(JOINED + ["Section 9 of the plan.", "The cat's bowl is empty."])
    assert idx.score("zzq9", top=3) == []
    assert idx.score("s465", top=3) == []
    assert idx.score("7 pm", top=3)[0][0] == 1
