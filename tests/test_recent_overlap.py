"""recent_support is the same number the full token sets gave, without building them."""
import random

from linafish import grounding


class V:
    doc_count = 50
    pair_counts = {}
    token_doc_counts = {"q": 3, "tea": 2, "the": 9}


def by_sets(tokens, texts):
    """The rule as it was written before: the whole informative token set of every recent text."""
    best = 0.0
    for t in texts:
        best = max(best, len(set(tokens) & set(grounding.informative_tokens(t, V))) / len(set(tokens)))
    return best


def test_same_number_as_the_full_sets():
    r = random.Random(453)
    words = ["q", "tea", "team", "steam", "lantern", "lanterns", "ferry", "Ferry", "caf\u00e9", "\u0130stanbul", "ox", "a1b2",
             "creek-side", "don't", "the", "harbor", "tea2", "\u212aelvin"]
    for _ in range(400):
        texts = [r.choice([" ", "", "\n"]).join(r.choice(words) for _ in range(r.randint(0, 9))) for _ in range(r.randint(0, 6))]
        tokens = grounding.informative_tokens(" ".join(r.choice(words) for _ in range(r.randint(1, 6))), V)
        if tokens:
            assert grounding.recent_overlap(tokens, texts) == by_sets(tokens, texts), (tokens, texts)


def test_a_word_inside_another_word_is_not_held():
    assert grounding.recent_overlap(["tea"], ["steam and teams"]) == 0.0
    assert grounding.recent_overlap(["tea", "lantern"], ["steam", "tea, lantern-light"]) == 1.0


def test_does_not_tokenize_the_recent_texts(monkeypatch):
    seen, real = [], grounding.informative_tokens
    monkeypatch.setattr(grounding, "informative_tokens", lambda t, v: (seen.append(t), real(t, v))[1])
    out = grounding.verdict("lantern ferry", V, ["a lantern by the ferry"] * 50)
    assert out["band"] == "thin-recent" and out["recent_support"] == 1.0 and seen == ["lantern ferry"]


def test_long_questions_give_the_same_number_too():
    r = random.Random(454)
    many = ["".join(r.choice("abcdefgh") for _ in range(r.randint(4, 6))) for _ in range(80)] + ["q", "tea", "steam"]
    glue = [" ", "\n", "-", "\u00e9", "\u0130", "\u212a", "'", "7", "", "_", "\ud800"]
    for _ in range(200):
        texts = ["".join(r.choice(many) + r.choice(glue) for _ in range(r.randint(0, 60))) for _ in range(r.randint(0, 5))]
        tokens = grounding.informative_tokens(" ".join(r.sample(many, 40)), V)
        assert len(tokens) > 16
        assert grounding.recent_overlap(tokens, texts) == by_sets(tokens, texts)


def test_a_long_question_reads_each_text_once():
    """The work must not grow with the question: s453, 136 words took twice as long as the rule it replaced."""
    class Text(str):
        looks = 0

        def lower(self):
            return Text(str.lower(self))

        def __contains__(self, w):
            Text.looks += 1
            return str.__contains__(self, w)
    words = ["".join(p) for p in zip("abcdefghijklmnopqrstuvwxyz" * 4, "bcdfghjklm" * 11, "aeiou" * 21, "npqrst" * 18)]
    grounding.recent_overlap(words, [Text("a lantern by the ferry")] * 10)
    assert len(set(words)) > 60 and Text.looks <= 10
