#!/usr/bin/env python3
"""blind_run.py — put another mind's questions to a served fish and print what came back.

Rule 3 of the README: the questions are written by another mind and the pass condition is
fixed before the run. This script holds NO question and prints NO tally of its own; it reads
a private file (id|held-or-not|question per line) that never goes on this public branch, and
writes the full answers to a private file a second mind reads (rule 4).

Read-only: POST /taste with format=json and no_heat=true. It never calls /eat.
USE: blind_run.py QUESTIONS_FILE OUT_FILE [--url http://localhost:8901] [--skip-after ISO_TIME]
--skip-after drops any returned row stamped after that time, so the letters that carry the
questions cannot answer themselves; every dropped row is counted and printed, never hidden.
"""
import argparse, json, sys, urllib.request

def taste(url, text, top):
    req = urllib.request.Request(url + "/taste", method="POST",
        data=json.dumps({"text": text, "top": top, "format": "json", "no_heat": True}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("questions"); ap.add_argument("out")
    ap.add_argument("--url", default="http://localhost:8901")
    ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--skip-after", default=None)
    a = ap.parse_args()
    health = json.loads(urllib.request.urlopen(a.url + "/health", timeout=30).read())
    with open(a.out, "w") as out:
        print(f"served fish: crystals={health.get('crystals')} engine={health.get('engine')}", file=out)
        for line in open(a.questions):
            line = line.strip()
            if not line: continue
            qid, kind, q = line.split("|", 2)
            try:
                r = taste(a.url, q, a.top)
            except Exception as e:
                print(f"\n## {qid} [{kind}] TASTE FAILED: {type(e).__name__}: {e}", file=out); continue
            v = r.get("grounding") or r.get("verdict") or {}
            band = v.get("band") if isinstance(v, dict) else v
            rows = r.get("matches") or []
            kept, dropped = [], 0
            for m in rows:
                ts = str(m.get("ts") or m.get("timestamp") or m.get("created") or "")
                if a.skip_after and ts and ts > a.skip_after: dropped += 1; continue
                kept.append(m)
            print(f"\n## {qid} [{kind}] {q}", file=out)
            print(f"band={band} match_count={r.get('match_count')} keywords={r.get('query_keywords')} "
                  f"rows={len(rows)} dropped_as_too_new={dropped} keys={sorted(r.keys())}", file=out)
            for i, m in enumerate(kept[:5], 1):
                print(f"  {i}. score={m.get('score')} src={m.get('source')} ts={m.get('ts') or m.get('timestamp')}\n"
                      f"     {str(m.get('text') or m.get('preview') or m)[:260]!r}", file=out)
            print(f"{qid} done: band={band} rows={len(rows)} dropped={dropped}")
    print(f"full answers written to {a.out} — private, for a second mind to read")

if __name__ == "__main__":
    sys.exit(main())
