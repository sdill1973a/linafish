"""A turn copied from one fish to another stays a turn: same episode_id, the places in it kept (linafish#125, the rest)."""
from test_speaker import _call, _serve
from linafish.engine import FishEngine


def _fish(d):
    return FishEngine(state_dir=d, name=d.name, git_autocommit=False)


def test_a_pair_travels_as_a_pair_and_absent_travels_as_absent(tmp_path):
    (tmp_path / "a").mkdir(); (tmp_path / "b").mkdir()
    a, b = _fish(tmp_path / "a"), _fish(tmp_path / "b")
    a.eat("how did the creek sound at night when we camped", speaker="captain", episode_id="turn-7", episode_seq=0, episode_kind="turn")
    a.eat("low and steady, the water ran over the stones until dawn", speaker="anchor", episode_id="turn-7", episode_seq=1, episode_kind="turn")
    (sa, ua), (sb, ub) = _serve(a), _serve(b)
    rows = _call(ua + "/crystals")
    assert [(r["episode_id"], r["episode_seq"], r["speaker"]) for r in rows] == [("turn-7", 0, "captain"), ("turn-7", 1, "anchor")]
    _call(ub + "/crystals", rows)
    assert [(c.episode_id, c.episode_seq, c.episode_kind, c.speaker) for c in b.fish.crystals] == [
        ("turn-7", 0, "turn", "captain"), ("turn-7", 1, "turn", "anchor")]
    c = a.fish.crystals[0]; c.episode_id = c.episode_seq = c.episode_kind = None
    assert not any(k.startswith("episode") for k in _call(ua + "/crystals")[0])
    sa.shutdown(); sb.shutdown()
