#!/usr/bin/env python3
"""fish-eval harness: every route and most verbs of an installed linafish, on a practice fish it makes itself.

  python harness.py [--repo DIR] [--out FILE.tsv]

WHAT IT TOUCHES: a new temporary folder, used as home and as state directory. No real fish is read or written.
It tests whichever linafish the running Python imports; --repo puts a checkout in front. The version printed is
the one the child process reported, never the one in the repo.
A row passes when the answer holds a word or value only a right answer would hold. Rows named "runs" check less: a clean
exit and the usual heading, not whether the content is good.
NOT RUN, by the sheet's rules: seal, update, feedback, bridge. Not run because they need a broker, a model key or
never return: room, listen, watch, demo, serve (MCP over stdio).
"""
import argparse, json, os, re, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request
from pathlib import Path

# Practice facts, made up. kind: word = the question shares its rare words; number = only a number tells it from
# its neighbours; other = asked in different words than it was written.
FACTS = [
    ("word", "The ferry Marigold was repainted green after the harbour fire.", "What happened to the ferry Marigold after the harbour fire?", "Marigold"),
    ("word", "Tobias keeps the spare lantern oil under the chapel stairs.", "Where is the spare lantern oil kept?", "lantern oil"),
    ("word", "The orchard gate sticks in wet weather because the hinge was hung upside down.", "Why does the orchard gate stick?", "orchard gate"),
    ("number", "In the boathouse by the slipway, locker 4471 is the one that holds the brass sextant.", "What does locker 4471 hold?", "locker 4471"),
    ("number", "In the boathouse by the slipway, locker 9032 is the one that holds the winter sails.", "What does locker 9032 hold?", "locker 9032"),
    ("number", "In the boathouse by the slipway, locker 1185 is the one that holds the signal flags.", "What does locker 1185 hold?", "locker 1185"),
    ("other", "The baker's youngest child refused to go near the pond after the goose incident.", "Which kid is scared of water birds?", "goose incident"),
    ("other", "Nobody could start the tractor until someone noticed the tank was dry.", "Why wouldn't the farm vehicle run?", "tractor"),
]
BLOB = "data:image/png;base64," + "Qm9v/Zm9x+" * 30  # a picture stored as text: its pieces are not words
ABSENT = ["What colour is the mayor's submarine?", "Who won the chess tournament in Reykjavik?",
          "What does locker 7777 hold?", "Which gate did the ferry choose for its birthday?"]
FILLER = ["The {a} was {v} by the {b} on a quiet {d}, and the {c} wrote it down before supper.".format(a=a, v=v, b=b, c=c, d=d)
          for a, v, b, c, d in zip(
              ["ledger", "kettle", "compass", "ladder", "violin", "anchor chain", "stove", "quilt", "map", "bell"] * 9,
              ["mended", "borrowed", "polished", "counted", "carried", "measured", "sold"] * 13,
              ["cooper", "teacher", "gardener", "pilot", "weaver", "mason", "clerk", "miller", "nurse", "cook", "smith"] * 9,
              ["apprentice", "captain's clerk", "postmaster", "librarian", "grocer"] * 18,
              ["Monday", "morning", "evening", "afternoon", "winter night", "holiday"] * 15)]

ROWS = []  # paths and the machine name are taken out of every note, so the table can be shared
def row(group, name, ok, note=""):
    ROWS.append((group, name, "pass" if ok else "FAIL", re.sub(r"\S*fish_eval_\w+", "TMP", re.sub(r"\s+", " ", str(note))).replace(socket.gethostname(), "HOST")[:200]))

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

def call(port, method, path, body=None, raw=None, timeout=60):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r: return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e: return e.code, e.read().decode("utf-8", "replace")
    except Exception as e: return 0, repr(e)

def js(t):
    try: return json.loads(t)
    except Exception: return None

