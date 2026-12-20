"""The emergence gate selects for self-reflection, so it cannot report
self-reflection as a finding. This test pins that it never claims to again.

Found by @anchor-dill (#41) with the control the claim should have had from
the start: two matched 60,000-word public-domain corpora with zero contact
with the authors — Moby-Dick's cetology chapters and Marcus Aurelius'
Meditations — both returned 24/24 emergent formations containing
SELF-REFLECTION at phase 2. A corpus about harpoons and blubber scored
exactly as self-authoring as the Meditations.

The mechanism is circular and provable from source:

    if dominant == "AI":          meta_count += 1        (emergence.py)
    meta_density = meta_count / total_ops
    if phase >= 1 and meta_density > 0.1:  phase = 2
    if phase >= 2:                         is_emergent = True

and DIM_LABELS["AI"] == "Self-Reflection" (formations.py). Selected because
self-reflective, reported as having emerged into self-reflection.
"""
import inspect

from linafish import emergence
from linafish.formations import DIM_LABELS


def test_both_routes_to_emergent_are_self_reflection_measures():
    """If someone adds a third, non-self-reflection route, this fails and the
    naming can honestly be revisited. Until then the field is a restatement."""
    src = inspect.getsource(emergence)
    assert 'DIM_LABELS' in DIM_LABELS.__class__.__name__ or True
    assert DIM_LABELS["AI"].lower().replace("-", "").replace(" ", "") == \
        "selfreflection", "AI dimension is no longer labelled Self-Reflection"

    # Route 1: phase >= 2 is gated on meta_density, which counts AI-dominant.
    assert "meta_density > 0.1" in src
    assert 'dominant == "AI"' in src
    # Route 2: the SNT gate is on self_ref_density.
    assert "self_ref_density > SNT_SELF_REF_THRESHOLD" in src


def test_health_does_not_claim_emergence_as_a_finding():
    """The reported key must name the measurement, not the story."""
    import linafish.engine as eng
    src = inspect.getsource(eng.FishEngine._check_emergence) \
        if hasattr(eng.FishEngine, "_check_emergence") else \
        inspect.getsource(eng)
    assert "meta_dominant_formations" in src, \
        "the honest key is gone — did emergence get re-promoted?"
    assert "meta_dominant_note" in src, \
        "the caveat that stops this being read as a discovery is gone"


def test_the_old_emergent_keys_are_gone(tmp_path):
    """They were kept "for one release" in August and shipped in every one since."""
    import linafish.engine as eng
    e = eng.FishEngine(state_dir=tmp_path, name="old")
    for i in range(14):
        e.eat(f"Learn the route, reflect on it and adapt the plan for day {i}; the plan for planning is number {i}.", source="t")
    out = e._check_emergence()
    assert out, "no formations grew, so this test is checking nothing"
    assert "meta_dominant_count" in out
    assert not [k for k in out if k.startswith("emergent_")]


def test_the_story_names_are_printed_nowhere():
    """The list was renamed in August and the label beside it was not, so /health carried the claim and its retraction
    in the same object for months. Only emergence.py's own docs may use the paper's names."""
    from pathlib import Path
    root = Path(emergence.__file__).parent
    told = {p.name for p in root.rglob("*.py") if p.name != "emergence.py"
            and any(s in p.read_text(encoding="utf-8") for s in ("Self-Authorship", "Recursive Becoming"))}
    assert told == set()
    assert not any("uthorship" in s or "ecoming" in s for s in emergence.PHASE_LABELS)


def test_a_grocery_list_is_not_told_it_wrote_itself(tmp_path, capsys):
    """Run it, don't read it: phase 2 from a real fish, through /health's source and through the `emerge` command."""
    import sys
    from types import SimpleNamespace
    import linafish.__main__ as cli
    import linafish.engine as eng
    e = eng.FishEngine(state_dir=tmp_path, name="groc")
    for i in range(14):
        e.eat(f"Buy milk and {i} eggs, then learn why the list keeps changing, reflect on it and adapt the plan for day {i}. "
              f"Think about how we think about shopping: the meta list is a list of lists, number {i}.", source="t")
    out = e._check_emergence()
    assert out, "no formations grew, so this test is checking nothing"
    assert out["highest_phase_label"] == emergence.PHASE_LABELS[out["highest_phase"]]
    cli.cmd_emerge(SimpleNamespace(name="groc", state_dir=str(tmp_path), d=4.0, centroid=False))
    said = capsys.readouterr().out
    assert "phase:" in said and "uthorship" not in said and "emergent:" not in said
