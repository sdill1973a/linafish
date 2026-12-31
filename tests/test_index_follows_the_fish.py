"""The word index must describe the crystals the fish holds now, not the ones it held when the index was built."""
import threading

from linafish.engine import FishEngine

OLD = ["The garden needs water and the tomato plants need string before the weekend storm.",
       "Her sister baked rye bread on Sunday and left two loaves by the kitchen window.",
       "The engine coughed twice on the hill and the mechanic blamed the old fuel pump."]
NEW = ["The quillwort sample stayed in the fridge while we argued about the queue.",
       "A zeppelin crossed the harbour at midnight and nobody on the pier looked up.",
       "The teacher marked forty essays and fell asleep with the red pen in her hand.",
       "We walked to the market and bought onions, rope and a blue enamel kettle."]


def _texts(e, q):
    return [m["text"] for m in e.taste_dict(q, top=3, no_heat=True)["matches"]]


def test_a_fish_emptied_and_refilled_is_not_answered_from_the_old_index(tmp_path, monkeypatch):
    """Emptied then fed back past its old size (the fusion epochs do this): the index was level by count and
    wrong by content, so a question got the text at an old position, or nothing."""
    monkeypatch.delenv("LINAFISH_TASTE_SPARSE", raising=False)
    e = FishEngine(state_dir=tmp_path, name="t")
    for t in OLD:
        e.eat(t, source="old")
    assert any("rye bread" in t for t in _texts(e, "rye bread"))       # the index is built
    e.fish.crystals = []
    for t in NEW:
        e.eat(t, source="new")
    got = _texts(e, "zeppelin harbour")
    assert got and "zeppelin" in got[0]
    assert _texts(e, "rye bread") == []
    assert all("mechanic" not in t for t in _texts(e, "fuel pump mechanic"))


def test_a_crystal_swapped_in_place_is_seen(tmp_path, monkeypatch):
    monkeypatch.delenv("LINAFISH_TASTE_SPARSE", raising=False)
    e = FishEngine(state_dir=tmp_path, name="t")
    for t in OLD:
        e.eat(t, source="old")
    _texts(e, "rye bread")
    kept = list(e.fish.crystals)
    e.fish.crystals[:] = [kept[2], kept[0], kept[1]]                   # same count, other order
    got = _texts(e, "rye bread")
    assert got and "rye bread" in got[0]


def test_questions_and_eats_together_raise_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv("LINAFISH_TASTE_SPARSE", raising=False)
    e = FishEngine(state_dir=tmp_path, name="t")
    for i in range(40):
        e.eat(f"{OLD[i % 3]} Entry {i} of the log.", source="log")
    errors = []

    def ask():
        try:
            for _ in range(30):
                r = e.taste_dict("rye bread on the hill", top=3, no_heat=True)
                assert r["ok"] and all(m["text"] for m in r["matches"])
        except Exception as ex:                                         # noqa: BLE001
            errors.append(repr(ex))

    def feed():
        try:
            for i in range(30):
                e.eat(f"{NEW[i % 4]} Late entry {i}.", source="late")
        except Exception as ex:                                         # noqa: BLE001
            errors.append(repr(ex))

    threads = [threading.Thread(target=ask) for _ in range(4)] + [threading.Thread(target=feed)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert e._sparse_index().n_docs == len(e.fish.crystals)
