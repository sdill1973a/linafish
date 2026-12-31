#!/usr/bin/env python3
"""Drive `linafish serve` over stdio with raw JSON-RPC. Prints tallies only."""
import json, subprocess, sys, time, select, os
state, name = sys.argv[1], sys.argv[2]
L = os.path.expanduser("~/.local/bin/linafish")
p = subprocess.Popen([L, "serve", "--state-dir", state, "-n", name], stdin=subprocess.PIPE,
                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=sys.argv[3])
nonjson = 0
def send(obj):
    p.stdin.write((json.dumps(obj) + "\n").encode()); p.stdin.flush()
def recv(want_id, timeout=60):
    global nonjson
    t0 = time.time()
    while time.time() - t0 < timeout:
        r, _, _ = select.select([p.stdout], [], [], 0.5)
        if not r:
            if p.poll() is not None: return "DEAD", None
            continue
        line = p.stdout.readline()
        if not line: return "EOF", None
        try: o = json.loads(line)
        except Exception:
            nonjson += 1; continue
        if o.get("id") == want_id: return "ok", o
    return "TIMEOUT", None
_id = 0
def rpc(method, params=None, timeout=60):
    global _id; _id += 1
    m = {"jsonrpc": "2.0", "id": _id, "method": method}
    if params is not None: m["params"] = params
    t0 = time.time(); send(m); st, o = recv(_id, timeout)
    return st, o, int((time.time() - t0) * 1000)
def row(case, st, o, ms, extra=""):
    kind = st
    size = 0
    if o is not None:
        size = len(json.dumps(o))
        if "error" in o: kind = f"rpc-error {o['error'].get('code')}"
        else:
            res = o.get("result", {})
            kind = "result" + (" isError" if isinstance(res, dict) and res.get("isError") else "")
    print(f"| {case} | {kind} | {ms} | {size} | {extra} |")
    return o
st, o, ms = rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "probe", "version": "0"}})
info = (o or {}).get("result", {})
row("initialize", st, o, ms, f"proto={info.get('protocolVersion')} serverInfo={json.dumps(info.get('serverInfo'))}")
send({"jsonrpc": "2.0", "method": "notifications/initialized"})
st, o, ms = rpc("tools/list")
tools = (o or {}).get("result", {}).get("tools", [])
row("tools/list", st, o, ms, f"{len(tools)} tools")
for t in tools:
    props = t.get("inputSchema", {}).get("properties", {})
    print(f"|   tool {t['name']} | args: {', '.join(f'{k}:{v.get(chr(116)+chr(121)+chr(112)+chr(101))}' for k, v in props.items())} | required: {t.get('inputSchema', {}).get('required')} | | |")
for m in ("resources/list", "prompts/list", "ping", "no/such/method"):
    st, o, ms = rpc(m); row(m, st, o, ms)
json.dump(tools, open(sys.argv[4], "w"))
def text_of(o):
    try: return "".join(c.get("text", "") for c in o["result"]["content"])
    except Exception: return ""
def call(case, name, args, timeout=90, show=None):
    st, o, ms = rpc("tools/call", {"name": name, "arguments": args}, timeout)
    t = text_of(o) if o else ""
    extra = f"text {len(t)} chars"
    if show: extra += " · " + show(t)
    row(case, st, o, ms, extra)
    return t
cases = json.load(open(sys.argv[5])) if len(sys.argv) > 5 else []
for c in cases:  # "text_repeat": [unit, n] stands for unit * n, so the cases file stays small
    if "text_repeat" in c["args"]:
        u, n = c["args"].pop("text_repeat"); c["args"]["text"] = u * n
for c in cases:
    needle = c.get("expect")
    absent = c.get("absent")
    def show(t, needle=needle, absent=absent):
        out = []
        if needle is not None: out.append("expect found" if needle.lower() in t.lower() else "EXPECT MISSING")
        if absent: out.append("first 60: " + repr(t[:60]) if c.get("peek") else f"lines={t.count(chr(10))+1}")
        return " ".join(out)
    call(c["case"], c["tool"], c["args"], show=show)
    if p.poll() is not None:
        print(f"| SERVER DIED after {c['case']} | rc={p.returncode} | | | |"); break
# stdin close -> exit?
if p.poll() is None:
    p.stdin.close(); t0 = time.time()
    try: p.wait(15); print(f"| stdin closed | exited rc={p.returncode} | {int((time.time()-t0)*1000)} | | |")
    except subprocess.TimeoutExpired:
        print("| stdin closed | STILL RUNNING after 15 s (killed by PID) | | | |"); p.kill()
err = p.stderr.read().decode(errors="replace")
print(f"non-JSON stdout lines: {nonjson} · stderr bytes: {len(err)} · tracebacks in stderr: {err.count('Traceback')}")
open(sys.argv[4] + ".stderr", "w").write(err)
