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
