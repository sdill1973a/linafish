"""recall() must weigh a query term by how many documents hold it as a WORD, not as a substring.

Found 2026-12-11 (voltron `key` rule, K2): document frequency was counted with `term in text`, so the
word "byte" was treated as common because "bytes" sat in many other documents (1 real, 16 by substring,
in 291 messages). Its weight collapsed, and a two-word key ("byte reseating") opened the wrong message:
the other word alone decided, and the shorter document won. Term frequency already counts whole words
(test_recall_tf_punctuation.py); document frequency has to count the same way or the two disagree.
"""
from pathlib import Path

from linafish.engine import FishEngine

TARGET = "The night clerk found one byte wrong in the ledger and wrote it on the wall by the door."
SHORT = "Ledger closed early."
DOCS = [
    TARGET,
    SHORT,
    "Many bytes moved over the wire that night.",
    "The bytes were counted twice by hand.",
    "Nobody trusted the bytes from the old machine.",
    "She kept the bytes and threw away the tape.",
    "All bytes arrived, none in order.",
    "Fresh bytes came in before the morning shift.",
]


def _engine(tmp_path: Path) -> FishEngine:
    e = FishEngine(name="probe", state_dir=tmp_path, no_heat=True)
    for line in DOCS:
        e.eat(line, source="seed")
    return e


def test_rare_word_is_not_made_common_by_longer_words(tmp_path):
    out = _engine(tmp_path).recall("byte ledger", top=8, no_heat=True)
    assert "night clerk" in out and "closed early" in out, out[:300]
    assert out.index("night clerk") < out.index("closed early"), (
        "the document holding BOTH words, one of them rare, must outrank the short one holding only "
        "the other: " + out[:400])


def test_longer_word_documents_are_still_returned(tmp_path):
    """The other direction: this fix changes weights, not reach. A document that holds the term only
    inside a longer word ("bytes" for "byte") is still returned, below the whole-word match."""
    out = _engine(tmp_path).recall("byte", top=8, no_heat=True)
    assert "night clerk" in out and "bytes" in out, out[:400]
    assert out.index("night clerk") < out.index("bytes")


def test_query_term_ending_in_punctuation_matches_its_raw_token(tmp_path):
    """A term like "c++" keeps its symbols; it is matched as typed."""
    e = FishEngine(name="probe", state_dir=tmp_path, no_heat=True)
    for line in ["He wrote the parser in c++ over one winter.", "The harbor lights held steady through the fog.",
                 "Boats left the harbor before the tide turned."]:
        e.eat(line, source="seed")
    out = e.recall("c++ harbor", top=3, no_heat=True)
    assert out.index("parser") < out.index("harbor lights"), out[:300]


def _eng(tmp_path, docs):
    e = FishEngine(name="probe", state_dir=tmp_path, no_heat=True)
    for line in docs:
        e.eat(line, source="seed")
    return e


def test_symbol_bearing_words_are_not_stripped_into_other_words(tmp_path):
    """"c++" and "c#" are not the word "c"; ".net" is not "net". Only sentence punctuation, quotes,
    brackets and markdown marks come off a token's edges (outside review, 2026-12-11)."""
    docs = ["Ported the old parser to c++ last year.", "The c# rewrite stalled in the spring.",
            "Plain c is still faster on this box."]
    out = _eng(tmp_path, docs).recall("c", top=3, no_heat=True)
    first = out.split("\n\n")[1]
    assert "Plain c" in first, "the document holding the word itself must come first: " + out[:300]


def test_symbol_bearing_term_next_to_sentence_punctuation(tmp_path):
    """The punctuation fix must reach these terms too: "c++." at the end of a sentence is "c++"."""
    docs = ["He wrote the whole parser in c++.", "The harbor lights held steady through the fog.",
            "Boats left the harbor before the tide turned.", "Harbor."]
    out = _eng(tmp_path, docs).recall("c++ harbor", top=4, no_heat=True)
    assert "parser" in out.split("\n\n")[1], out[:300]


def test_markdown_marks_come_off(tmp_path):
    docs = ["We heard **Garfunkel** once, down by the water.", "The harbor lights held steady through the fog.",
            "Boats left the harbor before the tide turned.", "Harbor."]
    out = _eng(tmp_path, docs).recall("garfunkel harbor", top=4, no_heat=True)
    assert "Garfunkel" in out.split("\n\n")[1], out[:300]
