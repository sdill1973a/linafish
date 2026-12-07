"""THE DESK — sources hold nothing, the desk holds the list, the reader gets a tap.

The heart surfaces what a mind *remembers*. The desk holds what is *waiting on it*: a fault, a message, a deadline.
Every source that used to print into the reader's context every turn puts a pointer here instead, and the reader
gets one short block: the urgent items by name, a count of the rest, and how to open the list. Nothing waiting, no block.

Rules this module enforces:

1. **CONSENT.** Only a source named in ``desk.toml`` can put an item. Anything else is refused, and the refusal is kept.
2. **POINTERS.** An item is a title and an address. The original stays where it is, and nothing here is ever eaten.
3. **SHOWN IS NOT CLOSED.** The tap is read-only. Only the reader closes an item, or the source says a condition ended.
   So a second session that sees the tap clears nothing.
4. **RULES ARE THE FLOOR.** Class comes from the register. A model may raise an item, never lower it, and only as far
   and as often as the source's register allows. The desk works with no model at all.
5. **IT MAY NOT FAIL QUIETLY.** The heart is fail-silent because a missed memory costs little. A missed fault does not.
   A configured desk that cannot be read says so on every tap.

Local by design: one SQLite file, no server, no network door. Config (``<state_dir>/desk.toml``)::

    [reader]
    name = "main"                   # whose closing counts as finished (helpers use other names)
    mentions = ["@myagent"]        # text that means "this is for me" -> now

    [source.backup]
    class = "look"                  # routine | look | now  (default routine)
    now = ["failed", "disk full"]   # regexes that raise it by rule
    expect_every_hours = 26         # `report` names it when it goes silent

    [source.radio]
    class = "routine"
    raise_to = "now"                # how far a model may raise it (default look)
    raises_per_day = 3              # model raises to now (default 3)
"""
from __future__ import annotations

import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Optional

try:  # 3.11+
    import tomllib as _toml
except ModuleNotFoundError:  # pragma: no cover - 3.10 fallback
    try:
        import tomli as _toml  # type: ignore
    except ModuleNotFoundError:
        _toml = None

CLASSES = ("routine", "look", "now")
TAP_BYTES = 400
TITLE_CHARS = 160
KEEP_DAYS = 30

_SCHEMA = """
CREATE TABLE IF NOT EXISTS items(
  id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, key TEXT NOT NULL, title TEXT NOT NULL, address TEXT NOT NULL,
  rule INTEGER NOT NULL, class INTEGER NOT NULL, raised_by TEXT, raised_why TEXT, raised_at REAL,
  first REAL NOT NULL, last REAL NOT NULL, seen INTEGER NOT NULL DEFAULT 1, ended REAL, UNIQUE(source, key));
CREATE TABLE IF NOT EXISTS state(
  item INTEGER NOT NULL, reader TEXT NOT NULL, opened REAL, closed REAL, how TEXT, note TEXT, PRIMARY KEY(item, reader));
CREATE TABLE IF NOT EXISTS refused(source TEXT PRIMARY KEY, n INTEGER NOT NULL, last REAL NOT NULL, title TEXT);
CREATE TABLE IF NOT EXISTS heard(source TEXT PRIMARY KEY, last REAL NOT NULL);
"""


class DeskError(Exception):
    """The desk cannot do what was asked, and the caller must know."""


def _clean(text, limit):
    """One printable line. A title must not be able to forge a second line of the tap."""
    return "".join(c if c.isprintable() else " " for c in " ".join(str(text or "").split()))[:limit]


