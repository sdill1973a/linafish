"""2.7.0: taste takes the exact-word route unless LINAFISH_TASTE_SPARSE says off."""
import pytest

from linafish.engine import FishEngine


@pytest.fixture
def fish(tmp_path):
    e = FishEngine(state_dir=tmp_path, name="t")
    e.eat("The garden needs water and the tomato plants need string before the weekend storm.", source="a")
    e.eat("Her sister baked rye bread on Sunday and left two loaves by the kitchen window.", source="b")
    e.eat("The quillwort sample stayed in the fridge while we argued about the queue.", source="c")
    return e


def _route(e):
    return e.taste_dict("quillwort", top=3, no_heat=True).get("grounding", {}).get("route")


def test_unset_is_the_exact_word_route_and_finds_a_word_held_once(fish, monkeypatch):
    monkeypatch.delenv("LINAFISH_TASTE_SPARSE", raising=False)
    r = fish.taste_dict("quillwort", top=3, no_heat=True)
    assert r["grounding"]["route"] == "sparse" and "quillwort" in r["matches"][0]["text"]


@pytest.mark.parametrize("value", ["off", "OFF", "0", "false", "no", "off ", " off", '"off"', "'off'"])
def test_every_way_of_writing_off_is_off(fish, monkeypatch, value):
    monkeypatch.setenv("LINAFISH_TASTE_SPARSE", value)
    assert _route(fish) != "sparse"


@pytest.mark.parametrize("value", ["on", "1", "true", "", "anything"])
def test_anything_else_is_the_exact_word_route(fish, monkeypatch, value):
    monkeypatch.setenv("LINAFISH_TASTE_SPARSE", value)
    assert _route(fish) == "sparse"


def test_a_question_with_no_held_word_is_no_signal_and_carries_no_band(fish, monkeypatch):
    monkeypatch.delenv("LINAFISH_TASTE_SPARSE", raising=False)
    r = fish.taste_dict("zzqx vorbleck", top=3, no_heat=True)
    assert r["ok"] is False and r["reason"] == "no_signal" and r["matches"] == [] and "grounding" not in r


@pytest.mark.parametrize("top", [0, None, -1])
def test_no_count_is_no_matches_and_no_crash(fish, monkeypatch, top):
    monkeypatch.delenv("LINAFISH_TASTE_SPARSE", raising=False)
    assert fish.taste_dict("quillwort", top=top, no_heat=True)["matches"] == []
