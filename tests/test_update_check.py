"""Update check toggle — proven both ways: it stays silent when it should,
and it speaks when it should. OFF by default."""
import io

import pytest

from linafish import update_check as uc


class TTY(io.StringIO):
    def isatty(self):
        return True


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("LINAFISH_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("LINAFISH_UPDATE_CHECK", raising=False)
    monkeypatch.setattr(uc, "current_version", lambda: "2.5.1")
    return tmp_path


def boom():
    raise AssertionError("network must not be touched")


def test_off_by_default_never_touches_network():
    assert uc.is_enabled() is False
    out = TTY()
    uc.maybe_notify("taste", stream=out, fetch=boom)
    assert out.getvalue() == ""


def test_on_and_newer_prints_one_line():
    uc.set_enabled(True)
    out = TTY()
    uc.maybe_notify("taste", stream=out, fetch=lambda: "2.6.0")
    assert "2.6.0 is available" in out.getvalue()
    assert out.getvalue().count("\n") == 1


def test_on_but_same_or_older_is_silent():
    uc.set_enabled(True)
    for latest in ("2.5.1", "2.5.0"):
        (uc.config_dir() / "update_check.json").unlink(missing_ok=True)
        out = TTY()
        uc.maybe_notify("taste", stream=out, fetch=lambda: latest)
        assert out.getvalue() == ""


def test_off_after_on_is_silent():
    uc.set_enabled(True)
    uc.set_enabled(False)
    out = TTY()
    uc.maybe_notify("taste", stream=out, fetch=boom)
    assert out.getvalue() == ""


def test_env_overrides_both_ways(monkeypatch):
    uc.set_enabled(True)
    monkeypatch.setenv("LINAFISH_UPDATE_CHECK", "0")
    assert uc.is_enabled() is False
    uc.set_enabled(False)
    monkeypatch.setenv("LINAFISH_UPDATE_CHECK", "1")
    assert uc.is_enabled() is True


def test_not_a_terminal_is_silent():
    uc.set_enabled(True)
    out = io.StringIO()  # pipe / service log
    uc.maybe_notify("taste", stream=out, fetch=boom)
    assert out.getvalue() == ""


def test_skip_commands_are_silent():
    uc.set_enabled(True)
    out = TTY()
    uc.maybe_notify("serve", stream=out, fetch=boom)
    assert out.getvalue() == ""


def test_cache_holds_for_a_day():
    calls = []
    def fetch():
        calls.append(1)
        return "2.6.0"
    uc.check(fetch=fetch, now=1000.0)
    uc.check(fetch=fetch, now=1000.0 + 3600)
    assert len(calls) == 1
    uc.check(fetch=fetch, now=1000.0 + 25 * 3600)
    assert len(calls) == 2


def test_network_failure_is_silent():
    uc.set_enabled(True)
    def down():
        raise OSError("no network")
    out = TTY()
    uc.maybe_notify("taste", stream=out, fetch=down)
    assert out.getvalue() == ""


@pytest.mark.parametrize("latest,current,want", [
    ("2.6.0", "2.5.1", True),
    ("2.5.1", "2.5.1", False),
    ("2.5.0", "2.5.1", False),   # dev build ahead of PyPI: never "update" (downgrade)
    ("2.10.0", "2.9.0", True),   # numeric, not string, compare
    ("garbage", "2.5.1", False),
])
def test_is_newer(latest, current, want):
    assert uc.is_newer(latest, current) is want
