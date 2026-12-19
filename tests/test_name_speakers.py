"""Naming who said it on crystals a fish already holds (linafish#127). The caller decides; nothing else moves."""
import json
import subprocess
import sys
import urllib.error

import pytest

from test_speaker import LINE, SEED, _call, _serve, fish


def ids(e):
    return {c.text: c.id for c in e.fish.crystals}


def rows(e):
    return [json.loads(x) for x in open(e.fish.crystal_log_path, encoding="utf-8") if x.strip()]


def test_two_named_one_left_and_nothing_else_moves(tmp_path):
    e = fish(tmp_path)
    before, i = rows(e), ids(e)
    r = e.name_speakers({i[SEED[0]]: "Ada", i[SEED[1]]: "Ben"})
    assert r == {"named": 2, "unchanged": 0, "kept": [], "missing": [], "ambiguous": []}
    e = fish(tmp_path)                                  # from disk
    assert [c.speaker for c in e.fish.crystals] == ["Ada", "Ben", None, None]
    after = rows(e)
    for b, a in zip(before, after):
        for k in ("id", "ts", "text", "source", "source_mind", "miv_b32", "keywords", "ache"):
            assert a.get(k) == b.get(k), k
    assert "speaker" not in after[2]


def test_a_second_run_changes_nothing(tmp_path):
    e = fish(tmp_path)
    names = {ids(e)[SEED[0]]: "Ada"}
    e.name_speakers(names)
    raw = open(e.fish.crystal_log_path, "rb").read()
    r = e.name_speakers(names)
    assert (r["named"], r["unchanged"]) == (0, 1)
    assert open(e.fish.crystal_log_path, "rb").read() == raw


def test_an_existing_speaker_is_kept_unless_told(tmp_path):
    e = fish(tmp_path)
    i = ids(e)[SEED[0]]
    e.name_speakers({i: "Ada"})
    assert e.name_speakers({i: "Ben"})["kept"] == [i] and e.fish.crystals[0].speaker == "Ada"
    assert e.name_speakers({i: "Ben"}, overwrite=True)["named"] == 1 and e.fish.crystals[0].speaker == "Ben"


def test_missing_and_ambiguous_ids_are_said(tmp_path):
    e = fish(tmp_path)
    e.fish.crystals[1].id = e.fish.crystals[0].id
    twin = e.fish.crystals[0].id
    r = e.name_speakers({twin: "Ada", "nobody": "Ada"})
    assert r["ambiguous"] == [twin] and r["missing"] == ["nobody"] and r["named"] == 0
    assert all(c.speaker is None for c in e.fish.crystals)


@pytest.mark.parametrize("blank", ["", "  ", "unknown", None])
def test_a_blank_name_changes_nothing(tmp_path, blank):
    e = fish(tmp_path)
    i = ids(e)
    with pytest.raises(ValueError):
        e.name_speakers({i[SEED[0]]: "Ada", i[SEED[1]]: blank})
    assert all(c.speaker is None for c in e.fish.crystals)


def test_dedupe_follows_the_name(tmp_path):
    e = fish(tmp_path, dedupe=True)
    e.eat(LINE, admit=False)
    e.name_speakers({ids(e)[LINE]: "Ada"})
    assert e.eat(LINE, speaker="Ada", admit=False).get("reason") == "duplicate"
    assert e.eat(LINE, speaker="Ben", admit=False)["crystals_added"] == 1


def test_a_failed_write_leaves_memory_as_the_file_is(tmp_path, monkeypatch):
    e = fish(tmp_path)

    def boom(*a):
        raise OSError("disk full")
    raw = open(e.fish.crystal_log_path, "rb").read()
    monkeypatch.setattr("linafish.crystallizer_v3.os.replace", boom)
    with pytest.raises(OSError):
        e.name_speakers({ids(e)[SEED[0]]: "Ada"})
    assert e.fish.crystals[0].speaker is None
    assert open(e.fish.crystal_log_path, "rb").read() == raw
    assert not list(tmp_path.glob("*.names-tmp"))


def lines(e):
    return open(e.fish.crystal_log_path, "rb").read().split(b"\n")


def name_first_after(tmp_path, change):
    """A fish whose log was changed by hand, then its first crystal named: the lines before and after."""
    e = fish(tmp_path)
    i, before = e.fish.crystals[0].id, lines(e)
    change(before)
    open(e.fish.crystal_log_path, "wb").write(b"\n".join(before))
    e = fish(tmp_path)
    assert e.name_speakers({i: "Ada"})["named"] == 1
    assert fish(tmp_path).fish.crystals[0].speaker == "Ada"
    return before, lines(e)


def test_a_line_the_loader_cannot_read_is_still_there(tmp_path):
    bad = b'AAAAAIeJ6EFSohxAGW4O", "couplings": []}'
    b, a = name_first_after(tmp_path, lambda x: x.insert(2, bad))
    assert a[2] == bad and a[1:] == b[1:]


def test_formation_on_disk_is_left_alone(tmp_path):
    def change(x):
        for n in range(4):
            x[n] = json.dumps({**json.loads(x[n]), "formation": "OLD_LABEL"}).encode()
    b, a = name_first_after(tmp_path, change)
    assert a[1:] == b[1:] and json.loads(a[0])["formation"] == "OLD_LABEL"


def test_text_the_loader_repairs_is_not_rewritten(tmp_path):
    def change(x):
        for n in (0, 1):
            x[n] = json.dumps({**json.loads(x[n]), "text": "a broken \udc9d mark, here and kept"}).encode()
    b, a = name_first_after(tmp_path, change)
    assert a[1:] == b[1:] and json.loads(a[0])["text"] == "a broken \udc9d mark, here and kept"


