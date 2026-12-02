"""Chartered fish: a member with <member>/charter.json eats only text that touches its charter.
Both directions, on purpose (a guard proven on the happy path only is an organ that cannot fail):
on-charter text IS eaten, off-charter text is NOT, a member with no charter eats everything (old
behaviour), text touching most charters is skipped by every chartered member, an edited charter takes
effect on the next eat, and refeed honours the charter.
"""
import json
from linafish.school import School, touches, load_charter

MONEY = "We paid the property tax bill and moved the loan payment to the first of the month. " * 2
MUSIC = "The new album has a great track and the playlist on Spotify keeps it on repeat all week. " * 2
BOTH = "money music budget song loan album tax track bill playlist garden weather recipe " * 2


def _school(tmp_path, charters, extra=("plain",)):
    root = tmp_path / "school"
    root.mkdir()
    members = {n: {"d": 4.0} for n in list(charters) + list(extra)}
    (root / "school.json").write_text(json.dumps({"central": "central", "members": members}))
    for n, terms in charters.items():
        (root / n).mkdir(parents=True, exist_ok=True)
        (root / n / "charter.json").write_text(json.dumps({"about": n, "terms": terms}))
    return School(state_dir=root, central_state_dir=tmp_path / "central", git_autocommit=False)


def test_touches_words_and_phrases():
    assert touches(["loan"], "the LOAN is due")
    assert not touches(["loan"], "the loaner car")          # whole word for plain words
    assert touches(["property tax"], "a property tax bill")  # substring for phrases
    assert touches(["$"], "it cost $40")


def test_on_charter_eaten_off_charter_skipped(tmp_path):
    s = _school(tmp_path, {"money": ["tax", "loan", "bill"], "music": ["album", "track", "playlist"]})
    r = s.eat(MONEY, source="t")
    assert r["members"]["money"].get("skipped") is None and len(s.members["money"].crystals) > 0
    assert r["members"]["music"]["skipped"] == "off-charter" and len(s.members["music"].crystals) == 0


def test_no_charter_eats_everything(tmp_path):
    s = _school(tmp_path, {"money": ["tax", "loan", "bill"]})
    s.eat(MONEY, source="t"); s.eat(MUSIC, source="t")
    assert len(s.members["plain"].crystals) >= 2, "a member with no charter keeps the old behaviour"


def test_broad_text_skipped_by_every_chartered_member(tmp_path):
    s = _school(tmp_path, {"money": ["budget", "loan"], "music": ["song", "album"], "weather": ["weather"]})
    r = s.eat(BOTH, source="t")
    for n in ("money", "music", "weather"):
        assert r["members"][n]["skipped"] == "broad"
    assert r["members"]["plain"].get("skipped") is None


def test_broad_rule_needs_three_charters(tmp_path):
    s = _school(tmp_path, {"money": ["budget", "loan"], "music": ["song", "album"]})
    r = s.eat(BOTH, source="t")
    assert r["members"]["money"].get("skipped") is None, "with < 3 charters the broad rule does not apply"


def test_edited_charter_takes_effect_next_eat(tmp_path):
    s = _school(tmp_path, {"money": ["tax"], "music": ["album"]})
    assert s.eat(MUSIC, source="t")["members"]["money"]["skipped"] == "off-charter"
    (tmp_path / "school" / "money" / "charter.json").write_text(json.dumps({"terms": ["tax", "spotify"]}))
    assert s.eat(MUSIC + " again", source="t")["members"]["money"].get("skipped") is None


def test_refeed_honours_charter(tmp_path):
    s = _school(tmp_path, {"money": ["tax", "loan", "bill"], "music": ["album", "track"]})
    s.eat(MONEY, source="t"); s.eat(MUSIC, source="t")
    out = s.refeed("music")
    assert out["fed"] >= 1 and all("album" in c.text.lower() or "track" in c.text.lower() or "playlist" in c.text.lower()
                                   for c in s.members["music"].crystals)


def test_missing_or_empty_charter_is_none(tmp_path):
    assert load_charter(tmp_path) is None
    (tmp_path / "charter.json").write_text(json.dumps({"terms": []}))
    assert load_charter(tmp_path) is None
