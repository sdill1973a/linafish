"""Questions that arrive together before the search index exists must not spoil it."""
import sys
import threading

from linafish.engine import FishEngine


def test_first_questions_arriving_together_all_answer(tmp_path, monkeypatch):
    monkeypatch.setenv("LINAFISH_TASTE_SPARSE", "on")
    e = FishEngine(state_dir=tmp_path, name="t")
    words = ["heron", "lantern", "ferry", "bakery", "creek", "harbor", "copper", "willow"]
    for i in range(160):
        e.eat(f"The {words[i % 8]} number {i} waited by the {words[(i * 3 + 1) % 8]} until morning came.", source="t")
    n = len(e.fish.crystals)
    assert n > 50
    old = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        for _ in range(10):
            e._sparse = None
            gate, bad = threading.Barrier(8), []

            def ask():
                gate.wait()
                try:
                    e._sparse_index()
                    if e._sparse.n_docs != n:
                        bad.append(e._sparse.n_docs)
                except Exception as x:  # noqa: BLE001
                    bad.append(repr(x))
            ts = [threading.Thread(target=ask) for _ in range(8)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            assert not bad, bad
    finally:
        sys.setswitchinterval(old)
