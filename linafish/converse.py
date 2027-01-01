"""
LiNafish Converse — Two fish, one conversation.

Crystal exchange IS the conversation. No MQTT, no bridge, no dedup.
The coupling between crystals from different minds IS the relationship.

Three access levels:
  local (default) — 127.0.0.1, no auth
  lan             — 0.0.0.0, auth optional
  wan             — 0.0.0.0, auth required

Usage:
    linafish converse --mind anchor --port 8901
    linafish converse --mind anchor --port 8901 --bind lan
    linafish converse --mind anchor --port 8901 --bind wan --token secret

Then from another fish:
    linafish converse --mind scott --port 8902
    # Pull crystals from anchor: GET localhost:8901/crystals
    # Push crystals to anchor:   POST localhost:8901/crystals

s93, 2026-04-11. The mesh grows another synapse.
"""

import json
import os
import signal
import socket
import sys
import threading
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse, parse_qs

from .engine import FishEngine
from .http_server import (
    _messages_file,
    _gen_msg_id,
    _load_messages,
    _save_messages,
    _append_message,
    _MESSAGES_LOCK,
    _maintenance_loop,
)


BIND_MAP = {
    "local": "127.0.0.1",
    "localhost": "127.0.0.1",
    "lan": "0.0.0.0",
    "wan": "0.0.0.0",
}


