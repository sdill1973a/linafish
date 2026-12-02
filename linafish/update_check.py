"""Update check — a toggle the user owns. OFF by default.

linafish never phones home unless you turn this on:

    linafish updates on       # check PyPI at most once a day, after a command
    linafish updates off      # never check (the default)
    linafish updates status   # what is set, when it last looked, what it saw
    linafish updates now      # look once, right now, regardless of the toggle

Environment override (wins over the saved setting, both ways):
    LINAFISH_UPDATE_CHECK=1 / 0

When on, the check:
  - runs at most once per 24 h (the answer is cached),
  - times out in 2 s and is silent on any failure,
  - prints ONE line to stderr, only when stderr is a terminal and a
    strictly NEWER release exists (a dev build ahead of PyPI is never told
    to "update", which would be a downgrade).

Settings live in $LINAFISH_CONFIG_DIR, else $XDG_CONFIG_HOME/linafish,
else ~/.config/linafish — never inside a fish's state dir.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

PYPI_URL = "https://pypi.org/pypi/linafish/json"
CHECK_INTERVAL_S = 24 * 3600
TIMEOUT_S = 2.0

# Commands that never get the trailing notice: they either handle versions
# themselves, are the toggle, or are long-running servers whose stderr is a log.
SKIP_COMMANDS = {"update", "doctor", "updates", "serve", "http", "listen",
                 "watch", "live", "converse", "room"}


def config_dir() -> Path:
    d = os.environ.get("LINAFISH_CONFIG_DIR")
    if d:
        return Path(d).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base / "linafish"


def _settings_path() -> Path:
    return config_dir() / "settings.json"


def _cache_path() -> Path:
    return config_dir() / "update_check.json"


def _read_json(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_json(p: Path, data: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def saved_setting() -> bool:
    return bool(_read_json(_settings_path()).get("update_check", False))


def env_override():
    v = os.environ.get("LINAFISH_UPDATE_CHECK", "").strip().lower()
    if v in ("1", "true", "yes", "on"):
        return True
    if v in ("0", "false", "no", "off"):
        return False
    return None


def is_enabled() -> bool:
    env = env_override()
    return saved_setting() if env is None else env


def set_enabled(on: bool) -> None:
    p = _settings_path()
    data = _read_json(p)
    data["update_check"] = bool(on)
    _write_json(p, data)


def current_version() -> str:
    try:
        import importlib.metadata as md
        return md.version("linafish")
    except Exception:
        return "unknown"


def _parse(v: str):
    try:
        from packaging.version import Version
        return Version(v)
    except Exception:
        pass
    m = re.match(r"^\s*(\d+(?:\.\d+)*)", v or "")
    if not m:
        return None
    return tuple(int(x) for x in m.group(1).split("."))


def is_newer(latest: str, current: str) -> bool:
    """True only when `latest` is strictly greater than `current`.
    Unparseable either side -> False (never nag on a guess)."""
    a, b = _parse(latest), _parse(current)
    if a is None or b is None or type(a) is not type(b):
        return False
    return a > b


def fetch_latest(timeout: float = TIMEOUT_S):
    import urllib.request
    req = urllib.request.Request(PYPI_URL, headers={"User-Agent": "linafish-update-check/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    return data.get("info", {}).get("version")


def check(force: bool = False, fetch=fetch_latest, now=None):
    """Return (latest, checked_at) — from cache if fresh, else from PyPI.
    Raises nothing; returns (None, None) on failure."""
    now = time.time() if now is None else now
    cache = _read_json(_cache_path())
    if not force and cache.get("latest") and now - cache.get("checked_at", 0) < CHECK_INTERVAL_S:
        return cache["latest"], cache["checked_at"]
    try:
        latest = fetch()
    except Exception:
        return None, None
    if latest:
        try:
            _write_json(_cache_path(), {"latest": latest, "checked_at": now})
        except Exception:
            pass
    return latest, now


def notice_line(latest: str, current: str):
    if latest and is_newer(latest, current):
        return (f"linafish {latest} is available (you have {current}). "
                f"Run `linafish update`. Turn this off: `linafish updates off`.")
    return None


def maybe_notify(command: str, stream=None, fetch=fetch_latest) -> None:
    """Called after a CLI command finishes. Does nothing unless the user
    turned the check on. Never raises."""
    try:
        stream = stream or sys.stderr
        if command in SKIP_COMMANDS or not is_enabled():
            return
        if not getattr(stream, "isatty", lambda: False)():
            return
        latest, _ = check(fetch=fetch)
        line = notice_line(latest, current_version())
        if line:
            print(line, file=stream)
    except Exception:
        pass


def cmd_updates(args) -> None:
    action = getattr(args, "action", None) or "status"
    cur = current_version()
    if action == "on":
        set_enabled(True)
        print("Update check ON — linafish will look at PyPI at most once a day.")
        if env_override() is False:
            print("Note: LINAFISH_UPDATE_CHECK=0 is set in your environment and overrides this.")
        return
    if action == "off":
        set_enabled(False)
        print("Update check OFF — linafish will not contact PyPI.")
        if env_override() is True:
            print("Note: LINAFISH_UPDATE_CHECK=1 is set in your environment and overrides this.")
        return
    if action == "now":
        latest, _ = check(force=True)
        if latest is None:
            print("Could not reach PyPI.")
            return
        line = notice_line(latest, cur)
        print(line or f"Up to date: you have {cur}, PyPI has {latest}.")
        return
    # status
    env = env_override()
    src = "environment (LINAFISH_UPDATE_CHECK)" if env is not None else f"{_settings_path()}"
    print(f"Update check: {'ON' if is_enabled() else 'OFF'}  (from {src})")
    print(f"Installed: {cur}")
    cache = _read_json(_cache_path())
    if cache.get("latest"):
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(cache.get("checked_at", 0)))
        print(f"Last seen on PyPI: {cache['latest']} (checked {when})")
    else:
        print("Last seen on PyPI: never checked")
