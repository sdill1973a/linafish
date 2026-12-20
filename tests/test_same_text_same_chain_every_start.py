"""The same texts give the same chains and keywords whatever order Python hashes strings in."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE = """
import json, sys
from linafish.crystallizer_v3 import UniversalFish
from linafish.parser import CognitiveParser, _EXEMPLAR_INDEX
words = sorted(w for w, dims in _EXEMPLAR_INDEX.items() if len(dims) > 1)
p = CognitiveParser()
tied = [[w, list(p._score_token(w, "noun"))] for w in words]
texts = ["apple banana cherry damson elder fig grape hazel", "iris jasmine kale lemon mango nettle olive pear"]
f = UniversalFish(state_dir=sys.argv[1])
f.learn(texts); f.freeze()
made = f.crystallize_batch(texts, source="t", couple=False)
print("OUT" + json.dumps([tied, [c.keywords for c in made]]))
"""


def _run(seed, where):
    env = dict(os.environ, PYTHONHASHSEED=str(seed), PYTHONPATH=str(ROOT))
    out = subprocess.run([sys.executable, "-c", CODE, str(where)], env=env, cwd=str(where),
                         capture_output=True, text=True, timeout=60, check=True).stdout
    return json.loads(next(l for l in out.splitlines() if l.startswith("OUT"))[3:])


def test_ties_settle_the_same_way_on_every_start(tmp_path):
    runs = []
    for seed in (1, 2, 3, 4):
        d = tmp_path / str(seed)
        d.mkdir()
        runs.append(_run(seed, d))
    assert runs[0][0], "no word sits in two dimensions, so this would prove nothing"
    assert all(r == runs[0] for r in runs[1:])
