"""linafish#125: a crystal records who said it. Given or unknown, never inferred, never filled in by a server."""
import inspect
import json

import pytest

from linafish.crystallizer_v3 import Crystal, _content_hash
from linafish.engine import FishEngine

SEED = ["The kitchen lamp was left burning through the whole cold night again.",
        "We walked the river path and counted herons before the rain arrived.",
        "She mended the garden gate with wire and a borrowed pair of pliers.",
        "The morning train was late and nobody on the platform seemed to mind."]
LINE = "Keep both sides of the conversation, each one marked with its speaker."


def fish(path, **kw):
    e = FishEngine(state_dir=path, name="t", git_autocommit=False, **kw)
    if not e.fish.crystals:
        for s in SEED:
            e.eat(s, source="seed", admit=False)
    return e


def held(e, text=LINE):
    return [c.speaker for c in e.fish.crystals if c.text == text]


def test_given_is_kept_and_absent_is_unknown(tmp_path):
    e = fish(tmp_path)
    e.eat(LINE, speaker="captain", admit=False)
    assert held(e) == ["captain"]
    by = {m["text"]: m["speaker"] for m in e.taste_dict(LINE, top=10, no_heat=True)["matches"]}
    assert by[LINE] == "captain"
    assert all(v == "unknown" for t, v in by.items() if t != LINE)


@pytest.mark.parametrize("blank", [None, "", "   ", "unknown", "Unknown"])
def test_blank_or_unknown_is_absent(tmp_path, blank):
    e = fish(tmp_path)
    e.eat(LINE, speaker=blank, admit=False)
    assert held(e) == [None]


def test_taste_says_it_in_text_and_on_the_sparse_route(tmp_path, monkeypatch):
    e = fish(tmp_path)
    e.eat(LINE, speaker="captain", admit=False)
    assert "speaker=captain" in e.taste(LINE, no_heat=True)
    m = e.taste_sparse(LINE, no_heat=True)["matches"]
    assert m[0]["text"] == LINE and m[0]["speaker"] == "captain"


def test_survives_save_load_rewrite_load(tmp_path):
    e = fish(tmp_path)
    e.eat(LINE, speaker="captain", admit=False)
    e._save_state()
    e = fish(tmp_path)
    assert held(e) == ["captain"]
    e.fish._rewrite_crystal_log()
    assert held(fish(tmp_path)) == ["captain"]


def test_old_record_loads_unknown_and_keeps_its_shape(tmp_path):
    e = fish(tmp_path)
    e._save_state()
    log = e.fish.crystal_log_path
    before = [set(json.loads(l)) for l in open(log, encoding="utf-8") if l.strip()]
    assert all("speaker" not in r for r in before)
    e = fish(tmp_path)
    assert all(c.speaker is None for c in e.fish.crystals)
    e.fish._rewrite_crystal_log()
    assert [set(json.loads(l)) for l in open(log, encoding="utf-8") if l.strip()] == before


def test_same_words_two_speakers_with_dedupe(tmp_path):
    e = fish(tmp_path, dedupe=True)
    assert e.eat(LINE, speaker="captain", admit=False)["crystals_added"] == 1
    assert e.eat(LINE, speaker="olorina", admit=False)["crystals_added"] == 1
    again = e.eat(LINE, speaker="captain", admit=False)
    assert again["crystals_added"] == 0 and again["reason"] == "duplicate"
    e._save_state()
    e = fish(tmp_path, dedupe=True)                      # the set is rebuilt from disk
    assert e.eat(LINE, speaker="olorina", admit=False)["reason"] == "duplicate"
    assert sorted(held(e)) == ["captain", "olorina"]


def test_hash_without_a_speaker_is_the_hash_it_always_was():
    import hashlib
    assert _content_hash(LINE) == hashlib.md5(LINE.encode()).hexdigest() == _content_hash(LINE, None)
    assert _content_hash(LINE, "captain") != _content_hash(LINE)


def test_a_repeat_by_a_second_speaker_still_teaches_the_learner(tmp_path):
    e = fish(tmp_path, dedupe=True)
    e.eat_many([LINE], speaker="captain")
    n = e.fish.live_vectorizer.doc_count
    assert e.eat_many([LINE], speaker="captain")["skipped_duplicates"] == 1
    assert e.fish.live_vectorizer.doc_count == n
    assert e.eat_many([LINE], speaker="olorina")["crystals_added"] == 1
    assert e.fish.live_vectorizer.doc_count == n + 1


def test_vectors_and_ranking_do_not_move(tmp_path):
    a, b = fish(tmp_path / "a"), fish(tmp_path / "b")
    a.eat(LINE, admit=False)
    b.eat(LINE, speaker="captain", admit=False)
    assert [list(c.mi_vector) for c in a.fish.crystals] == [list(c.mi_vector) for c in b.fish.crystals]
    rank = lambda e: [(m["text"], m["relevance"]) for m in e.taste_dict("a lamp and a speaker", top=10, no_heat=True)["matches"]]
    assert rank(a) == rank(b)