class Desk:
    def __init__(self, state_dir, config_path: Optional[Path] = None, now=time.time):
        self.dir = Path(state_dir)
        self.config = Path(config_path) if config_path else self.dir / "desk.toml"
        self.db = self.dir / "desk.db"
        self._now = now

    # ---- the register
    def configured(self) -> bool:
        return self.config.exists()

    def register(self) -> dict:
        if not self.config.exists():
            raise DeskError(f"no desk.toml at {self.config}")
        if _toml is None:
            raise DeskError("no TOML parser (pip install tomli on py3.10)")
        try:
            raw = _toml.loads(self.config.read_text(encoding="utf-8"))
            sources = {}
            for name, s in (raw.get("source") or {}).items():
                sources[name] = {
                    "class": CLASSES.index(s.get("class", "routine")),
                    "raise_to": CLASSES.index(s.get("raise_to", "look")),
                    "raises_per_day": int(s.get("raises_per_day", 3)),
                    "expect": float(s["expect_every_hours"]) * 3600 if "expect_every_hours" in s else None,
                    "look": [re.compile(p, re.I) for p in s.get("look", [])],
                    "now": [re.compile(p, re.I) for p in s.get("now", [])],
                }
            main = str((raw.get("reader") or {}).get("name", "main"))
            mentions = [str(m).lower() for m in (raw.get("reader") or {}).get("mentions", []) if str(m).strip()]
        except Exception as e:  # noqa: BLE001 - any bad register is one fact: it cannot be trusted
            raise DeskError(f"bad desk.toml: {type(e).__name__}: {e}") from e
        return {"sources": sources, "mentions": mentions, "main": main}

    def _open(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(self.db, timeout=5)
        c.row_factory = sqlite3.Row
        c.executescript(_SCHEMA)
        return c

    # ---- what a source may do
    def put(self, source, title, address="", key=None, text="") -> Optional[int]:
        """Put a pointer on the desk. Returns its id, or None when the source is not registered.

        ``key`` names the thing itself (a message id, "service-x down"), so a repeat updates the item instead of adding
        one. ``text`` is read by the rules and not stored. A key whose condition had ended is a new occurrence and waits again.
        """
        reg, t = self.register(), self._now()
        title = _clean(title, TITLE_CHARS)
        if not title:
            raise DeskError("an item needs a title")
        with closing(self._open()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            s = reg["sources"].get(source)
            if s is None:
                c.execute("INSERT INTO refused VALUES(?,1,?,?) ON CONFLICT(source) DO UPDATE SET n=n+1,last=excluded.last,"
                          "title=excluded.title", (_clean(source, 60), t, title))
                return None
            whole = f"{title}\n{text}"
            rule = s["class"]
            if any(p.search(whole) for p in s["look"]):
                rule = max(rule, 1)
            if any(p.search(whole) for p in s["now"]) or any(m in whole.lower() for m in reg["mentions"]):
                rule = 2
            c.execute("INSERT INTO heard VALUES(?,?) ON CONFLICT(source) DO UPDATE SET last=excluded.last", (source, t))
            key = str(key) if key is not None else f"{title}|{address}"
            old = c.execute("SELECT * FROM items WHERE source=? AND key=?", (source, key)).fetchone()
            if old is None:
                i = c.execute("INSERT INTO items(source,key,title,address,rule,class,first,last) VALUES(?,?,?,?,?,?,?,?)",
                              (source, key, title, _clean(address, 400), rule, rule, t, t)).lastrowid
            else:
                i = old["id"]
                if old["ended"]:  # it ended and came back: a new occurrence, judged afresh
                    c.execute("DELETE FROM state WHERE item=?", (i,))
                    c.execute("UPDATE items SET first=?,class=?,rule=?,raised_by=NULL,raised_why=NULL WHERE id=?", (t, rule, rule, i))
                elif rule > old["class"]:  # it got worse: whoever closed the milder version has not seen this one
                    c.execute("DELETE FROM state WHERE item=?", (i,))
                c.execute("UPDATE items SET title=?,address=?,last=?,seen=seen+1,ended=NULL,rule=MAX(rule,?),class=MAX(class,?) "
                          "WHERE id=?", (title, _clean(address, 400), t, rule, rule, i))
            self._prune(c, t, reg["main"])
            return i

    def ended(self, source, key) -> bool:
        """The source says the condition is over. It leaves every reader's desk."""
        if source not in self.register()["sources"]:
            return False
        with closing(self._open()) as c, c:
            return c.execute("UPDATE items SET ended=? WHERE source=? AND key=? AND ended IS NULL",
                             (self._now(), source, str(key))).rowcount > 0

    def _prune(self, c, t, main):
        """Only what is over goes: ended, or closed by the main reader. A helper closing its copy never expires an item."""
        cut = t - KEEP_DAYS * 86400
        c.execute("DELETE FROM items WHERE last<? AND (ended<? OR id IN (SELECT item FROM state WHERE reader=? AND closed<?))",
                  (cut, cut, main, cut))
        c.execute("DELETE FROM state WHERE item NOT IN (SELECT id FROM items)")

    # ---- what a sorter may do
    def raise_item(self, item, to, why, by) -> bool:
        """A model's opinion: up only, within the register's limits. False when refused; the rule class stands."""
        want, t = CLASSES.index(to), self._now()
        reg = self.register()
        with closing(self._open()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            r = c.execute("SELECT * FROM items WHERE id=? AND ended IS NULL", (item,)).fetchone()
            s = reg["sources"].get(r["source"]) if r else None
            if not s or want <= r["class"] or want > s["raise_to"]:
                return False
            if want == 2 and c.execute("SELECT COUNT(*) FROM items WHERE source=? AND class=2 AND rule<2 AND raised_at>?",
                                       (r["source"], t - 86400)).fetchone()[0] >= s["raises_per_day"]:
                return False
            c.execute("UPDATE items SET class=?,raised_by=?,raised_why=?,raised_at=? WHERE id=?",
                      (want, _clean(by, 60), _clean(why, 120), t, item))
            return True

    # ---- what the reader does
    def waiting(self, reader="main") -> list:
        """Everything this reader has not closed, most urgent first, then oldest first. Never truncated."""
        with closing(self._open()) as c:
            return [dict(r, **{"class": CLASSES[r["class"]]}) for r in c.execute(
                "SELECT i.*, s.opened FROM items i LEFT JOIN state s ON s.item=i.id AND s.reader=? "
                "WHERE i.ended IS NULL AND s.closed IS NULL ORDER BY i.class DESC, i.first, i.id", (reader,))]

    def _mark(self, item, reader, **f):
        with closing(self._open()) as c, c:
            r = c.execute("SELECT * FROM items WHERE id=?", (item,)).fetchone()
            if r is None:
                raise DeskError(f"no item {item}")
            c.execute("INSERT OR IGNORE INTO state(item,reader) VALUES(?,?)", (item, reader))
            for k, v in f.items():
                c.execute(f"UPDATE state SET {k}=? WHERE item=? AND reader=?", (v, item, reader))
            return dict(r, **{"class": CLASSES[r["class"]]})

    def open(self, item, reader="main") -> dict:
        """Look at one. It stays on the desk."""
        return self._mark(item, reader, opened=self._now())

    def close(self, item, note, reader="main", how="done") -> dict:
        """Take it off this reader's desk. What was done, or why it needs nothing, is required."""
        if not _clean(note, 400):
            raise DeskError("closing needs a note: what was done, or why nothing is needed")
        return self._mark(item, reader, closed=self._now(), how=how, note=_clean(note, 400))

    # ---- the tap
    def tap(self, reader="main", command="linafish desk", limit=TAP_BYTES) -> str:
        """The per-turn block. Read-only. "" when nothing waits or there is no desk; one loud line when it cannot be read."""
        try:
            if not self.configured():
                return ""
            self.register()
            w = self.waiting(reader)
        except Exception as e:  # noqa: BLE001
            return f"desk: CANNOT BE READ ({_clean(e, 140)}). Things may be waiting."
        if not w:
            return ""
        by = {k: [r for r in w if r["class"] == k] for k in CLASSES}
        counts = " | ".join(f"{len(by[k])} {k}" for k in reversed(CLASSES) if by[k])
        lines, tail = [f"desk: {counts}  ->  {command}"], ""
        named = 0
        for r in by["now"][:3] or by["look"][:1]:
            line = f"  {r['class']} #{r['id']} {r['source']}: {r['title']}"
            room = limit - len("\n".join(lines).encode()) - 24
            if len(line.encode()) > room:
                line = line.encode()[:max(0, room - 3)].decode("utf-8", "ignore") + "..."
                if room < 40:
                    break
            lines.append(line)
            named += 1
        if len(by["now"]) > named:
            tail = f"\n  +{len(by['now']) - named} more now"
        return "\n".join(lines) + tail

    # ---- is the desk itself well?
    def report(self, reader="main") -> list:
        """Plain lines on what is wrong with the desk, for a health check. Empty means nothing found."""
        reg, t, out = self.register(), self._now(), []
        with closing(self._open()) as c:
            heard = {r["source"]: r["last"] for r in c.execute("SELECT * FROM heard")}
            for name, s in reg["sources"].items():
                if s["expect"] and name not in heard:
                    out.append(f"{name}: never heard from")
                elif s["expect"] and t - heard[name] > s["expect"]:
                    out.append(f"{name}: silent {(t - heard[name]) / 3600:.0f} h, expected every {s['expect'] / 3600:.0f} h")
                n, hot = c.execute("SELECT COUNT(*), COALESCE(SUM(class=2),0) FROM items WHERE source=? AND last>?",
                                   (name, t - 7 * 86400)).fetchone()
                if n >= 10 and hot / n > 0.5:
                    out.append(f"{name}: {hot} of {n} items this week were 'now'. If everything is urgent, nothing is")
            for r in c.execute("SELECT * FROM refused ORDER BY n DESC"):
                out.append(f"{r['source']}: not registered, refused {r['n']} times, last: {r['title']}")
        old = [r for r in self.waiting(reader) if r["class"] != "routine" and t - r["first"] > 3 * 86400]
        if old:
            out.append(f"{len(old)} item(s) waiting over 3 days, oldest #{old[0]['id']} {old[0]['title']}")
        return out