class ConverseHandler(BaseHTTPRequestHandler):
    """HTTP handler for crystal exchange between minds."""

    engine: FishEngine = None
    mind_name: str = "unknown"
    auth_token: str = None  # None = no auth required
    # Episodic recall (Cal SPEC_v0.2 §8-§9). /recall_episodic is always
    # available; /moment/<episode_id> returns UNTRUNCATED episode source —
    # the highest-fidelity content surface in linafish — and is DEFAULT OFF.
    # A fish opts in (serve_converse(expose_full_sources=True) or env
    # LINAFISH_EXPOSE_FULL_SOURCES=1) to enable it at all; even then, ACL /
    # tailnet gating per the federation pattern is the recommended deploy.
    expose_full_sources: bool = False

    def _check_auth(self) -> bool:
        """Check auth token if configured. Returns True if OK."""
        if not self.auth_token:
            return True
        header = self.headers.get("Authorization", "")
        if header == f"Bearer {self.auth_token}":
            return True
        self._respond(401, json.dumps({"error": "unauthorized"}), "application/json")
        return False

    def _from_this_machine(self) -> bool:
        """Is the caller on loopback? A proxy or an ssh forward on this machine looks local too: use a token there."""
        import ipaddress
        ip = ipaddress.ip_address(self.client_address[0].split("%")[0])
        return (getattr(ip, "ipv4_mapped", None) or ip).is_loopback

    def do_GET(self):
        if not self._check_auth():
            return

        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)

        if parsed.path == "/":
            self._respond(200, json.dumps({
                "service": "linafish-converse",
                "mind": self.mind_name,
                "fish": self.engine.name,
                "crystals": len(self.engine.crystals),
                "formations": len(self.engine.formations),
                "endpoints": [
                    "GET  /crystals?since=ISO&mind=NAME  — pull crystals",
                    "POST /crystals  — push crystals",
                    "GET  /minds  — list source minds",
                    "GET  /pfc  — formations",
                    "GET  /health  — stats",
                    "GET  /emerge  — emergence metrics (ν, μ, ρ, Ψ, phase)",
                    "GET  /growth  — R(n) curve, coupling density, dimension entropy",
                    "GET  /inbox/<mind_id>  — unread DMs for a mind",
                    "POST /eat  — feed text",
                    "POST /taste  — semantic search",
                    "POST /recall_episodic  — moment-with-context retrieval",
                    "POST /re-eat  — run a maintenance cycle now (it also runs on a schedule)",
                    "GET  /moment/<episode_id>  — full episode source (opt-in)",
                    "POST /msg  — federation DM send",
                    "POST /msg/read  — mark read",
                ],
                "expose_full_sources": self.expose_full_sources,
            }, indent=2), "application/json")

        elif parsed.path == "/crystals":
            since = params.get("since", [None])[0]
            mind_filter = params.get("mind", [None])[0]
            crystals = self._get_crystals(since=since, mind=mind_filter)
            self._respond(200, json.dumps(crystals, default=str), "application/json")

        elif parsed.path == "/minds":
            minds = set()
            for c in self.engine.crystals:
                sm = getattr(c, "source_mind", None)
                if sm:
                    minds.add(sm)
                    continue
                src = c.source or ""
                if ":" in src:
                    minds.add(src.split(":")[0])
                else:
                    minds.add(self.mind_name)
            self._respond(200, json.dumps({
                "minds": sorted(minds),
                "total_crystals": len(self.engine.crystals),
            }, indent=2), "application/json")

        elif parsed.path == "/pfc":
            self._respond(200, self.engine.pfc())

        elif parsed.path == "/health":
            self._respond(200, self.engine.health(), "application/json")

        elif parsed.path == "/emerge":
            result = self.engine._check_emergence()
            if result is None:
                self._respond(200, json.dumps({
                    "signal": False,
                    "reason": "no cognitive-op data or no formations",
                }), "application/json")
            else:
                self._respond(200, json.dumps(result, indent=2), "application/json")

        elif parsed.path == "/growth":
            tracker = getattr(self.engine, "tracker", None)
            if tracker is None or not tracker.snapshots:
                self._respond(
                    200,
                    "No growth data yet. POST /re-eat to run a maintenance cycle first.",
                )
            else:
                self._respond(200, tracker.growth_summary())

        elif parsed.path.startswith("/inbox/"):
            self._handle_inbox(parsed)

        elif parsed.path.startswith("/moment/"):
            self._handle_moment(parsed)

        else:
            self._respond(404, "Not found")

    def do_POST(self):
        if not self._check_auth():
            return

        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length)) if length else {}
        except (json.JSONDecodeError, ValueError):
            self._respond(400, json.dumps({"error": "invalid JSON"}), "application/json")
            return

        parsed = urlparse(self.path)

        if parsed.path == "/crystals":
            # Accept crystals from another mind
            crystals = body if isinstance(body, list) else [body]
            eaten = 0
            dropped = 0
            for c in crystals:
                text = c.get("text", "")
                source_mind = c.get("source_mind", c.get("from", "unknown"))
                source = c.get("source", "converse")
                if text and len(text.strip()) > 10:
                    r = self.engine.eat(text, source=source, source_mind=source_mind,
                                        speaker=c.get("speaker"),
                                        episode_id=c.get("episode_id"), episode_seq=c.get("episode_seq"),
                                        episode_kind=c.get("episode_kind"))
                    eaten += 1
                    dropped += r.get("chars_dropped", 0)
            self._respond(200, json.dumps({
                "accepted": eaten,
                "total_crystals": len(self.engine.crystals),
                "formations": len(self.engine.formations),
                **({"chars_dropped": dropped} if dropped else {}),
            }), "application/json")

        elif parsed.path == "/eat":
            text = body.get("text", "")
            source = body.get("source", "session")
            source_mind = body.get("source_mind", self.mind_name)
            if not text:
                self._respond(400, json.dumps({"error": "missing text"}), "application/json")
                return
            # source_mind is a REAL field now (2026-08-22) — the old
            # f"{mind}:{source}" prefix double-stamped ("anchor:anchor:…")
            # and poisoned the legacy read-path decode. Source stays as the
            # caller sent it.
            result = self.engine.eat(
                text, source=source, source_mind=source_mind,
                chain_id=body.get("chain_id"),
                chain_seq=body.get("chain_seq"),
                chain_created_at=body.get("chain_created_at"),
                chain_prev_hash=body.get("chain_prev_hash"),
                episode_id=body.get("episode_id"),
                episode_seq=body.get("episode_seq"),
                episode_kind=body.get("episode_kind"),
                speaker=body.get("speaker"),    # never defaulted: the mind that serves is not who spoke
                # engine.eat's own opt-out, for a caller depositing on purpose: a transcript keeps
                # an answer that repeats the question. Only a literal false turns the gate off.
                admit=body.get("admit") is not False,
            )
            self._respond(200, json.dumps(result), "application/json")

        elif parsed.path == "/taste":
            text = body.get("text", "")
            top = body.get("top", 5)
            fmt = body.get("format", "text")
            if not text:
                self._respond(400, json.dumps({"error": "missing text"}), "application/json")
                return
            if fmt == "json":
                self._respond(
                    200,
                    json.dumps(self.engine.taste_dict(
                        text, top=top, no_heat=body.get("no_heat"))),
                    "application/json",
                )
            else:
                self._respond(200, self.engine.taste(
                    text, top=top, no_heat=body.get("no_heat")))

        elif parsed.path == "/speakers":
            # {"names": {crystal id: speaker}, "overwrite": false} (linafish#127). A served fish
            # has one writer, so naming what it holds has to come through here.
            # Filling in a missing name is open to whoever may eat. Changing one needs the token, or this machine.
            if body.get("overwrite") and not (self.auth_token or self._from_this_machine()):
                self._respond(403, json.dumps({"error": "overwrite needs a token (--token), or a caller on this machine"}), "application/json")
                return
            names = body.get("names")
            if not isinstance(names, dict) or not names:
                self._respond(400, json.dumps({"error": "names must be {crystal id: speaker}"}), "application/json")
                return
            try:
                result = self.engine.name_speakers(names, overwrite=body.get("overwrite") is True)
            except (ValueError, RuntimeError) as exc:
                self._respond(400, json.dumps({"error": str(exc)}), "application/json")
                return
            self._respond(200, json.dumps(result), "application/json")

        elif parsed.path == "/re-eat":
            # Same cycle the background thread runs, on demand. GET /growth's
            # empty answer has always sent people here; until #159 it was a 404.
            self._respond(200, json.dumps(self.engine.maintain(), indent=2),
                          "application/json")

        elif parsed.path == "/recall_episodic":
            self._handle_recall_episodic(body)

        elif parsed.path == "/msg":
            self._handle_msg_send(body)

        elif parsed.path == "/msg/read":
            self._handle_msg_read(body)

        else:
            self._respond(404, "Not found")

    # --- Episodic recall endpoints (Cal SPEC_v0.2 §8) -------------------------

    def _handle_recall_episodic(self, body: dict):
        """POST /recall_episodic — moment-with-context retrieval.

        Body: {text, k=5, max_before=5, max_after=5, include_source=false}.
        include_source returns a bounded source_excerpt assembled from the
        matched window's crystals; it is NOT the full untruncated episode
        (that is /moment, opt-in). Even so, if the fish has not opted into
        source exposure, include_source is forced false here too.
        """
        text = body.get("text", "")
        if not text:
            self._respond(400, json.dumps({"error": "missing text"}),
                          "application/json")
            return
        k = body.get("k", 5)
        max_before = body.get("max_before", 5)
        max_after = body.get("max_after", 5)
        include_source = bool(body.get("include_source", False)) and self.expose_full_sources

        moments = self.engine.recall_episodic(
            text, k=k, max_before=max_before, max_after=max_after,
            include_source=include_source,
        )
        self._respond(200, json.dumps({
            "query": text,
            "moments": [m.to_dict() for m in moments],
        }, default=str), "application/json")

    def _handle_moment(self, parsed):
        """GET /moment/<episode_id> — HIGHEST-FIDELITY CONTENT SURFACE.

        Returns an episode's source assembled from its crystals. Highest
        fidelity available, NOT guaranteed complete: crystals over
        MAX_CRYSTAL_TEXT were cut at ingest and there is no sources store to
        fall back to (issue #45). The response says so — check
        ``metadata.complete`` and ``metadata.fidelity_warning`` before
        treating the body as the whole document. DEFAULT OFF: a
        fish must opt in via expose_full_sources (serve_converse arg or
        LINAFISH_EXPOSE_FULL_SOURCES). When off, returns 403. Misconfigured
        ACL on this endpoint is the worst-case leak in linafish — see
        docs/privacy.md.
        """
        if not self.expose_full_sources:
            self._respond(403, json.dumps({
                "error": "full-source exposure disabled",
                "detail": "Set expose_full_sources (serve_converse) or "
                          "LINAFISH_EXPOSE_FULL_SOURCES=1 to enable /moment.",
            }), "application/json")
            return

        episode_id = parsed.path[len("/moment/"):]
        if not episode_id:
            self._respond(400, json.dumps({"error": "missing episode_id"}),
                          "application/json")
            return

        source = self.engine.get_episode_source(episode_id)
        if source is None:
            self._respond(404, json.dumps({
                "error": "episode not found", "episode_id": episode_id,
            }), "application/json")
            return
        self._respond(200, json.dumps(source.to_dict(), default=str),
                      "application/json")

    # --- Federation DM endpoints (port from FishHandler) ----------------------

    def _handle_inbox(self, parsed):
        """GET /inbox/<mind_id>?limit=20&since=ts — unread messages for a mind."""
        mind_id = parsed.path[len("/inbox/"):]
        if not mind_id:
            self._respond(400, json.dumps({"error": "missing mind_id"}),
                          "application/json")
            return

        qs = parse_qs(parsed.query)
        try:
            limit = int(qs.get("limit", ["20"])[0])
        except (ValueError, IndexError):
            limit = 20
        since = qs.get("since", [None])[0]

        msgs_path = _messages_file(self.engine)
        msgs = _load_messages(msgs_path)
        filtered = [m for m in msgs
                    if m.get("to") == mind_id and not m.get("read", False)]
        if since:
            filtered = [m for m in filtered if m.get("ts", "") > since]
        filtered.sort(key=lambda m: m.get("ts", ""), reverse=True)
        filtered = filtered[:limit]

        self._respond(
            200,
            json.dumps({"messages": filtered, "count": len(filtered)}),
            "application/json",
        )

    def _handle_msg_send(self, body: dict):
        """POST /msg — send a DM, also crystallize via fish.eat()."""
        sender = body.get("from", "")
        recipient = body.get("to", "")
        text = body.get("text", "")
        protocol = body.get("protocol", "fish-dm")

        if not sender or not recipient or not text:
            self._respond(
                400,
                json.dumps({"error": "from, to, and text are required"}),
                "application/json",
            )
            return

        ts = datetime.now(timezone.utc).isoformat()
        msg_id = _gen_msg_id()

        crystallized = False
        try:
            result = self.engine.eat(text, source=f"dm:{sender}->{recipient}")
            crystallized = result.get("crystals_added", 0) > 0
        except Exception as e:
            print(f"DM crystallize error: {e}", flush=True)

        msg = {
            "id": msg_id,
            "ts": ts,
            "from": sender,
            "to": recipient,
            "text": text,
            "protocol": protocol,
            "read": False,
            "crystallized": crystallized,
        }

        _append_message(_messages_file(self.engine), msg)

        self._respond(
            200,
            json.dumps({"status": "sent", "ts": ts, "id": msg_id}),
            "application/json",
        )

    def _handle_msg_read(self, body: dict):
        """POST /msg/read — mark messages as read for a mind."""
        mind_id = body.get("mind_id", "")
        ids = body.get("ids", [])

        if not mind_id or not ids:
            self._respond(
                400,
                json.dumps({"error": "mind_id and ids are required"}),
                "application/json",
            )
            return

        ids_set = set(ids)
        msgs_path = _messages_file(self.engine)

        with _MESSAGES_LOCK:
            msgs = _load_messages(msgs_path)
            marked = 0
            for m in msgs:
                if (m.get("id") in ids_set
                        and m.get("to") == mind_id
                        and not m.get("read", False)):
                    m["read"] = True
                    marked += 1
            if marked > 0:
                _save_messages(msgs_path, msgs)

        self._respond(200, json.dumps({"marked": marked}), "application/json")

    def _get_crystals(self, since: str = None, mind: str = None) -> list:
        """Return crystals, optionally filtered by time and source mind."""
        results = []
        for c in self.engine.crystals:
            # Filter by time (ISO string comparison — works for ISO 8601 format)
            if since:
                try:
                    crystal_time = c.ts or ""
                    # Normalize both to comparable ISO strings
                    since_clean = since.replace("Z", "+00:00")
                    ts_clean = crystal_time.replace("Z", "+00:00") if crystal_time else ""
                    if ts_clean and ts_clean < since_clean:
                        continue
                except (TypeError, ValueError):
                    pass

            # Filter by mind
            if mind:
                src = c.source or ""
                crystal_mind = getattr(c, "source_mind", None) or (
                    src.split(":")[0] if ":" in src else self.mind_name)
                if crystal_mind != mind:
                    continue

            results.append({
                "id": c.id,
                "text": c.text,
                "source": c.source,
                "source_mind": getattr(c, "source_mind", None) or (
                    (c.source or "").split(":")[0] if ":" in (c.source or "") else self.mind_name),
                "ts": c.ts,
                "keywords": c.keywords[:5] if c.keywords else [],
                # absent travels as absent: no key, so the next fish cannot store a guess
                **({"speaker": c.speaker} if getattr(c, "speaker", None) else {}),
                # which turn it belongs to and its place in it: without these a pair is two strangers in the next fish
                **{k: getattr(c, k) for k in ("episode_id", "episode_seq", "episode_kind")
                   if getattr(c, k, None) is not None},
            })

        return results

    def _respond(self, code: int, body: str, content_type: str = "text/plain; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.end_headers()
        # A client with a low HTTP_TIMEOUT can abort the TCP connection
        # before the server finishes clustering + writing the response.
        # Unhandled, BaseHTTPServer treats it as fatal and the whole
        # daemon shuts down. Wrap the response write so client disconnects
        # log and return instead of taking the daemon out. The request
        # still landed on the server side.
        try:
            self.wfile.write(body.encode("utf-8"))
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError) as e:
            # Client dropped mid-response. The feed/taste already happened
            # server-side; only the reply got lost. Log quietly and return.
            try:
                import sys as _sys
                print(f"[converse] client dropped during response: {type(e).__name__}", file=_sys.stderr)
            except Exception:
                pass
            return

    def do_OPTIONS(self):
        """CORS preflight."""
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.end_headers()

    def log_message(self, format, *args):
        pass  # Quiet — use --verbose flag if debugging needed


