"""The growth record holds plain numbers, whatever holds the vectors.

With LINAFISH_LIGHT_VECTORS=on a vector comes back from the sidecar as numpy float32. On numpy 2 a float32 added to a
Python float stays float32, which json refuses: the record was not saved, and every later GET /health failed on it.
numpy 1 turns the same sum into float64, which json accepts, so the type is checked here and not only the dump.
"""
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

np = pytest.importorskip("numpy")

from linafish import converse
from linafish import crystallizer_v3 as cv
from linafish.engine import FishEngine
from linafish.metrics import FishSnapshot, _coupling_stats

WORDS = ("river memory compression truth ache recursion daughter build fish school crystal glyph chain record "
         "archive light vector voice table door ground road truck camp creek persimmon map chapter novel").split()


def _text(i):
    return f"Passage {i}: the " + " ".join(WORDS[(i * 7 + j * 3) % len(WORDS)] for j in range(14)) + " held."


@pytest.fixture
def light(tmp_path, monkeypatch):
    monkeypatch.setenv("LINAFISH_LIGHT_VECTORS", "off")
    e = FishEngine(state_dir=tmp_path, name="t", git_autocommit=False)
    for i in range(60):
        e.eat(_text(i), admit=False)
    e.flush()
    monkeypatch.setenv("LINAFISH_LIGHT_VECTORS", "on")
    e = FishEngine(state_dir=tmp_path, name="t", git_autocommit=False)
    for c in e.fish.crystals:       # the average reads resonance first; leave only the sidecar vectors to read
        c.resonance = []
    assert any(isinstance(c.mi_vector, cv.VecView) for c in e.fish.crystals), "no sidecar vector: this proves nothing"
    return e


def test_every_number_in_a_snapshot_is_plain(light):
    snap = FishSnapshot.capture(light)
    assert any(snap.dimension_distribution.values())
    assert {type(v) for v in snap.dimension_distribution.values()} == {float}
    json.dumps(vars(snap))


def test_a_numpy_coupling_does_not_reach_the_record(light):
    a, b = light.fish.crystals[:2]
    a.couplings = [(b.id, np.float32(0.5))]
    assert [type(v) for v in _coupling_stats([a, b])] == [float, float]


def test_health_still_answers_after_upkeep(light, tmp_path):
    light.maintain()
    assert json.loads((tmp_path / "t_growth.json").read_text())["snapshots"]
    handler = type("H", (converse.ConverseHandler,), {"engine": light})
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_port}/health", timeout=30) as r:
            assert json.loads(r.read())["growth"]["snapshots"] == 1
    finally:
        srv.shutdown()
        srv.server_close()