def test_eat_path_marks_the_file(tmp_path):
    f = tmp_path / "x.txt"
    f.write_text(LINE, encoding="utf-8")
    e = fish(tmp_path / "s")
    e.eat_path(f, speaker="captain")
    assert "captain" in held(e)


def _serve(engine):
    import threading
    from http.server import ThreadingHTTPServer
    from linafish import converse
    cls = next(c for n, c in vars(converse).items() if inspect.isclass(c) and hasattr(c, "_get_crystals"))
    handler = type("H", (cls,), {"engine": engine, "mind_name": "server", "_check_auth": lambda self: True,
                                 "log_message": lambda *a: None})
    s = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_address[1]}"


def _call(url, body=None):
    import urllib.request
    r = urllib.request.Request(url, json.dumps(body).encode() if body is not None else None, {"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=10).read())


def test_fish_to_fish_and_the_server_never_fills_it_in(tmp_path):
    a, b = fish(tmp_path / "a"), fish(tmp_path / "b")
    other = "Nobody has said whose words these are, so the fish must not guess."
    sa, ua = _serve(a)
    sb, ub = _serve(b)
    try:
        _call(ua + "/eat", {"text": LINE, "speaker": "captain", "source": "one"})
        _call(ua + "/eat", {"text": other, "source": "two"})
        rows = _call(ua + "/crystals")
        rows = rows if isinstance(rows, list) else rows["crystals"]
        rows = [r for r in rows if r["text"] in (LINE, other)]
        assert {r["text"]: r.get("speaker") for r in rows} == {LINE: "captain", other: None}
        _call(ub + "/crystals", rows)
        assert held(b) == ["captain"] and held(b, other) == [None]
    finally:
        sa.shutdown(); sb.shutdown()


def test_school_central_members_and_refeed(tmp_path):
    from linafish.school import School
    s = School(state_dir=tmp_path / "school", central_state_dir=tmp_path / "c", git_autocommit=False)
    s.add_member("m")
    for t in SEED:
        s.eat(t)
    s.eat(LINE, speaker="captain")
    assert held(s.central) == ["captain"] and held(s.members["m"]) == ["captain"]
    s.central._save_state()
    s.refeed("m")
    assert held(s.members["m"]) == ["captain"]


def test_listener_keeps_two_speakers_and_refuses_one_twice(tmp_path):
    from linafish.listener import FishListener
    e = fish(tmp_path)
    l = FishListener(e)
    l.feed(LINE, source="a", speaker="captain")
    l.feed(LINE, source="b", speaker="olorina")
    l.feed(LINE, source="c", speaker="captain")
    assert sorted(held(e)) == ["captain", "olorina"]


def test_listener_reads_a_named_speaker_and_never_the_envelope_sender(tmp_path):
    from linafish.listener import FishListener
    e = fish(tmp_path)
    l = FishListener(e)
    l.feed(json.dumps({"text": LINE, "speaker": "captain"}), source="a")
    l.feed(json.dumps({"text": LINE + " Again.", "from": "relay"}), source="b")
    assert held(e) == ["captain"] and held(e, LINE + " Again.") == [None]


def test_source_mind_is_not_the_speaker(tmp_path):
    e = fish(tmp_path)
    e.eat(LINE, source_mind="olorina", admit=False)
    assert held(e) == [None]
    assert Crystal.__dataclass_fields__["speaker"].default is None


def test_a_deposit_on_purpose_passes_the_repeat_gate_over_http(tmp_path):
    from linafish.habituation import Decision
    e = fish(tmp_path)
    e.habituation.observe = lambda *a, **k: Decision(False, 0.0, "ep", 1, "habituated")      # a gate that refuses everything
    s, u = _serve(e)
    try:
        body = {"text": LINE, "speaker": "captain", "source": "x"}
        assert _call(u + "/eat", body)["reason"] == "habituated"
        assert _call(u + "/eat", {**body, "admit": 0})["reason"] == "habituated", "only a literal false opens it"
        assert _call(u + "/eat", {**body, "admit": False})["crystals_added"] == 1
        assert held(e) == ["captain"]
    finally:
        s.shutdown()


def test_mcp_eat_takes_a_speaker(tmp_path, monkeypatch):
    from linafish import server
    e = fish(tmp_path)
    got = {}
    monkeypatch.setattr(server, "_run_stdio_loop", lambda info, tools, handlers: got.update(tools=tools, h=handlers))
    monkeypatch.setattr(server, "FishEngine", lambda *a, **k: e)
    server.serve_fish(state_dir=tmp_path)
    eat = next(t for t in got["tools"] if t["name"] == "fish_eat")
    assert "speaker" in eat["inputSchema"]["properties"] and eat["inputSchema"]["required"] == ["text"]
    got["h"]["fish_eat"]({"text": LINE, "speaker": "captain"})
    assert held(e) == ["captain"]


def test_room_listener_hash_knows_two_speakers():
    from linafish.daemon import _listener_content_hash as h
    assert h(LINE, "captain") != h(LINE, "olorina") != h(LINE)
    assert h(LINE) == h(LINE, None)
