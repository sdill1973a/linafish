"""taste must not bury a crystal the query quotes (#87)."""
import pytest

from linafish.engine import FishEngine

LONG = ("The lighthouse keeper wrote that the harbour was quiet and the boats came home early. "
        "He counted seven lanterns on the north pier before the fog rolled over the breakwater. " )
OTHER = ["The garden needs water and the tomato plants need string before the weekend storm.",
         "Her sister baked rye bread on Sunday and left two loaves by the kitchen window.",
         "The engine coughed twice on the hill and the mechanic blamed the old fuel pump.",
         "We walked to the market and bought onions, rope and a blue enamel kettle.",
         "The teacher marked forty essays and fell asleep with the red pen in her hand."]


@pytest.fixture
def fish(tmp_path):
    e = FishEngine(state_dir=tmp_path, name="t")
    for i in range(4):
        for t in OTHER:
            e.eat(f"{t} Entry {i} of the log, with the weather and the hour noted.", source="log")
    e.eat(LONG + " ".join(OTHER), source="keeper")
    return e


def _texts(e, q, top=3):
    return [m["text"] for m in e.taste_dict(q, top=top, no_heat=True)["matches"]]


def _plain(e, q, top=3):
    """The answer without the rule."""
    real = FishEngine._keep_quoted
    FishEngine._keep_quoted = lambda self, text, scores, top, **_: scores[:top]
    try:
        return _texts(e, q, top)
    finally:
        FishEngine._keep_quoted = real


@pytest.mark.parametrize("q", ["seven lanterns on the north pier before the fog",
                               "Seven lanterns, on the north pier; before the FOG!",
                               "seven lanterns on the north pier before the rain"])
def test_a_quoted_crystal_is_in_the_answer(fish, q):
    for top in (1, 3, 8):
        got = _texts(fish, q, top)
        assert any("seven lanterns" in t for t in got) and len(got) <= top


def test_the_rule_is_what_does_it(fish, monkeypatch):
    """At least one of these is missed without it, or the test above proves nothing. The dense route:
    it is the one that ranks by the vector this test blanks."""
    monkeypatch.setenv("LINAFISH_TASTE_SPARSE", "off")
    q = "the north pier before the fog rolled over the breakwater"
    fish.fish.crystals[-1].mi_vector = [0.0] * len(fish.fish.crystals[-1].mi_vector)
    assert not any("seven lanterns" in t for t in _plain(fish, q))
    assert any("seven lanterns" in t for t in _texts(fish, q))


@pytest.mark.parametrize("q", ["the pier", "lanterns fog", "north pier fog lanterns",          # too short to quote
                               "fog the before pier north the on lanterns seven",              # same words, no order
                               "what do we know about the boats and the fog in the garden"])   # a plain question
def test_nothing_else_moves(fish, q):
    assert _texts(fish, q, 8) == _plain(fish, q, 8)


def test_quotes_take_at_most_half(fish):
    q = "Her sister baked rye bread on Sunday and left two loaves"       # held by five crystals
    plain, got = _plain(fish, q, 4), _texts(fish, q, 4)
    assert got[:2] == plain[:2] and len(got) == 4


def test_making_room_does_not_drop_a_quote_already_in(fish):
    """Three crystals hold the quote: one is last by gamma, two missed the cut. All three stay."""
    q = "seven lanterns on the north pier before the fog"
    fish.eat("He swore there were seven lanterns on the north pier before the fog came.", source="a")
    fish.eat("They lit seven lanterns on the north pier before the fog that night in March.", source="b")
    held = [c for c in fish.fish.crystals if "seven lanterns on the north pier" in c.text]
    rest = [c for c in fish.fish.crystals if c not in held]
    assert len(held) == 3
    scores = [(0.9 - i / 100, c) for i, c in enumerate(rest[:7] + held[:1] + rest[7:12] + held[1:])]
    got = fish._keep_quoted(q, scores, 8)
    assert len(got) == 8 and all(any(c is h for _, c in got) for h in held)
    assert [c for _, c in got[:5]] == rest[:5]          # the weakest unquoted ones made the room


@pytest.mark.parametrize("form", [str.upper, str.title, str.lower])
def test_case_does_not_hide_a_quote(fish, form):
    fish.fish.crystals[-1].text = form(fish.fish.crystals[-1].text)
    assert any(c is fish.fish.crystals[-1] for c in fish._quoted("seven lanterns on the north pier before the fog", 3))


def test_off_above_the_size_limit_and_on_below_it(fish):
    q = "seven lanterns on the north pier before the fog"
    size = sum(len(c.text) for c in fish.fish.crystals) / 1e6
    fish.quote_max_mb = size
    assert fish._quoted(q, 3)
    fish.quote_max_mb = size * 0.99
    assert fish._quoted(q, 3) == []
    fish.quote_max_mb = 0
    assert fish._quoted(q, 3) == []


def test_the_limit_can_be_set(tmp_path, monkeypatch):
    assert FishEngine(state_dir=tmp_path / "a", name="t").quote_max_mb == 40
    monkeypatch.setenv("LINAFISH_QUOTE_MAX_MB", "1000")
    assert FishEngine(state_dir=tmp_path / "b", name="t").quote_max_mb == 1000


def test_a_number_is_not_taken_for_a_rare_word(fish):
    """The basis never counts numbers. Picked first, they let nearly every text through."""
    seen = []

    class Text(str):
        def __contains__(self, w):
            seen.append(w)
            return str.__contains__(self, w)

    for c in fish.fish.crystals:
        c.text = Text(c.text)
    fish._quoted("15 20 lanterns on the north pier before 15 20 fog", 3)
    assert "Lanterns" in seen and "15" not in seen[:3]


def test_a_whole_page_is_left_to_gamma(fish):
    page = " ".join([LONG] * 3)
    assert fish._quoted(page, 3) == [] and _texts(fish, page, 8) == _plain(fish, page, 8)


def test_top_zero_and_empty_query(fish):
    assert _texts(fish, "seven lanterns on the north pier before the fog", 0) == []
    assert fish._quoted("", 3) == []


def test_the_sparse_route_keeps_it_too(tmp_path, monkeypatch):
    """LINAFISH_TASTE_SPARSE=on returned before the rule, so a long crystal lost to short ones with the same words."""
    monkeypatch.setenv("LINAFISH_TASTE_SPARSE", "on")
    e = FishEngine(state_dir=tmp_path, name="t")
    for i in range(12):
        e.eat(f"Lanterns, north, pier, fog, seven: before the word list {i}. Lanterns on the pier, fog, seven north.", source="list")
    e.eat(LONG + " ".join(OTHER * 40), source="keeper")
    q = "seven lanterns on the north pier before the fog"
    assert not any("rolled over" in x for x in _plain(e, q))
    got = e.taste_dict(q, top=3, no_heat=True)
    assert got["grounding"]["route"] == "sparse" and len(got["matches"]) == 3
    kept = [m for m in got["matches"] if "rolled over" in m["text"]]
    assert kept and 0 < kept[0]["relevance"] <= 1
    for q in ("the pier", "fog the before pier north the on lanterns seven", "which word list has the fog",
              "seven lanterns on the north pier before the rain"):     # near, not whole: BM25 ranks those itself
        assert _texts(e, q, 8) == _plain(e, q, 8)
