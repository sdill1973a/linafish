#!/usr/bin/env python3
"""probe_http.py: put a served fish's HTTP routes through their paces, read-only.

Prints tallies only: route, case, status, milliseconds, bytes, whether the body parsed
as JSON, and (for searches) how many results and which band. Never prints a query or a
returned text, so the output is safe to commit. Questions come from a private file kept
off this branch.

    probe_http.py http://127.0.0.1:PORT [--questions private.jsonl] [--write-ok]

--questions: one JSON object per line: {"id": "A1", "q": "...", "expect": "substring"|null}
             expect = a substring the right record must contain; null = the store should
             have nothing. Only id, rank of first hit holding `expect`, result count and
             band are printed.
--write-ok:  also probe routes that write (/eat, /speakers, /msg, /msg/read, POST
             /crystals). ONLY for a scratch fish. Off by default.
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request


def call(base, method, path, body=None, raw=None, timeout=60):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data is not None else {})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status, payload = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, payload = e.code, e.read()
    except Exception as e:  # timeout, reset, refused
        return {"status": type(e).__name__, "ms": int((time.time() - t0) * 1000), "bytes": 0, "json": False, "obj": None}
    ms = int((time.time() - t0) * 1000)
    try:
        obj = json.loads(payload)
        ok = True
    except Exception:
        obj, ok = None, False
    return {"status": status, "ms": ms, "bytes": len(payload), "json": ok, "obj": obj}


def shape(obj):
    """Result count and band from a search reply, without its text."""
    if not isinstance(obj, dict):
        return "", ""
    n = ""
    for key in ("results", "hits", "crystals", "matches", "episodes"):
        if isinstance(obj.get(key), list):
            n = f"{key}={len(obj[key])}"
            break
    g = obj.get("grounding") or obj.get("band") or ""
    band = g
    if isinstance(g, dict):
        band = f"{g.get('band')}/{g.get('route')}"
    if "match_count" in obj:
        n += f" of {obj.get('match_count')}/{obj.get('total_crystals')}"
    return n, str(band)[:40]


def row(route, case, r, extra=""):
    print(f"| {route} | {case} | {r['status']} | {r['ms']} | {r['bytes']} | {'yes' if r['json'] else 'no'} | {extra} |")


def texts_of(obj):
    out = []
    if isinstance(obj, dict):
        for key in ("results", "hits", "crystals", "matches", "episodes"):
            if isinstance(obj.get(key), list):
                for it in obj[key]:
                    out.append(json.dumps(it, ensure_ascii=False) if not isinstance(it, str) else it)
                return out
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base")
    ap.add_argument("--questions")
    ap.add_argument("--write-ok", action="store_true")
    a = ap.parse_args()
    base = a.base.rstrip("/")

    h = call(base, "GET", "/health")
    keys = sorted(h["obj"].keys()) if isinstance(h["obj"], dict) else []
    ver = (h["obj"] or {}).get("version") if isinstance(h["obj"], dict) else None
    print(f"version reported by /health: {ver if ver else 'NOT REPORTED'}")
    print(f"/health keys: {', '.join(keys)}")
    if isinstance(h["obj"], dict):
        o = h["obj"]
        print(f"crystals={o.get('crystals')} formations={o.get('formations')} vocab_size={o.get('vocab_size')} "
              f"frozen={o.get('frozen')} vectors_stale={'yes' if o.get('vectors_stale') else 'no'} degraded={o.get('degraded')}")
    print()
    print("| route | case | status | ms | bytes | json | shape |")
    print("|---|---|---|---|---|---|---|")

    # GET routes
    for path in ("/", "/health", "/pfc", "/growth", "/minds", "/emerge", "/crystals?since=9999999999",
                 "/inbox/nobody-fish-eval", "/moment/does-not-exist", "/no-such-route"):
        r = call(base, "GET", path)
        row("GET " + path.split("?")[0], "plain", r, shape(r["obj"])[0])

    # /taste edge cases (no_heat so a live fish is not warmed by the test)
    def taste(case, body=None, raw=None):
        if body is not None:
            body.setdefault("no_heat", True)
            body.setdefault("format", "json")
        r = call(base, "POST", "/taste", body=body, raw=raw)
        n, band = shape(r["obj"])
        row("POST /taste", case, r, f"{n} {band}".strip())
        return r

    taste("ordinary words", {"text": "memory and what goes with what", "top": 5})
    taste("empty text", {"text": "", "top": 5})
    taste("no text field", {"top": 5})
    taste("digits only", {"text": "127 2026 12 31", "top": 5})
    taste("punctuation only", {"text": "?!... --- ///", "top": 5})
    taste("nonsense word", {"text": "zxqvwkjh plorfnax", "top": 5})
    taste("non-latin", {"text": "記憶 память ذاكرة", "top": 5})
    taste("emoji", {"text": "\U0001F41F\U0001F511", "top": 5})
    taste("one stopword", {"text": "the", "top": 5})
    taste("100KB text", {"text": "memory " * 14000, "top": 5})
    taste("top=0", {"text": "memory", "top": 0})
    taste("top=-1", {"text": "memory", "top": -1})
    taste("top=500", {"text": "memory", "top": 500})
    taste("top is a string", {"text": "memory", "top": "five"})
    taste("text is a number", {"text": 12345, "top": 5})
    taste("text is a list", {"text": ["a", "b"], "top": 5})
    taste("format=text", {"text": "memory", "top": 3, "format": "text"})
    taste("malformed json", raw=b'{"text": "memory", ')
    taste("empty body", raw=b"")
    r = call(base, "GET", "/taste")
    row("GET /taste", "wrong method", r)

    # /recall_episodic
    for case, body in (("ordinary", {"text": "memory and what goes with what", "k": 3}),
                       ("empty", {"text": "", "k": 3}),
                       ("nonsense", {"text": "zxqvwkjh plorfnax", "k": 3}),
                       ("k=0", {"text": "memory", "k": 0}),
                       ("k is a string", {"text": "memory", "k": "x"})):
        r = call(base, "POST", "/recall_episodic", body=body)
        n, band = shape(r["obj"])
        row("POST /recall_episodic", case, r, f"{n} {band}".strip())

    # same query three times: does it answer the same, and how fast warm
    reps = [call(base, "POST", "/taste", body={"text": "what goes with what", "top": 5, "no_heat": True, "format": "json"})
            for _ in range(3)]
    same = len({json.dumps(x["obj"], sort_keys=True) for x in reps}) == 1
    row("POST /taste", "x3 same query", reps[-1], f"identical={'yes' if same else 'NO'} ms={[x['ms'] for x in reps]}")

    if a.write_ok:
        r = call(base, "POST", "/eat", body={"text": "The scratch fish ate test line 127 on 2026-12-31.", "source": "fish-eval"})
        row("POST /eat", "one line with numbers", r)
        r = call(base, "POST", "/eat", body={"text": "", "source": "fish-eval"})
        row("POST /eat", "empty", r)
        r = call(base, "POST", "/eat", body={"source": "fish-eval"})
        row("POST /eat", "no text field", r)
        r = call(base, "POST", "/eat", raw=b"not json")
        row("POST /eat", "malformed", r)
        r = call(base, "POST", "/taste", body={"text": "scratch fish test line", "top": 3, "format": "json"})
        row("POST /taste", "finds what it just ate", r, shape(r["obj"])[0])
        r = call(base, "POST", "/taste", body={"text": "127", "top": 3, "format": "json"})
        row("POST /taste", "finds it by its number", r, shape(r["obj"])[0])
        r = call(base, "POST", "/speakers", body={"names": {}})
        row("POST /speakers", "empty names", r)
        r = call(base, "POST", "/msg", body={"from": "a", "to": "b", "text": "hello"})
        row("POST /msg", "a to b", r)
        r = call(base, "GET", "/inbox/b")
        row("GET /inbox/b", "after msg", r, shape(r["obj"])[0])
        r = call(base, "POST", "/msg/read", body={"mind_id": "b", "ids": []})
        row("POST /msg/read", "empty ids", r)
        r = call(base, "POST", "/crystals", body={})
        row("POST /crystals", "empty body", r)

    if a.questions:
        print()
        print("| question | should hold | results | rank of right record | band | verdict |")
        print("|---|---|---|---|---|---|")
        for line in open(a.questions, encoding="utf-8"):
            if not line.strip():
                continue
            q = json.loads(line)
            r = call(base, "POST", "/taste", body={"text": q["q"], "top": 10, "no_heat": True, "format": "json"})
            ts = texts_of(r["obj"])
            n, band = shape(r["obj"])
            exp = q.get("expect")
            rank = next((i + 1 for i, t in enumerate(ts) if exp and exp.lower() in t.lower()), None)
            if exp:
                verdict = "PASS" if rank and rank <= 2 else ("weak" if rank else "MISS")
            else:
                verdict = "PASS" if (not ts or "ground" not in band.lower() or "un" in band.lower()) else "FALSE YES"
                if ts and verdict == "PASS":
                    verdict = "returned rows, band not grounded"
            print(f"| {q['id']} | {'yes' if exp else 'no'} | {len(ts)} | {rank or '-'} | {band} | {verdict} |")


if __name__ == "__main__":
    sys.exit(main())
