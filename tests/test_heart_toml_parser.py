"""tomli must be declared for py3.10, and the heart must parse on that path.

Note: test 2 is a real test of the fallback only on 3.10 or where tomli is
installed; on 3.11+ without tomli it is skipped.
"""
import importlib
import re
import sys
from pathlib import Path

import pytest

import linafish.heart as heart_mod

ROOT = Path(__file__).resolve().parent.parent

HEART_TOML = """[surface]
top = 7

[family.alpha]
dir = "alpha_fish"

[family.beta]
dir = "beta_fish"
"""


def _toml_loader():
    try:
        import tomllib
        return tomllib
    except ModuleNotFoundError:
        return pytest.importorskip("tomli")


def test_tomli_declared_for_py310_in_pyproject():
    data = _toml_loader().loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    deps = data["project"]["dependencies"]
    hits = [d for d in deps if re.match(r"^tomli\b(?!-)", d)]
    assert hits, deps
    assert re.search(r'python_version\s*<\s*["\']3\.11["\']', hits[0])


def test_heart_parses_toml_on_the_310_path(tmp_path, monkeypatch):
    if sys.version_info >= (3, 11):
        pytest.importorskip("tomli")
        monkeypatch.setitem(sys.modules, "tomllib", None)
    cfg_path = tmp_path / "heart.toml"
    cfg_path.write_text(HEART_TOML, encoding="utf-8")
    try:
        importlib.reload(heart_mod)
        assert heart_mod._toml is not None
        assert heart_mod._toml.__name__ == "tomli" or sys.version_info < (3, 11)
        cfg = heart_mod.HeartConfig(cfg_path)
        assert cfg.error is None
        assert cfg.top == 7
        names = {m["name"] for m in cfg.family}
        assert names == {"alpha", "beta"}
    finally:
        monkeypatch.undo()
        importlib.reload(heart_mod)


def test_heart_is_inert_and_says_why_without_any_parser(tmp_path, monkeypatch):
    cfg_path = tmp_path / "heart.toml"
    cfg_path.write_text(HEART_TOML, encoding="utf-8")
    monkeypatch.setitem(sys.modules, "tomllib", None)
    monkeypatch.setitem(sys.modules, "tomli", None)
    try:
        importlib.reload(heart_mod)
        cfg = heart_mod.HeartConfig(cfg_path)
        assert cfg.error and cfg.error.startswith("no TOML parser")
        state = tmp_path / "state"
        state.mkdir()
        assert heart_mod.beat("hello there", state, config_path=cfg_path) == ""
    finally:
        monkeypatch.undo()
        importlib.reload(heart_mod)
