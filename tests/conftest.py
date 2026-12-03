"""Test isolation: no test may touch the real ~/.linafish.

2026-12-03: a bare UniversalFish() defaults to ~/.linafish, so test_protected_vocab_optin's
freeze loaded the developer's own default fish (its vocab leaked into the assertion) and
wrote the test corpus back into ~/.linafish/mi_vectorizer.json. Every test now runs with a
throwaway HOME.
"""
import pytest


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path_factory, monkeypatch):
    home = tmp_path_factory.mktemp("isolated_home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    # git reads its identity from HOME; give it one so fish commits still work.
    for k, v in (("GIT_AUTHOR_NAME", "linafish-test"), ("GIT_AUTHOR_EMAIL", "test@linafish.invalid"),
                 ("GIT_COMMITTER_NAME", "linafish-test"), ("GIT_COMMITTER_EMAIL", "test@linafish.invalid")):
        monkeypatch.setenv(k, v)