def serve_converse(
    name: str = "linafish",
    state_dir: Optional[Path] = None,
    port: int = 8901,
    bind: str = "local",
    mind: str = None,
    token: str = None,
    expose_full_sources: Optional[bool] = None,
    dedupe: bool = False,
    save_state_every_n_eats: int = 200,
    flush_interval_secs: float = 30.0,
    re_eat_interval_hours: float = 6.0,
):
    """Start the converse server.

    dedupe=True makes /eat refuse a byte-exact repeat of a text the fish already
    holds (engine ``dedupe`` — the flag every direct FishEngine caller already
    had, and the served path never exposed). The response says so:
    ``{"crystals_added": 0, "reason": "duplicate"}``. 2026-09-19: a feeder killed
    at the hour re-sent the same 491 chunks fourteen times; the served me-fish
    took 2,175 exact copies because nothing on this path could say no.

    re_eat_interval_hours: how often the background thread runs
    engine.maintain() (assessment, gardener, growth record), as serve_http has
    done since #48. 0 turns it off. A cycle holds the eat lock while it runs.

    expose_full_sources gates the /moment/<episode_id> endpoint (untruncated
    episode source — the highest-fidelity content surface). Default OFF.
    None falls back to the LINAFISH_EXPOSE_FULL_SOURCES env var ("1"/"true"
    enables); pass True/False to override explicitly. Even when enabled,
    deploy behind ACL / tailnet gating per docs/privacy.md.
    """
    host = BIND_MAP.get(bind, bind)

    if expose_full_sources is None:
        expose_full_sources = os.environ.get(
            "LINAFISH_EXPOSE_FULL_SOURCES", "").strip().lower() in ("1", "true", "yes")

    if bind == "wan" and not token:
        print("Error: WAN access requires --token for authentication.", file=sys.stderr)
        print("  linafish converse --bind wan --token YOUR_SECRET", file=sys.stderr)
        sys.exit(1)

    # 1.6.0 cold-eye hardening: /moment serves untruncated episode source when
    # expose_full_sources is on. On any non-local bind without a token that is
    # unauthenticated access to full source text for anyone who can reach the
    # port. Refuse to start in that combination — the mitigation must be in
    # code, not only in deploy-time ACL discipline.
    if expose_full_sources and bind != "local" and not token:
        print("Error: expose_full_sources on a non-local bind requires --token.",
              file=sys.stderr)
        print("  /moment would serve untruncated source unauthenticated. Either "
              "drop LINAFISH_EXPOSE_FULL_SOURCES, use --bind local, or set --token.",
              file=sys.stderr)
        sys.exit(1)

    if mind is None:
        mind = socket.gethostname()

    # Converse /eat path uses periodic commit (every 100 eats) — same shape
    # as http_server.py. Per-eat autocommit wedged the single-threaded
    # request loop (25-30s on a large fish at ~12K crystals). N=100 keeps
    # state-dir git history advancing for rollback (codex round-1 finding
    # 2026-05-02: pure git_autocommit=False stranded daemon history because
    # daemons never call session_end). SIGTERM/SIGINT handler flushes
    # uncommitted eats on graceful shutdown.
    #
    # Eat-latency fix, ported from http_server.py (runbook
    # fish_engine_eat_latency_root_fix_2026-06-20). That fix gated the O(N)
    # full _save_state behind save_state_every_n_eats and drove it off the
    # request path — but only serve_http got it. Converse kept the engine
    # default of 1, so EVERY /eat re-serialized the whole corpus into fish.md:
    # measured 2026-10-04 on a 21K-crystal me-fish, 13.1s and 14.6s per /eat,
    # with fish.md rewritten 1s after each crystal append. Crystals stay durable
    # per-eat in the append-only JSONL; only the derived fish.md is batched.
    engine = FishEngine(state_dir=state_dir, name=name, commit_every_n_eats=100,
                        dedupe=dedupe,
                        save_state_every_n_eats=save_state_every_n_eats)

    _stop_flush = threading.Event()

    def _flush_on_shutdown(signum, frame):
        # Saves any eats the batching gate deferred, commits a final rollback
        # point and exits; safe while a save is running on any thread.
        _stop_flush.set()
        engine.finish_shutdown(f"converse daemon shutdown (signal {signum})")
    signal.signal(signal.SIGTERM, _flush_on_shutdown)
    signal.signal(signal.SIGINT, _flush_on_shutdown)

    ConverseHandler.engine = engine
    engine.warm_index()                  # quotes found at any size of fish (#141); on its own thread
    ConverseHandler.mind_name = mind
    ConverseHandler.auth_token = token
    ConverseHandler.expose_full_sources = expose_full_sources

    # Drive the batched full save off the request path, same shape as
    # serve_http: fish.md never lags more than flush_interval_secs. A missed
    # tick only delays the fish.md refresh — never data (JSONL is per-eat).
    if flush_interval_secs > 0:
        def _flush_loop():
            while not _stop_flush.wait(flush_interval_secs):
                if getattr(engine, "_shutdown_pending", False) or \
                        getattr(engine, "_save_in_progress", False):
                    continue
                try:
                    engine.flush()
                except Exception as e:
                    print(f"[flush] error: {e}", file=sys.stderr, flush=True)
        threading.Thread(target=_flush_loop, name="linafish-flush",
                         daemon=True).start()

    server = ThreadingHTTPServer((host, port), ConverseHandler)

    # Scheduled upkeep (#159): the #48 fix reached serve_http only, so a fish
    # served here never ran it. Started after the bind and as a daemon thread,
    # so a busy port cannot leave a process behind that only does upkeep.
    if re_eat_interval_hours > 0:
        threading.Thread(target=_maintenance_loop,
                         args=(engine, _stop_flush, re_eat_interval_hours),
                         name="linafish-maintenance", daemon=True).start()

    print(f"  LiNafish Converse", file=sys.stderr)
    print(f"  Mind: {mind}", file=sys.stderr)
    print(f"  Fish: {engine.name} ({len(engine.crystals)} crystals)", file=sys.stderr)
    print(f"  Flush: every {flush_interval_secs:.0f}s "
          f"(batched fish.md save, gate={save_state_every_n_eats} eats)", file=sys.stderr)
    print("  Maintenance: " + (f"every {re_eat_interval_hours:.1f}h"
                               if re_eat_interval_hours > 0 else "off"), file=sys.stderr)
    print(f"  Dedupe: {'on — /eat refuses an exact repeat' if dedupe else 'off'}", file=sys.stderr)
    print(f"  Listening: http://{host}:{port}", file=sys.stderr)
    print(f"  Access: {bind}" + (f" (token required)" if token else ""), file=sys.stderr)
    print(f"  Press Ctrl+C to stop.", file=sys.stderr)
    print(file=sys.stderr)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        _stop_flush.set()
        print(f"\n  Converse stopped. {len(engine.crystals)} crystals.", file=sys.stderr)
