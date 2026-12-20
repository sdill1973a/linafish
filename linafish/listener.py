"""
LiNafish Listener — Ambient cognition.

The fish sits in the stream. What couples stays. What doesn't washes past.

Sources:
  mqtt://host:port/topic — subscribe to MQTT broker
  folder:/path            — watch directory for changes
  stdin                   — pipe text in

All sources feed FishEngine.eat(). Crystals are durable per eat (the JSONL
append); the git commit is a per-session rollback point taken once when the
stream ends — including in --school mode, where every fed fish gets one.
Formation changes printed to stdout.
"""

import hashlib
import json
import os
import signal
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Optional


class FishListener:
    """Unified listener. Feeds any source through FishEngine or School."""

    def __init__(self, engine, min_length: int = 30, dedup_cap: int = 10000,
                 school=None, speaker: str = None):
        self.engine = engine
        self.school = school  # When set, feed through school instead of engine
        self.min_length = min_length
        self.speaker = speaker  # who is speaking on this stream, when the caller knows (linafish#125)
        self.running = False
        self._content_hashes = set()
        # The surprise gate lives in FishEngine.eat() (the resource, not this door), and the
        # engine's heartbeat guard runs there too. feed() ALSO runs is_heartbeat on purpose,
        # BEFORE its own length floor, so a pulse is refused visibly AS a pulse rather than
        # as "too short" — that double-check is deliberate; do not delete either half
        # (review #85, finding 5). This counter tallies refusals by reason.
        self._refused = {"heartbeat": 0, "habituated": 0, "retained": 0}
        self._dedup_cap = dedup_cap
        self._prev_formations = set()
        self._exchange_count = 0
        self._skipped_count = 0
        self._quiet_repeats = False
        self._landed = 0            # crystals written this session
        self._last_id = None        # the newest of them

        # Track formation names for change detection
        if self.engine.formations:
            self._prev_formations = {f.name for f in self.engine.formations}

        signal.signal(signal.SIGINT, self._shutdown)
        signal.signal(signal.SIGTERM, self._shutdown)

    def _shutdown(self, signum=None, frame=None):
        print(f"\nListener shutting down... ({self._exchange_count} exchanges)")
        self.running = False

    def _is_duplicate(self, text: str, speaker: str = None) -> bool:
        # The whole text: two long texts that open alike are not the same text (#54).
        key = text + (f"\x1f{speaker}" if speaker else "")
        h = hashlib.md5(key.encode("utf-8", errors="replace")).hexdigest()
        if h in self._content_hashes:
            return True
        self._content_hashes.add(h)
        if len(self._content_hashes) > self._dedup_cap:
            # Trim oldest (sets don't preserve order, so just clear half)
            self._content_hashes = set(list(self._content_hashes)[self._dedup_cap // 2:])
        return False

    def _extract_text(self, payload: str) -> str:
        """Extract text from raw payload (may be JSON envelope)."""
        try:
            data = json.loads(payload)
            if isinstance(data, dict):
                text = data.get("raw", data.get("text", data.get("body", payload)))
                if isinstance(text, dict):
                    text = text.get("text", json.dumps(text))
                return str(text)
        except (json.JSONDecodeError, TypeError):
            pass
        return payload

    def _extract_speaker(self, payload: str):
        """Only a field named ``speaker``. ``from`` is who relayed it, which is not the same thing."""
        try:
            data = json.loads(payload)
            return data.get("speaker") if isinstance(data, dict) else None
        except (json.JSONDecodeError, TypeError):
            return None

    def _check_formation_changes(self):
        """Print new or lost formations."""
        current = {f.name for f in self.engine.formations}
        new = current - self._prev_formations
        lost = self._prev_formations - current
        for name in new:
            print(f"  + New formation: {name}")
        for name in lost:
            print(f"  - Formation dissolved: {name}")
        self._prev_formations = current

    def _mqtt_message(self, topic: str, payload: str, retain: bool = False):
        """One MQTT delivery -> feed(), unless it is RETAINED state.

        A retained payload is the broker replaying the last value of a topic to a NEW
        subscription — state, not a thought. This listener subscribes on every (re)connect,
        so every reconnect re-receives every retained topic it feeds on; eaten naively, each
        replay lands as a distinct crystal. That loop took a peer node down repeatedly (THX, 2026-09-10:
        OOM -> restart -> resubscribe -> retained replay -> more crystals -> OOM; 80,673 ->
        130,757 crystals in 20 days). clean_session alone does not close it — a client that
        re-subscribes gets the retained set regardless. The retain flag is the honest signal.
        """
        if retain:
            self._refused["retained"] = self._refused.get("retained", 0) + 1
            print(f"  [mqtt {topic}] refused — retained state replay, not a message")
            return
        parts = topic.split("/")
        sender = parts[0] if len(parts) >= 1 else "unknown"
        channel = parts[1] if len(parts) >= 2 else "unknown"
        self.feed(payload, source=f"mqtt://{sender}/{channel}")

    def _feed_file(self, path, source: str):
        """Feed a file passage by passage, so a file that grew gives only what is new (#54)."""
        from .ingest import ingest_file, read_user_text
        passages = [c.text for c in ingest_file(path)] or [read_user_text(path)]
        if sum(map(len, passages)) < self.min_length:       # the floor judges the file, not each passage
            self._refused["too_short"] = self._refused.get("too_short", 0) + 1
            return
        before = self._skipped_count
        self._quiet_repeats = True          # a long file saved once more is one line, not one per passage
        try:
            for text in passages:
                self.feed(text, source=source, min_length=0)
        finally:
            self._quiet_repeats = False
        if self._skipped_count > before:
            print(f"  [{source}] {self._skipped_count - before} passages already held")

    def feed(self, text: str, source: str = "listen", speaker: str = None, min_length: int = None):
        """Feed one text through the engine (or school if set)."""
        from .crystallizer_v3 import clean_speaker
        speaker = clean_speaker(speaker or self._extract_speaker(text) or self.speaker)
        text = self._extract_text(text)
        from .habituation import is_heartbeat
        if is_heartbeat(text):          # before the length floor: a pulse is refused AS a pulse, visibly
            self._refused["heartbeat"] += 1
            print(f"  [{source}] refused — heartbeat/status ping")
            return
        if len(text) < (self.min_length if min_length is None else min_length):
            self._refused["too_short"] = self._refused.get("too_short", 0) + 1
            return
        if self._is_duplicate(text, speaker):
            # Audible here too. This is the listener's OWN in-process hash set,
            # one layer above the engine's — and it used to swallow repeats
            # silently, so a feeder resending the same message inside one
            # session logged nothing at all. Same silence, one layer up.
            self._skipped_count += 1
            if not self._quiet_repeats:
                print(f"  [{source}] skipped — already eaten this session")
            return

        self._exchange_count += 1

        if self.school:
            # School mode: feed all members
            result = self.school.eat(text, source=source, speaker=speaker)
            central_added = result.get("central", {}).get("crystals_added", 0)
            member_grabs = [
                name for name, mr in result.get("members", {}).items()
                if mr.get("crystals_added", 0) > 0
            ]
            if central_added > 0:
                self._note_landed(central_added, self.school.central)
                grab_str = f" [{', '.join(member_grabs)}]" if member_grabs else ""
                print(f"  [{source}] +{central_added}c{grab_str}")
                self._check_formation_changes()
            else:
                # School mode was entirely silent on a skip — reintroducing
                # the exact silence the audible-skip change exists to end.
                central = result.get("central", {})
                self._report_skip(source, central.get("reason"),
                                  central.get("total_crystals", 0), 0)
        else:
            # Single engine mode (original behavior)
            result = self.engine.eat(text, source=source, speaker=speaker)
            added = result.get("crystals_added", 0)
            total = result.get("total_crystals", 0)
            fcount = result.get("formations", 0)
            if added > 0:
                self._note_landed(added, self.engine)
                print(f"  [{source}] +{added}c (total: {total}c {fcount}f)")
                self._check_formation_changes()
            else:
                # A skip must be audible AND accurate. This used to print
                # "already eaten" for EVERY zero-crystal eat whenever dedupe
                # was on — including a SEALED fish, where the truth is the
                # opposite: nothing was eaten and nothing ever will be. A
                # scheduled feeder aimed at a sealed fish logged healthy
                # idempotent lines forever while discarding 100% of the
                # material. The engine now names its own reason; we report it.
                self._report_skip(source, result.get("reason"), total, fcount)


    # -------------------------------------------------------------------
    def _note_landed(self, added: int, fish_engine):
        self._landed += added
        crystals = getattr(getattr(fish_engine, "fish", None), "crystals", None)
        if crystals:
            self._last_id = crystals[-1].id

    def landed_summary(self) -> str:
        """What this session wrote, printed at the end of a stream (#86)."""
        if not self._landed:
            return "landed this session: nothing"
        return (f"landed this session: {self._landed} crystal{'s' if self._landed != 1 else ''}"
                + (f", last {self._last_id}" if self._last_id else ""))

    def refusal_summary(self) -> str:
        """What this session refused, by reason — printed at seal so the gate is visible."""
        r = dict(self._refused); r["duplicate"] = self._skipped_count
        return "refused this session: " + ", ".join(f"{v} {k}" for k, v in r.items())

    def _report_skip(self, source, reason, total, fcount):
        """Say what the ENGINE said, not what we assume it meant.

        Every zero-crystal eat used to be reported as "already eaten" when
        dedupe was on. Three different causes wore one sentence, and the
        dangerous one (a sealed fish) wore the reassuring one.
        """
        if reason != "duplicate":       # counted in _skipped_count below
            key = reason or "not reported"
            self._refused[key] = self._refused.get(key, 0) + 1
        wording = {
            "habituated": "habituated — predicted from this source's stream; counted, not written",
            "heartbeat": "refused — heartbeat/status ping",
            "ceiling": "REFUSED — fish is at its ceiling (LINAFISH_MAX_CRYSTALS)",
            "duplicate": "skipped — already eaten",
            "sealed": "NOT EATEN — fish is sealed (nothing will be ingested)",
            "too_short": "skipped — below the minimum length",
            "no_signal": "not crystallized — no signal in this text",
        }.get(reason, f"not eaten — {reason}" if reason else "not eaten — reason not reported")
        if reason == "duplicate":
            self._skipped_count += 1
            if self._quiet_repeats:
                return
        print(f"  [{source}] {wording} (total: {total}c {fcount}f)")

    # -------------------------------------------------------------------
    # SOURCE: MQTT
    # -------------------------------------------------------------------

    def listen_mqtt(self, broker: str, port: int = 1883, topics: str = "+/conv/+",
                    username: str = None, password: str = None):
        """Subscribe to MQTT and eat every message.

        Supports username/password authentication so brokers that require
        credentials (e.g. authenticated MQTT on a non-default port) can be
        subscribed to. Called with the parsed user:pass@ embedded in the
        mqtt:// URL from __main__.py.
        """
        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            print("MQTT source requires paho-mqtt: pip install paho-mqtt")
            raise SystemExit(1)

        # paho-mqtt 2.0 added a required `callback_api_version` arg to
        # mqtt.Client(...). Detect it and pass conditionally so this code
        # works on both 1.x and 2.x without a hard pin.
        _paho_kwargs = {}
        if hasattr(mqtt, "CallbackAPIVersion"):
            _paho_kwargs["callback_api_version"] = mqtt.CallbackAPIVersion.VERSION1

        def on_connect(client, userdata, flags, rc):
            if rc == 0:
                for topic in topics.split(","):
                    client.subscribe(topic.strip())
                    print(f"  Subscribed: {topic.strip()}")
            else:
                print(f"  MQTT connect failed: rc={rc}")

        def on_message(client, userdata, msg):
            self._mqtt_message(msg.topic,
                               msg.payload.decode("utf-8", errors="replace"),
                               retain=bool(getattr(msg, "retain", False)))

        client = mqtt.Client(
            client_id=f"linafish-{self.engine.name}",
            clean_session=True,
            **_paho_kwargs,
        )
        client.on_connect = on_connect
        client.on_message = on_message
        if username is not None:
            client.username_pw_set(username, password)

        auth_note = f" (auth: {username})" if username else ""
        print(f"Connecting to {broker}:{port}{auth_note}...")
        try:
            client.connect(broker, port, 60)
        except Exception as e:
            print(f"MQTT connection failed: {e}")
            return

        self.running = True
        print(f"Listening on MQTT. The fish sits in the stream.")
        print(f"Ctrl+C to stop.\n")

        client.loop_start()
        try:
            while self.running:
                time.sleep(1)
        finally:
            client.loop_stop()
            client.disconnect()

    # -------------------------------------------------------------------
    # SOURCE: FOLDER
    # -------------------------------------------------------------------

    def listen_folder(self, path: str, interval: int = 30):
        """Watch a directory. Eat new or changed files."""
        folder = Path(path).expanduser().resolve()
        if not folder.is_dir():
            print(f"Not a directory: {folder}")
            return

        SKIP_DIRS = {'.git', '__pycache__', 'node_modules', '.venv', 'venv', '.linafish'}
        EXTENSIONS = {'.txt', '.md', '.py', '.json', '.csv', '.log', '.rst', '.yaml', '.yml', '.toml'}

        # Track file modification times
        seen = {}
        for f in folder.rglob("*"):
            if f.is_file() and f.suffix in EXTENSIONS and not any(p in f.parts for p in SKIP_DIRS):
                seen[str(f)] = f.stat().st_mtime

        self.running = True
        print(f"Watching: {folder} (checking every {interval}s)")
        print(f"Tracking {len(seen)} files. The fish eats what changes.")
        print(f"Ctrl+C to stop.\n")

        while self.running:
            time.sleep(interval)
            if not self.running:
                break

            for f in folder.rglob("*"):
                if not f.is_file() or f.suffix not in EXTENSIONS:
                    continue
                if any(p in f.parts for p in SKIP_DIRS):
                    continue

                fstr = str(f)
                mtime = f.stat().st_mtime
                if fstr not in seen or mtime > seen[fstr]:
                    seen[fstr] = mtime
                    try:
                        self._feed_file(f, f"folder://{f.relative_to(folder)}")
                    except Exception as e:
                        print(f"  Error reading {f.name}: {e}")

    # -------------------------------------------------------------------
    # SOURCE: STDIN
    # -------------------------------------------------------------------

    def listen_stdin(self):
        """Read from stdin. Each line or paragraph is eaten."""
        self.running = True
        print("Reading from stdin. The fish eats what flows through.")
        print("Ctrl+D (or Ctrl+Z on Windows) to stop.\n")

        def _lines():
            # A pipe carries bytes in whatever encoding its writer chose; the
            # locale decode (cp1252 on Windows) mangled UTF-8 from bash, git
            # and most tools. Decode per line: UTF-8 first; cp1252 only when
            # the line holds no UTF-8 at all (not on any bad byte — see
            # ingest.decode_utf8_or_cp1252).
            from .ingest import decode_utf8_or_cp1252
            raw = getattr(sys.stdin, "buffer", None)
            if raw is None or sys.stdin.isatty():
                yield from sys.stdin
                return
            for b in raw:
                yield decode_utf8_or_cp1252(b).lstrip("﻿").replace("\r\n", "\n")

        buffer = []
        try:
            for line in _lines():
                if not self.running:
                    break
                line = line.rstrip("\n")
                if line:
                    buffer.append(line)
                else:
                    # Empty line = paragraph break, feed buffer
                    if buffer:
                        text = "\n".join(buffer)
                        self.feed(text, source="stdin")
                        buffer = []

            # Feed remaining buffer
            if buffer:
                text = "\n".join(buffer)
                self.feed(text, source="stdin")

        except (EOFError, KeyboardInterrupt):
            if buffer:
                text = "\n".join(buffer)
                self.feed(text, source="stdin")

        summary = f"Stdin closed. {self._exchange_count} exchanges."
        if self._skipped_count:
            summary += f" {self._skipped_count} skipped as already eaten."
        print(summary)