@pytest.mark.parametrize("line", [
    '{"id": "a", "v": [1.50, 2e3], "t": "x, }\\" y"}\n', '{"id":"a","speaker":null,"z":{"speaker":"no"}}\r\n',
    '  { "speaker" : "Old" , "id" : "a" }', '{"id": "a", "t": "bad \udc81 byte"}', '{}'])
def test_only_the_one_key_moves(line):
    from linafish.crystallizer_v3 import _set_top_key
    out = _set_top_key(line, "speaker", "Zoë")
    assert json.loads(out) == {**json.loads(line), "speaker": "Zoë"}
    cut = out.replace(', "speaker": "Zoë"', "").replace('"speaker": "Zoë"', "").replace('"Zoë"', "")
    assert cut in (line, line.replace("null", "", 1), line.replace('"Old"', ""))


def test_an_id_the_log_does_not_hold_once_changes_nothing(tmp_path):
    e = fish(tmp_path)
    i, raw = e.fish.crystals[0].id, open(e.fish.crystal_log_path, "rb").read()
    open(e.fish.crystal_log_path, "ab").write(raw.split(b"\n")[0] + b"\n")
    raw = open(e.fish.crystal_log_path, "rb").read()
    with pytest.raises(RuntimeError):
        e.name_speakers({i: "Ada"})
    assert e.fish.crystals[0].speaker is None and open(e.fish.crystal_log_path, "rb").read() == raw


def test_eating_goes_on_after_naming(tmp_path):
    e = fish(tmp_path)
    e.name_speakers({ids(e)[SEED[0]]: "Ada"})
    e.eat(LINE, speaker="Ben", admit=False)
    assert [c.speaker for c in fish(tmp_path).fish.crystals] == ["Ada", None, None, None, "Ben"]


def test_over_http(tmp_path):
    e = fish(tmp_path)
    s, u = _serve(e)
    try:
        assert _call(u + "/speakers", {"names": {ids(e)[SEED[0]]: "Ada"}})["named"] == 1
        for bad in ({}, {"names": []}, {"names": {"x": ""}}):
            with pytest.raises(urllib.error.HTTPError) as err:
                _call(u + "/speakers", bad)
            assert err.value.code == 400
    finally:
        s.shutdown()


def test_the_server_with_no_token_fills_in_names_but_cannot_change_one(tmp_path):
    import threading
    from http.server import ThreadingHTTPServer
    from linafish.http_server import FishHandler
    e = fish(tmp_path)
    i = ids(e)[SEED[0]]
    srv = ThreadingHTTPServer(("127.0.0.1", 0), type("H", (FishHandler,), {"engine": e}))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    u = f"http://127.0.0.1:{srv.server_address[1]}/speakers"
    try:
        assert _call(u, {"names": {i: "Ada"}})["named"] == 1
        with pytest.raises(urllib.error.HTTPError) as err:
            _call(u, {"names": {i: "Ben"}, "overwrite": True})
        assert err.value.code == 403
        assert _call(u, {"names": {i: "Ben"}})["kept"] == [i]
        assert fish(tmp_path).fish.crystals[0].speaker == "Ada"
    finally:
        srv.shutdown()


@pytest.mark.parametrize("caller, token, may", [
    ("203.0.113.5", None, False), ("203.0.113.5", "s3", True), ("127.0.0.1", None, True), ("::ffff:127.0.0.1", None, True)])
def test_converse_changes_a_name_only_for_a_token_or_this_machine(tmp_path, caller, token, may):
    e = fish(tmp_path)
    i = ids(e)[SEED[0]]
    s, u = _serve(e)                                    # _serve lets every caller past the token check itself

    def setup(self, _real=s.RequestHandlerClass.setup):
        _real(self)
        self.client_address = (caller, 5000)
    s.RequestHandlerClass.setup, s.RequestHandlerClass.auth_token = setup, token
    try:
        assert _call(u + "/speakers", {"names": {i: "Ada"}})["named"] == 1      # a missing name: always
        if may:
            assert _call(u + "/speakers", {"names": {i: "Ben"}, "overwrite": True})["named"] == 1
        else:
            with pytest.raises(urllib.error.HTTPError) as err:
                _call(u + "/speakers", {"names": {i: "Ben"}, "overwrite": True})
            assert err.value.code == 403
        assert fish(tmp_path).fish.crystals[0].speaker == ("Ben" if may else "Ada")
    finally:
        s.shutdown()


def test_command_line(tmp_path):
    e = fish(tmp_path / "f")
    i = ids(e)[SEED[0]]
    names = tmp_path / "names.tsv"

    def run(text):
        names.write_text(text, encoding="utf-8")
        return subprocess.run([sys.executable, "-m", "linafish", "speakers", str(names), "-n", "t",
                               "--state-dir", str(tmp_path / "f")], capture_output=True, text=True, timeout=60)
    bad = run(f"{i}\tAda\nno tab here\n")
    assert bad.returncode and "line 2" in bad.stderr and fish(tmp_path / "f").fish.crystals[0].speaker is None
    ok = run(f"{i}\tAda\n")
    assert ok.returncode == 0 and "1 named" in ok.stdout, ok.stderr
    assert fish(tmp_path / "f").fish.crystals[0].speaker == "Ada"
    assert run("nobody\tAda\n").returncode == 1