class Box:
    def __init__(self, repo):
        self.root = Path(tempfile.mkdtemp(prefix="fish_eval_")); self.home = self.root / "home"; self.home.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home), PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
                        GIT_CONFIG_GLOBAL=str(self.home / ".gitconfig"))
        for k in [k for k in self.env if k.startswith("LINAFISH_") or k == "PYTHONPATH"]: self.env.pop(k)
        if repo: self.env["PYTHONPATH"] = str(Path(repo).resolve())
    def cli(self, *a, stdin=None, timeout=180, env=None):
        try:
            p = subprocess.run([sys.executable, "-m", "linafish", *map(str, a)], cwd=self.root, env=dict(self.env, **(env or {})), input=stdin,
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
            return p.returncode, p.stdout + p.stderr
        except subprocess.TimeoutExpired: return "timeout", ""
    def serve(self, verb, state, name, env=None):
        port = free_port(); log = open(self.root / f"{verb}_{port}.log", "w")
        p = subprocess.Popen([sys.executable, "-m", "linafish", verb, "-n", name, "--state-dir", str(state), "-p", str(port)],
                             cwd=self.root, env=dict(self.env, **(env or {})), stdout=log, stderr=log)
        for _ in range(240):
            if call(port, "GET", "/health", timeout=5)[0] == 200: return p, port
            if p.poll() is not None: break
            time.sleep(0.5)
        p.kill(); raise RuntimeError((self.root / f"{verb}_{port}.log").read_text(errors="replace")[-600:])

def stop(p):
    p.terminate()
    try: p.wait(15)
    except subprocess.TimeoutExpired: p.kill()

def common_routes(g, port, n_min):
    c, t = call(port, "GET", "/"); row(g, "GET /", c == 200 and "taste" in t, c)
    c, t = call(port, "GET", "/health"); d = js(t); row(g, "GET /health", c == 200 and bool(d) and any(isinstance(v, int) and v >= n_min for v in d.values()), f"{c} {sorted(d)[:8] if d else t[:80]}")
    c, t = call(port, "GET", "/pfc"); row(g, "GET /pfc", c == 200 and len(t) > 200, f"{c} {len(t)} chars")
    c, t = call(port, "GET", "/emerge"); d = js(t); row(g, "GET /emerge", c == 200 and isinstance(d, dict), f"{c} {t[:90]}")
    c, t = call(port, "GET", "/growth"); row(g, "GET /growth", c == 200 and len(t) > 10, f"{c} {t[:70]}")
    c, t = call(port, "GET", "/no-such-route"); row(g, "GET unknown route is 404", c == 404, c)
    c, t = call(port, "POST", "/eat", {"text": "The clockmaker Ysolde hid the winding key inside the hollow oak.", "source": "eval"})
    row(g, "POST /eat", c == 200 and isinstance(js(t), dict), f"{c} {t[:90]}")
    c, t = call(port, "POST", "/taste", {"text": "clockmaker Ysolde winding key hollow oak", "format": "json", "top": 3})
    d = js(t) or {}; whole = js(call(port, "POST", "/taste", {"text": "The clockmaker Ysolde hid the winding key inside the hollow oak.", "format": "json", "top": 3})[1]) or {}
    row(g, "eaten text is found at once by its whole sentence", any("Ysolde" in m.get("text", "") for m in whole.get("matches", [])), f"n={whole.get('match_count')}")
    row(g, "eaten text is found at once by its new words", c == 200 and any("Ysolde" in m.get("text", "") for m in d.get("matches", [])), f"{c} n={d.get('match_count')}")
    c, t = call(port, "POST", "/eat", {"text": "Pier 12 floods at noon in May.", "source": "eval"}); d = js(t) or {}
    row(g, "POST /eat of 30 letters is kept, or says why not", c != 200 or d.get("crystals_added", 0) > 0 or any(k in t.lower() for k in ("skip", "short", "reason")), f"{c} {t[:90]}")
    c, t = call(port, "POST", "/taste", {"text": "ferry harbour fire"}); row(g, "POST /taste as text", c == 200 and len(t) > 10, f"{c} {t[:70]}")
    c, t = call(port, "POST", "/taste", {}); row(g, "POST /taste without text is 400", c == 400, c)
    c, t = call(port, "POST", "/eat", {}); row(g, "POST /eat without text is 400", c == 400, c)
    c, t = call(port, "POST", "/taste", raw=b"{not json"); row(g, "broken JSON is 400", c == 400, f"{c} {t[:60]}")
    c, t = call(port, "POST", "/msg", {"from": "a", "to": "b", "text": "practice message", "body": "practice message", "message": "practice message"})
    row(g, "POST /msg", c in (200, 201), f"{c} {t[:90]}")
    c, t = call(port, "GET", "/inbox/b"); row(g, "GET /inbox shows it", c == 200 and "practice message" in t, f"{c} {t[:80]}")
    d = js(t) or {}; ms = d.get("messages", d if isinstance(d, list) else []); mid = (ms[0].get("id") or ms[0].get("msg_id")) if ms else None
    c, t = call(port, "POST", "/msg/read", {"mind_id": "b", "mind": "b", "reader": "b", "msg_id": mid, "id": mid, "ids": [mid], "msg_ids": [mid]})
    c2, t2 = call(port, "GET", "/inbox/b"); row(g, "POST /msg/read clears it", c == 200 and "practice message" not in t2, f"{c} {t[:60]} then {t2[:50]}")

def blind(g, port):
    """Pass, fixed before the run: held = right record in the first two; absent = no rows, or a band that is not 'grounded'."""
    tally = {}
    for kind, _, q, mark in FACTS:
        d = js(call(port, "POST", "/taste", {"text": q, "format": "json", "top": 5, "no_heat": True})[1]) or {}
        hits = [i + 1 for i, m in enumerate(d.get("matches", [])) if mark.lower() in m.get("text", "").lower()]
        ok = bool(hits) and hits[0] <= 2; tally.setdefault(kind, []).append(ok)
        row(g, f"held/{kind}: {q}", ok, f"rank {hits[0] if hits else '-'} band {(d.get('grounding') or {}).get('band')} n={d.get('match_count')}")
    d = js(call(port, "POST", "/taste", {"text": "Qm9v Zm9x", "format": "json", "top": 5, "no_heat": True})[1]) or {}
    row(g, "a picture stored as text is not indexed as words", not any("pasted a picture" in m.get("text", "") for m in d.get("matches", [])), f"n={d.get('match_count')}")
    d = js(call(port, "POST", "/taste", {"text": "zzq9", "format": "json", "top": 5, "no_heat": True})[1]) or {}
    row(g, "a made-up name with a digit in it returns no rows", not d.get("matches"), f"n={d.get('match_count')}")
    for q in ABSENT:
        d = js(call(port, "POST", "/taste", {"text": q, "format": "json", "top": 5, "no_heat": True})[1]) or {}
        band = (d.get("grounding") or {}).get("band"); ok = not d.get("matches") or band != "grounded"; tally.setdefault("absent", []).append(ok)
        row(g, f"absent: {q}", ok, f"rows {len(d.get('matches', []))} band {band}")
    return {k: f"{sum(v)}/{len(v)}" for k, v in tally.items()}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--repo"); ap.add_argument("--out"); ap.add_argument("--keep", action="store_true"); a = ap.parse_args()
    b = Box(a.repo); ver = b.cli("--version")[1].strip(); print("version that answered:", ver, "| python", sys.version.split()[0], "|", sys.platform)
    src = b.root / "writing"; src.mkdir()
    for i, t in enumerate([f[1] for f in FACTS] + FILLER): (src / f"note_{i:03}.md").write_text(t + "\n", encoding="utf-8")
    (src / "digit.md").write_text("Nine crates came off the cart, and crate 9 was the heavy one.\n", encoding="utf-8")
    (src / "pasted.md").write_text(f"Somebody pasted a picture of the slipway in here {BLOB} and then went home.\n", encoding="utf-8")
    st = b.root / "state"; N = "practice"; S = ["-n", N, "--state-dir", st]
    G = "cli"
    def t(name, args, want, codes=(0,), **k):
        c, o = b.cli(*args, **k); row(G, name, c in codes and re.search(want, o, re.I | re.S) is not None and "Traceback" not in o, f"exit {c} {o.strip()[-110:]}"); return o
    t("go", ["go", src, *S, "--no-serve"], r"Fish now holds \d+")
    made = sorted(p.name for p in st.glob("*")) if st.exists() else []; row(G, "go leaves crystals on disk", any("crystals" in m for m in made), made[:9])
    n0 = sum(1 for _ in open(next(st.glob("*crystals.jsonl")), encoding="utf-8")) if any("crystals.jsonl" in m for m in made) else 0
    t("go again", ["go", src, *S, "--no-serve"], r"already|Fish now holds \d+|crystals")
    n1 = sum(1 for _ in open(next(st.glob("*crystals.jsonl")), encoding="utf-8")) if n0 else 0; row(G, "second go: same crystal count", n0 and n0 == n1, f"{n0} then {n1}")
    shorts = b.root / "short"; shorts.mkdir(); SHORT = "Pier 12 floods at noon in May."; (shorts / "a.md").write_text(SHORT + "\n", encoding="utf-8"); (shorts / "b.md").write_text(FACTS[0][1] + "\n", encoding="utf-8")
    c, o = b.cli("go", shorts, "-n", "tiny", "--state-dir", b.root / "tiny", "--no-serve"); kept = any("Pier" in l for f in (b.root / "tiny").glob("*crystals.jsonl") for l in open(f, encoding="utf-8"))
    row(G, "a 30-letter note is kept, or go says it was skipped", kept or re.search(r"skip|too short", o, re.I) is not None, f"kept {kept}; said: {' '.join(re.findall(r'Found [^.]*[.]', o))}")
    one = b.root / "one.md"; one.write_text("The surveyor Quillon buried a tin of maps beside the north well.\n", encoding="utf-8")
    t("eat", ["eat", one, *S], r"crystal"); t("recall finds eaten text", ["recall", "Quillon", *S], "north well")
    t("recall finds a number", ["recall", "4471", *S], "sextant"); t("recall of an absent word says so", ["recall", "xylophonist", *S], r"No crystals", codes=(0, 1))
    t("ask", ["ask", "What happened to the ferry Marigold?", *S], "repainted green")
    fm = next(st.glob("*.fish.md"), st / f"{N}.fish.md"); t("status", ["status", fm], r"\d"); t("taste", ["taste", fm], r"\w{4}")
    for v, w in (("check", r"fed me \d+ entries"), ("whisper", r"you wrote"), ("history", r"\d+c \d+f"), ("diff", r"crystals: \d+"), ("soul", r"FORMATIONS")): t(v + " runs", [v, *S], w)
    t("meditate finds the harbour note", ["meditate", "harbour", *S], "repainted green"); t("meditate --json is JSON", ["meditate", "harbour", *S, "--json"], r"[\[{]")
    t("emerge", ["emerge", N, "--state-dir", st], r"phase|emergent"); t("hunt --status", ["hunt", N, "--state-dir", st, "--status"], r"Caught: \d")
    t("session status", ["session", "status", *S], r"Crystals: \d+"); t("session start", ["session", "start", "trial", *S], r"started: trial"); t("session end", ["session", "end", *S], r"merged: trial")
    t("classify", ["classify", "--user", "What did we decide about the boat?", "--assistant", "We decided to sell the boat because the hull is rotten."], r'"score": ')
    t("heart runs (silence is allowed)", ["heart", "the ferry and the harbour fire", "--state-dir", st], r"", codes=(0,))
    side = b.root / "side"; t("style add", ["style", "add", "plain", "short sentences, no fuss", "--voice-from", src, "--state-dir", side], r"plain"); t("style list shows it", ["style", "list", "--state-dir", side], r"plain")
    t("style invoke answers from its own notes", ["style", "invoke", "plain", "ferry harbour fire", "--state-dir", side], "repainted green")
    days = b.root / "days"; days.mkdir(); [(days / f"2026-01-05-{i}.md").write_text(x[1] + " " + FILLER[i] + "\n", encoding="utf-8") for i, x in enumerate(FACTS)]
    t("daily build --date builds that day", ["daily", "build", "--date", "2026-01-05", "--source", days, "--state-dir", b.root / "side2"], r"2026-01-05"); t("daily build DATE", ["daily", "build", "2026-01-05", "--source", days, "--state-dir", side], r"built for 2026-01-05"); t("daily list shows it", ["daily", "list", "--state-dir", side], r"2026-01-05"); t("daily info", ["daily", "info", "2026-01-05", "--state-dir", side], r"2026-01-05")
    t("keeper init", ["keeper", "init", "lamp", "holds what we know about the harbour", "--seed", src, "--state-dir", side], r"lamp"); t("keeper invoke answers from its own notes", ["keeper", "invoke", "lamp", "ferry Marigold harbour fire", "--state-dir", side], "repainted green")
    t("vizmem list", ["vizmem", "list", "--state-dir", side], r"no bindings")
    sch = ["--state-dir", b.root / "school", "--central-dir", b.root / "school_mouth"]
    t("school init", ["school", "init", *sch], r"initialized"); t("school add", ["school", "add", "boats", *sch], r"Added member: boats"); t("school eat a folder", ["school", "eat", src, *sch], r"boats: \+[1-9]"); t("school eat text", ["school", "eat", "The ferry Marigold left the harbour at dawn with two passengers.", *sch], r"Central: \+1"); t("school status", ["school", "status", *sch], r"1 member")
    ix = b.root / "ix.json"; t("afferent build", ["afferent", "build", b.root / "school", ix], r"indexed 1 "); t("afferent route wakes the member", ["afferent", "route", ix, FILLER[0]], r"boats")
    t("doctor", ["doctor", "--state-dir", st, "--name", N], r"python", codes=(0, 1)); t("capabilities", ["capabilities"], "taste"); t("introduce", ["introduce"], "End of AI briefing")
    t("fuse", ["fuse", src, "-n", "iron", "--state-dir", b.root / "fuse"], r"fusion_result", timeout=400)
    copy = b.root / "copy"; shutil.copytree(st, copy); C = ["-n", N, "--state-dir", copy]
    t("live", ["live", *C], r"now living"); t("compact", ["compact", *C], r"Vocab: \d+"); t("revectorize", ["revectorize", *C], r"Epoch: \d+", timeout=400); t("recall still works after those three", ["recall", "Quillon", *C], "north well")
    t("absorb", ["absorb", next(st.glob("*crystals.jsonl"), one), "-n", "second", "--state-dir", b.root / "absorbed"], r"\d\d absorbed")
    t("revert refuses or asks without -y", ["revert", *C], r"Cancelled", codes=(1,), stdin="n\n")
    if "speakers" in b.cli("--help")[1]: t("speakers with a missing file says so plainly", ["speakers", b.root / "none.tsv", *C], r"\w", codes=(1, 2))
    row(G, "nothing written to the practice home by --state-dir verbs", not (b.home / ".linafish").exists() or not any((b.home / ".linafish").glob("*crystals*")), [p.name for p in (b.home / ".linafish").glob("*")][:8] if (b.home / ".linafish").exists() else "no folder")
    tallies = {}
    for route, env in (("dense", {"LINAFISH_TASTE_SPARSE": "off"}), ("sparse", {"LINAFISH_TASTE_SPARSE": "on"})):
        s2 = b.root / f"serve_{route}"; shutil.copytree(st, s2)
        try: p, port = b.serve("converse", s2, N, env)
        except RuntimeError as e: row(f"converse/{route}", "starts", False, e); continue
        g = f"converse/{route}"; row(g, "starts", True)
        try:
            tallies[route] = blind(f"blind/{route}", port); common_routes(g, port, 50)
            c, x = call(port, "GET", "/crystals"); d = js(x); row(g, "GET /crystals", c == 200 and isinstance(d, list) and len(d) > 50, f"{c} {len(d) if d else 0}")
            c, x = call(port, "GET", "/crystals?since=2999-01-01T00:00:00"); row(g, "GET /crystals?since=future is empty", c == 200 and js(x) == [], f"{c} {x[:40]}")
            c, x = call(port, "POST", "/crystals", [{"text": "A visiting mind left word that the lighthouse stairs need sweeping.", "source_mind": "visitor"}]); row(g, "POST /crystals", c == 200 and (js(x) or {}).get("accepted") == 1, f"{c} {x[:80]}")
            c, x = call(port, "GET", "/minds"); row(g, "GET /minds names the visitor", c == 200 and "visitor" in x, f"{c} {x[:80]}")
            c, x = call(port, "POST", "/recall_episodic", {"text": "ferry Marigold harbour fire", "k": 2}); row(g, "POST /recall_episodic", c == 200 and "moments" in x, f"{c} moments={len((js(x) or {}).get('moments', []))}")
            c, x = call(port, "GET", "/moment/anything"); row(g, "GET /moment is closed by default (403)", c == 403, c)
            told = re.findall(r"(GET|POST) (/[a-z-]+)", call(port, "GET", "/growth")[1])
            for m, r in told: c, x = call(port, m, r, {} if m == "POST" else None, timeout=300); row(g, f"/growth says to use {m} {r}: it exists here", c != 404, c)
        finally: stop(p)
    s3 = b.root / "serve_http"; shutil.copytree(st, s3)
    try:
        p, port = b.serve("http", s3, N); g = "http"; row(g, "starts", True)
        try:
            common_routes(g, port, 50)
            for r in ("/boot", "/fish"): c, x = call(port, "GET", r); row(g, f"GET {r}", c == 200 and len(x) > 200, f"{c} {len(x)} chars")
            c, x = call(port, "POST", "/match", {"text": "ferry Marigold repainted green harbour fire"}); row(g, "POST /match", c == 200 and "Marigold" in x, f"{c} {x[:80]}")
            c, x = call(port, "POST", "/re-eat", {}, timeout=300); row(g, "POST /re-eat", c == 200 and isinstance(js(x), dict), f"{c} {x[:80]}")
            c, x = call(port, "GET", "/growth"); row(g, "GET /growth after /re-eat has data", c == 200 and "No growth data" not in x, f"{c} {x[:60]}")
            c, x = call(port, "POST", "/shutdown", {}); time.sleep(4); row(g, "POST /shutdown stops it", c == 200 and p.poll() is not None, f"{c} exit {p.poll()}")
        finally: stop(p)
    except RuntimeError as e: row("http", "starts", False, e)
    lines = ["group\tcheck\tresult\tnote"] + ["\t".join(r) for r in ROWS]
    if a.out: Path(a.out).write_text("\n".join([f"# {ver}, python {sys.version.split()[0]}, {sys.platform}"] + lines) + "\n", encoding="utf-8")
    for r in ROWS:
        if r[2] == "FAIL": print("FAIL", r[0], "|", r[1], "|", r[3])
    print("rows", len(ROWS), "pass", sum(r[2] == "pass" for r in ROWS), "fail", sum(r[2] == "FAIL" for r in ROWS)); print("blind", tallies)
    print("kept", b.root) if a.keep else shutil.rmtree(b.root, ignore_errors=True)

if __name__ == "__main__": main()
