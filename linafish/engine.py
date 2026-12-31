"""
LiNafish Engine — the core. No server. No protocol. Just the fish.

Your mind. Versioned. Everywhere.

Uses crystallizer_v3: MI x ache vectorization. No keyword lists.
No language assumptions. Pure math. Works on any corpus.

The engine holds crystals, produces formations, saves state as fish.md,
and versions every change with git. One file, three readers:
the AI reads it, the human reads it, git versions it.

Assessment Integration (RTI Parallel):
    RTI says: screen before instruction, monitor during instruction,
    adjust based on what the data shows. Every student can achieve at
    high levels — but not without responsive teaching.

    The fish says: pre-assess before first eat (set d, seed_weights),
    formatively assess at each re-eat (adjust vocab, track R(n)),
    and the re-eat cycle IS the formative assessment — not a separate
    step. One operation, two lenses: compression and measurement.

    Hattie d=1.29 for formative assessment. The highest-effect
    intervention in education is also the highest-value change
    in this codebase. Same finding, different domain.

Usage:
    from linafish.engine import FishEngine

    fish = FishEngine(name="my-fish")
    fish.eat("Today I realized the architecture problem has the same shape as...")
    fish.eat_path(Path("./my-journal/"))
    print(fish.pfc())   # formations — the metacognitive overlay
"""

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import List, Optional, Dict

from .crystallizer_v3 import (
    Crystal, MIVectorizer, UniversalFish,
    crystallize as v3_crystallize,
    gamma,
    gamma_scan,
    CANONICAL_SEED_SET, MAX_CRYSTAL_TEXT, PROTECTED_VOCAB, chars_past_cap, protected_vocab)
from .formations import (
    detect_formations, hierarchical_merge, formations_to_codebook_text,
    Formation, interpret_formation, formation_rank_key,
)
from .ingest import ingest_directory, ingest_file, read_user_text
from . import episodic
from . import grounding
from .sparse import SparseIndex
from .episodic import (
    EpisodicMoment, load_episode, walk as episodic_walk,
    score_moment, assemble_source_excerpt,
)

# ---------------------------------------------------------------------------
# ASSESSMENT — graceful degradation if module not yet written
# ---------------------------------------------------------------------------
# The assessment module is built in parallel. If it's not ready yet,
# the engine runs without it — same as a teacher who screens when the
# screening tool arrives but teaches from day one regardless.

try:
    from .assessment import (
        PreAssessment, FormativeAssessment,
        AssessmentResult, FormativeResult,
        snapshot_from_engine,
    )
    HAS_ASSESSMENT = True
except ImportError:
    HAS_ASSESSMENT = False
    # Stubs so the rest of the code doesn't need conditionals everywhere
    PreAssessment = None
    FormativeAssessment = None
    AssessmentResult = None
    FormativeResult = None
    snapshot_from_engine = None

try:
    from .emergence import (
        emergence_gradient, collective_snt, _crystal_ops, PHASE_LABELS,
        EmergenceMetrics,
    )
    HAS_EMERGENCE = True
except ImportError:
    HAS_EMERGENCE = False
    emergence_gradient = None
    collective_snt = None
    PHASE_LABELS = None
    _crystal_ops = None
    EmergenceMetrics = None

try:
    from .formation_gardener import FormationGardener
    HAS_GARDENER = True
except ImportError:
    HAS_GARDENER = False
    FormationGardener = None

try:
    from .metrics import GrowthTracker
    HAS_TRACKER = True
except ImportError:
    HAS_TRACKER = False
    GrowthTracker = None

try:
    from .feedback import FeedbackLoop
    HAS_FEEDBACK = True
except ImportError:
    HAS_FEEDBACK = False
    FeedbackLoop = None


# Phase 5 — default recency half-life for compaction: a term unused for
# this many documents has its vocab score halved. Tunable per call /
# per CLI invocation; this is the fallback. See
# notes_2026-05-22_living_vocabulary_phase5_design.md.
DEFAULT_RECENCY_HALF_LIFE = 500

# Origin / "crystal zero" provenance (v1.2 seed #6, docs/v12-seeds.md #6).
# `source` and `formation` markers used to identify the one origin crystal
# a fish may carry, and to keep it out of ordinary formation clustering
# (it isn't content — it's a label on the spore casing).
# The drift floor: adopt a new basis when the sampled self-gamma of stored vectors against
# fresh ones falls below this. Set from measurement, not by fiat (see CHANGELOG [Unreleased]).
# Calibration (2.5, synthetic generic text): topic shift, post-batch-B sampled self-gamma 0.43-0.63;
# same-topic stable fish, minimum over 100 checks 0.87 (young basis) / 0.97 (mature basis). 0.75 sits
# in that gap (see CHANGELOG [Unreleased] and the PR body for the closed-vocabulary numbers).
DRIFT_FLOOR_DEFAULT = 0.75
# Novelty: the fraction of tokens in the documents eaten since the last check that the basis has
# never seen. Self-gamma over OLD crystals cannot see a new topic (old texts contain none of its
# words) - it guards recall; this guards adaptability (no "topic lock"). Calibration: see CHANGELOG.
DRIFT_NOVEL_DEFAULT = 0.15


def _knob(value, env: str, default, cast):
    """kwarg > environment > default; a malformed environment value falls back to the default."""
    if value is not None:
        return cast(value)
    raw = os.environ.get(env)
    if raw not in (None, ""):
        try:
            return cast(raw)
        except (TypeError, ValueError):
            pass
    return default


ORIGIN_SOURCE = "__crystal_zero__"
ORIGIN_FORMATION = "__origin__"


class FishEngine:
    """The fish. MI x ache math. No keywords. Pure compression.

    Two-phase operation:
    Phase 1 (LEARN): Feed corpus, build co-occurrence stats.
    Phase 2 (CRYSTALLIZE): Freeze vocab (d=4 blend default), vectorize, couple, form.

    Assessment-integrated operation (RTI parallel):
    PRE-ASSESSMENT: Before first eat, screen the incoming corpus.
        Sets d (warm/blend/stranger) and per-term seed_weights from
        the data itself — not flat 2.0 for everything.
        RTI equivalent: universal screening. What does this learner
        already know? Where are the gaps? Set instruction level.

    FORMATIVE ASSESSMENT: At each re-eat cycle, compare current state
        to last snapshot. What survived? What dissolved? What emerged?
        Adjust seed_weights: demote inert seeds, promote emergent terms.
        The re-eat IS the formative assessment. Same operation, two lenses.
        RTI equivalent: progress monitoring. Is the intervention working?
        Adjust tier/intensity based on response.

    State saves as fish.md — human-readable formations on top,
    machine-readable state at bottom. Git versions every change.
    """

    def __init__(self, state_dir: Optional[Path] = None, name: str = "linafish",
                 vocab_size: int = 200, d: float = 4.0,
                 seed_grammar: bool = True, min_gamma: float = None,
                 subtract_centroid: bool = False,
                 git_autocommit: bool = False,
                 dedupe: bool = False,
                 addressed_formations: bool = True,
                 commit_every_n_eats: int = 0,
                 save_state_every_n_eats: int = 1,
                 living_vocab: bool = False,
                 origin: Optional[Dict[str, str]] = None,
                 no_heat: bool = False,
                 max_crystals: Optional[int] = None,
                 revec_sync_max: Optional[int] = None,
                 drift_min_docs: Optional[int] = None,
                 drift_min_frac: Optional[float] = None,
                 drift_sample: Optional[int] = None,
                 drift_floor: Optional[float] = None,
                 drift_novel: Optional[float] = None):
        self.name = name
        # 2.5 basis/drift knobs (second-eat burial). kwarg > env > default.
        self.revec_sync_max = _knob(revec_sync_max, "LINAFISH_REVEC_SYNC_MAX", 2000, int)
        self.drift_min_docs = _knob(drift_min_docs, "LINAFISH_DRIFT_MIN_DOCS", 8, int)
        # Millions of characters of crystal text up to which taste looks for quotes (#87). It reads
        # all of it on each ask. 0 turns the rule off; a large number keeps it on for any fish.
        self.quote_max_mb = _knob(None, "LINAFISH_QUOTE_MAX_MB", 40.0, float)
        self.drift_min_frac = _knob(drift_min_frac, "LINAFISH_DRIFT_MIN_FRAC", 0.05, float)
        self.drift_sample = _knob(drift_sample, "LINAFISH_DRIFT_SAMPLE", 16, int)
        self.drift_novel = _knob(drift_novel, "LINAFISH_DRIFT_NOVEL", DRIFT_NOVEL_DEFAULT, float)
        self.drift_floor = _knob(drift_floor, "LINAFISH_DRIFT_FLOOR", DRIFT_FLOOR_DEFAULT, float)
        self.state_dir = state_dir or Path.home() / ".linafish"
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.fish_file = self.state_dir / f"{name}.fish.md"
        self.vocab_size = vocab_size
        self.d = d
        self.min_gamma = min_gamma  # Override adaptive gamma (for single-author corpora)
        self.subtract_centroid = subtract_centroid  # Remove global signal before coupling
        self.seed_grammar = seed_grammar
        # git_autocommit: if True, EVERY _save_state runs `git commit`. Default is
        # False (changed 2026-09-07, review R2). It was True from the start, and
        # the cost was measured twice: Ollie's codex saw the commit overhead as
        # the dominant latency slope on 200-doc batches (12.7 ms first-20 mean
        # -> 114.4 ms last-20), and in July 2026 one feeding session on
        # phoenix-keeper produced 1,734 commits, each re-storing a 379 MB JSONL
        # as a full loose object: 194.5 GiB of .git for ~420 MB of fish. The
        # July fix reached only the CLI `listen` path; every programmatic
        # caller (20 of 23 in the operator's own runtime) still inherited
        # per-eat commits from this default. A library default should be the
        # safe one. Durability never depended on the commit — every eat already
        # appends to the JSONL via _persist_crystal; the commit is a ROLLBACK
        # POINT, and one per stream is what a rollback point is for.
        #   * single-shot CLI `eat` passes git_autocommit=True: one eat, one
        #     commit, exactly the interactive behaviour it always had.
        #   * long-running daemons pass commit_every_n_eats=N (below).
        #   * batch consumers leave both off and call flush_commit()/session_end()
        #     when the stream closes.
        self.git_autocommit = git_autocommit
        # max_crystals: a CEILING the fish can say no at (2026-09-08). Every crystal is
        # resident in RAM (~90 KB each as Python lists); a fish that can only grow will
        # eventually meet the kernel — a federation node's 189-crystal fish had become
        # 117,629 crystals of eaten status tables, ~10 GB resident, and was being
        # OOM-killed. None = no ceiling (the historical behaviour). When set, eat()
        # REFUSES with reason "ceiling" instead of silently thinning or crashing; the
        # caller decides what to cut. An organ that cannot decline has no will.
        if max_crystals is None:
            # reachable from the shell for every entry point (listen, room, converse,
            # http): a node that is being OOM-killed sets one number and restarts.
            _env = os.environ.get("LINAFISH_MAX_CRYSTALS", "").strip()
            if _env.isdigit():
                max_crystals = int(_env)
        self.max_crystals = max_crystals

        # THE GATE, AT THE RESOURCE (Olorina's review of #85, 2026-09-08): habituation had
        # been wired per transport — room daemon, then `listen` — and every other feed path
        # (http `/eat`, converse `/eat`, school, absorb, guppy) was still open. Guard the
        # resource, not each door, or the next transport re-opens it. Every eat() passes
        # through here; deliberate deposits (eat_path / eat_many, i.e. `eat FILE` and `go`)
        # never call eat() and always write. State persists beside the fish's own.
        from .habituation import habituation_from_env
        self.habituation = habituation_from_env()
        self.refusals: Dict[str, int] = {}
        # Organs that can fail must say so: counters for failures that used to be swallowed.
        # An empty-of-nonzero dict is the healthy reading; health() always carries it.
        self.degraded: Dict[str, int] = {
            "repersist_tail": 0, "revectorize_failed": 0, "gate_error": 0, "taste_probe_error": 0}
        self._habituation_path = self.state_dir / f"{name}_habituation.json"
        try:
            if self._habituation_path.exists():
                _h = json.loads(self._habituation_path.read_text(encoding="utf-8"))
                self.habituation.load(_h.get("habituation"))
                self.refusals = dict(_h.get("refusals") or {})
        except Exception:
            pass   # a torn record is not worth refusing to boot over; it re-learns in ~20 messages
        # commit_every_n_eats: periodic-commit mode for long-running daemons
        # (HTTP / converse servers) that never call session_end. 0 means
        # "use git_autocommit": True commits per eat, False never commits.
        # > 0 means commit on every Nth _save_state regardless of
        # git_autocommit. Daemons pass e.g. 100 to keep ~1% of the per-call
        # overhead while preserving rollback granularity for state-dir git
        # history. flush_commit() forces a commit on shutdown via signal
        # handler in serve_http / serve_converse — covers graceful exit.
        # Hard kill (SIGKILL, OOM) loses up to N eats of granularity but
        # data is still on disk in JSONL — only point-in-time git rollback
        # gets coarse. Codex round-1 finding 2026-05-02: with
        # git_autocommit=False the daemon's state-dir git log silently
        # stops advancing, breaking the only built-in rollback safety net.
        self.commit_every_n_eats = max(0, int(commit_every_n_eats))
        # save_state_every_n_eats: eat-latency root-fix (runbook
        # fish_engine_eat_latency_root_fix_2026-06-20). The expensive full
        # _save_state() (re-serializes the whole corpus into fish.md — O(N)
        # in crystal count, ~2s on a 454K-crystal room) is decoupled from the
        # per-eat hot path. Crystals stay durable every eat via the
        # append-only JSONL (crystallize_text -> _persist_crystal); only the
        # derived fish.md/codebook write is batched. 1 (default) = save every
        # eat = legacy behavior, fully backward compatible. Daemons set this
        # high and drive the full save off-request via flush() on a timer +
        # at shutdown (see serve_http). Safety net: a save still fires once
        # the gate is reached, so fish.md staleness is bounded even if the
        # timer stalls.
        self.save_state_every_n_eats = max(1, int(save_state_every_n_eats))
        self._eat_count_since_save = 0
        # Writer lock — serializes every mutation of fish state. Before the
        # latency fix, ThreadingHTTPServer ran /eat with no lock, so
        # concurrent eats mutated self.formations / self.fish.crystals
        # unsynchronized. Cheap now that the O(N) save is off the hot path.
        #
        # 2026-08-01: it covered eat() and flush() but NOT re_eat(), which is
        # the heaviest writer in the engine — it relearns, replaces vocab,
        # bumps the epoch, deletes the pending file and rebuilds every
        # formation. /re_eat and the background maintenance thread both call
        # it, so it ran concurrently with /eat by ordinary daemon operation.
        # Now held for the whole re-eat (see re_eat).
        #
        # REENTRANT because re_eat holds it across rebuild_formations, the
        # gardener pass, the tracker and two saves. Any of those growing a
        # call back into a locked method (flush) would deadlock a plain Lock,
        # and a deadlocked fish is a fish that stops recording without
        # saying so.
        self._eat_lock = threading.RLock()
        self._eat_save_counter = 0
        # Reentrancy guard for signal-triggered flush_commit (codex round-2
        # 2026-05-02 BLOCKING). _save_state can be interrupted between
        # state.json truncate and JSON write; if the SIGTERM handler runs
        # _git_commit at that instant, git captures the torn file. The
        # handler now sets _shutdown_pending instead of committing
        # directly when _save_in_progress is True; the finally block at
        # the end of _save_state honors the deferred shutdown after the
        # write completes — so git only ever sees a well-formed state.
        self._save_in_progress = False
        self._shutdown_pending = False
        # Which thread is saving, and whether a worker's save failed during a
        # shutdown: finish_shutdown() needs both (see its docstring).
        self._save_thread: Optional[int] = None
        self._shutdown_save_failed = False
        # dedupe: when True, crystallize_text hashes incoming text and
        # short-circuits if the same text has already been crystallized
        # this session (or was present on disk at load time). Off by
        # default — repeated eats stack into independent crystals as
        # before. Turn on for mass re-ingest, scraped-corpus loads, or
        # anywhere you can't guarantee the caller is deduping upstream.
        self.dedupe = dedupe

        # The v3 universal fish — MI x ache, no keywords.
        #
        # Construct with autoload=False so UniversalFish does NOT load
        # state from its hardcoded default paths during __init__. The
        # prior code worked around an auto-load-then-override pattern
        # by rebinding paths after init and calling _load_state a
        # second time, then clearing self.fish.crystals to defeat the
        # "load only if disk has more" gate. That workaround only
        # patched the crystals leak; the shared-default file was also
        # bleeding vectorizer/epoch/frozen/vocab state into every
        # named fish because those fields had no equivalent clearing
        # step. With autoload=False none of that data ever gets loaded
        # in the first place, so all four leaks close at the root.
        self.fish = UniversalFish(state_dir=str(self.state_dir), autoload=False)
        self.fish.state_dir = str(self.state_dir)
        self.fish.vectorizer_path = str(self.state_dir / "mi_vectorizer.json")
        self.fish.live_vectorizer_path = str(self.state_dir / "mi_vectorizer_live.json")
        self.fish.fish_state_path = str(self.state_dir / f"{name}_v3_state.json")
        self.fish.pending_path = str(self.state_dir / f"{name}_pending.jsonl")
        self.fish.crystal_log_path = str(self.state_dir / f"{name}_crystals.jsonl")
        # Propagate dedupe flag BEFORE the load so _load_state populates
        # the hash set from the loaded crystals if dedupe is enabled.
        self.fish.dedupe = dedupe
        # First and only load — against name-scoped paths, never
        # against the shared defaults.
        self.fish._load_state()
        self._check_in_step()

        # living_vocab: durable per-fish append-only-growth mode. The
        # kwarg can turn it ON (and it persists via _save_state); it
        # never forces it off — a fish already living on disk stays
        # living regardless of how the engine is constructed.
        if living_vocab:
            self.fish.living_vocab = True
        if getattr(self.fish, "living_vocab", False):
            self.fish.live_vectorizer.track_emergence = True

        self.formations: List[Formation] = []
        self.docs_ingested = 0

        # §RECOUPLE.IN.PLACE — addressed-formations path (commit 2 of 5).
        # When addressed_formations=True, eat() files each new crystal
        # into self.formation_index by its grammar address rather than
        # waiting for detect_formations to discover membership via BFS.
        # rebuild_formations short-circuits to a no-op in this mode
        # because formations are maintained incrementally on every eat.
        # The flag default is now True (flipped once migration tooling +
        # the gardener pass landed) — every engine bootstraps its
        # formation_index from disk on construction. Pass
        # addressed_formations=False to opt back into the legacy
        # detect-formations-via-BFS behavior.
        self.addressed_formations = addressed_formations
        self.formation_index: Dict[str, Formation] = {}

        # Bootstrap: when addressed_formations=True and the engine just
        # loaded crystals from disk, walk them once and rebuild
        # formation_index. The migration script does the same one-shot,
        # but engines constructed against an already-migrated state dir
        # would otherwise see empty formation_index until the next eat()
        # — and downstream consumers (gardener, /pfc, fish_taste_anchor)
        # operating in read-only mode would see "0 formations." Cost is
        # O(N) at startup; ~1s for 387K crystals. Skipped when there
        # are no crystals yet (initial empty fish).
        self.reindex_formations()

        # ---------------------------------------------------------------
        # EPISODIC RECALL — the episode index (Cal SPEC_v0.2, #21)
        # ---------------------------------------------------------------
        # Maps episode_id -> {ordered_crystal_ids (in episode_seq order),
        # episode_kind, created_at, last_updated, source_pointer}. Crystals
        # are authoritative: the index is (re)built from the crystal scan
        # here, kept current in-memory on eat(), and persisted in
        # _save_state. The *_episodes.jsonl file is a cache — on cold load
        # we rebuild from the JSONL crystals so the index can never drift
        # from the source of truth (mirrors the formation bootstrap above).
        self._episodes_path = self.state_dir / f"{name}_episodes.jsonl"
        self.episode_index: Dict[str, dict] = {}
        self._rebuild_episode_index()

        # ---------------------------------------------------------------
        # ASSESSMENT STATE — the RTI data layer
        # ---------------------------------------------------------------
        # assessment_log: every assessment result, timestamped.
        #   Each entry is a dict with 'type' (pre/formative), 'epoch',
        #   'timestamp', and the assessment result fields.
        #   This is the cumulative record — the student's file.
        self.assessment_log: List[dict] = []

        # current_snapshot: latest state snapshot for delta measurement.
        #   Captured after pre-assessment and updated after each
        #   formative assessment. Contains vocab, formation names,
        #   crystal count, coupling stats — whatever the assessment
        #   module needs to compute deltas.
        self.current_snapshot: Optional[dict] = None

        # r_n_history: R(n) at each cycle. Compression efficiency over time.
        #   R(n) = k * log(n) + r. If this curve flattens, the fish
        #   has saturated. If it accelerates, new structure is emerging.
        self.r_n_history: List[float] = []

        # per-term seed weights from assessment (replaces flat 2.0)
        # Maps term -> weight. Updated by pre-assessment and formative cycles.
        self._seed_weights: Dict[str, float] = {}

        # Whether pre-assessment has run for this engine instance
        self._pre_assessed = False

        self.gardener = FormationGardener(self) if HAS_GARDENER else None

        self.tracker = GrowthTracker() if HAS_TRACKER else None
        if self.tracker is not None:
            _tp = self.state_dir / f"{name}_growth.json"
            self.tracker.load(_tp)

        # FeedbackLoop: which formations get used by taste/match queries.
        # Closes the access-IS-integration loop flagged in PR #21 review:
        # without this, the fish never learns from its own usage.
        self.feedback = (
            FeedbackLoop(state_path=self.state_dir / f"{name}_feedback.json")
            if HAS_FEEDBACK else None
        )

        # NO-HEAT — 2.0 invariant 1 (READ-ONLY AMBIENT). An engine serving an
        # AMBIENT reader (a per-turn heartbeat, a resident server, any caller that
        # did not CHOOSE to look) must never record usage. Deliberate views heat;
        # heartbeats never do. "Accessed" must mean *chosen*, or it means nothing.
        #
        # Measured on olorina/.35, 2026-07-30, before this existed: the resident
        # server heated on every served taste while the deliberate CLI heated on
        # none — the polarity exactly INVERTED. Two formations sat at 71,353 and
        # 70,456 hits, `unhelpful: 0`, `weight_modifier` pinned at its 3.0 ceiling,
        # accumulated at one ambient tick per ~34s for roughly a month. Every one
        # of those marks was made by something that never chose; every deliberate
        # query made none. The usage signal was not polluted, it was inverted:
        # all noise, zero signal, and it silently outranked the codebook.
        #
        # Off by default — this changes no existing behavior unless asked for.
        self._no_heat = bool(no_heat) or os.environ.get(
            "LINAFISH_NO_HEAT", "").strip().lower() in ("1", "true", "yes")

        self._git_init()
        self._load_fish_md()
        self._load_assessment_state()

        # Origin / "crystal zero" provenance (v1.2 seed #6). Optional and
        # backward compatible: only fires when a caller passes `origin=`.
        # Idempotent — set_origin() is a no-op if this fish already has one
        # (e.g. loaded from disk), so re-constructing an engine with the
        # same origin kwarg every process start never duplicates it.
        if origin:
            self.set_origin(**origin)

    @property
    def crystals(self) -> List[Crystal]:
        return self.fish.crystals

    # -------------------------------------------------------------------
    # ORIGIN / "CRYSTAL ZERO" — v1.2 seed #6 (docs/v12-seeds.md #6)
    # -------------------------------------------------------------------
    # "Every fish should have crystal zero that says who built it, when,
    # why, what it holds... Twelve seconds of writing that saves an hour
    # of archaeology. The tardigrade labels its spore casing."
    #
    # Implemented as an ordinary Crystal (so it persists, loads, and
    # round-trips through the exact same JSONL path every other crystal
    # does — no new state file, no schema migration) marked
    # `protected=True` so pruning/compaction/deprecation code can — and
    # future such code MUST — skip it. Nothing in the engine currently
    # deletes crystals (compact()/revectorize_all() only rebuild vocab
    # and re-vectorize in place), so today `protected=True` is a forward
    # contract; it costs nothing and closes the gap the moment any
    # pruning path is added.

    def get_origin(self) -> Optional[Crystal]:
        """Return this fish's crystal-zero (origin/provenance record), or
        None if `set_origin()` has never been called for this fish."""
        for c in self.fish.crystals:
            if c.source == ORIGIN_SOURCE:
                return c
        return None

    def name_speakers(self, names: Dict[str, str], overwrite: bool = False) -> dict:
        """Say who spoke, on crystals the fish already holds (linafish#127).

        ``names`` is ``{crystal id: speaker}``. Only ``speaker`` changes: text, vector, source,
        source_mind and ranking stay, and on disk every other byte does. Nothing is inferred; the
        caller decides each one.
        An existing speaker is left alone unless ``overwrite``.

        Returns ``{"named", "unchanged", "kept", "missing", "ambiguous"}``: the last three are
        lists of ids. ``kept`` already had another speaker; ``missing`` is not in this fish;
        ``ambiguous`` is an id more than one crystal carries, so none of them is touched.
        """
        from .crystallizer_v3 import _content_hash, clean_speaker
        out = {"named": 0, "unchanged": 0, "kept": [], "missing": [], "ambiguous": []}
        wanted = {str(i): clean_speaker(s) for i, s in names.items()}
        blank = sorted(i for i, s in wanted.items() if s is None)
        if blank:
            raise ValueError(f"no speaker given for {len(blank)} id(s), first: {blank[0]!r}")
        with self._eat_lock:
            held: Dict[str, list] = {}
            for c in self.fish.crystals:
                if c.id in wanted:
                    held.setdefault(c.id, []).append(c)
            changed = []
            for cid, speaker in wanted.items():
                found = held.get(cid, [])
                if not found:
                    out["missing"].append(cid)
                elif len(found) > 1:
                    out["ambiguous"].append(cid)
                elif found[0].speaker == speaker:
                    out["unchanged"] += 1
                elif found[0].speaker and not overwrite:
                    out["kept"].append(cid)
                else:
                    changed.append((found[0], found[0].speaker, speaker))
            if changed:
                for c, _, speaker in changed:
                    c.speaker = speaker
                try:
                    self.fish.name_in_log({c.id: speaker for c, _, speaker in changed})
                except BaseException:
                    for c, old, _ in changed:       # memory says what the file says
                        c.speaker = old
                    raise
                if self.fish.dedupe:
                    self.fish._seen_hashes = {
                        _content_hash(c.text, c.speaker) for c in self.fish.crystals if c.text}
            out["named"] = len(changed)
        return out

    def set_origin(self, built_by: str, why: str = "", holds: str = "",
                    when: Optional[str] = None) -> Crystal:
        """Record crystal zero: who built this fish, when, why, what it
        holds. Idempotent — if an origin crystal already exists (this call
        or a prior process), returns it unchanged rather than creating a
        second one; a fish carries at most one crystal zero.

        Args:
            built_by: who built this fish — a name, an instance id, a
                session/scar tag ("Anchor", "session_2026-07-01", ...).
            why: why it exists / what problem it answers.
            holds: a short description of what the fish holds.
            when: ISO-8601 timestamp (default: now, UTC).

        Returns:
            the crystal-zero Crystal (pre-existing one if already set).
        """
        existing = self.get_origin()
        if existing is not None:
            return existing

        from datetime import datetime, timezone
        when = when or datetime.now(timezone.utc).isoformat()
        text = (
            f"CRYSTAL ZERO — Built by {built_by} on {when}. {why} "
            f"Holds: {holds}. DO NOT DEPRECATE."
        ).strip()

        crystal = Crystal(
            id=f"{self.name}-origin",
            ts=when,
            text=text,
            source=ORIGIN_SOURCE,
            mi_vector=[],
            resonance=[],
            keywords=[],
            structural=True,
            ache=0.0,
            formation=ORIGIN_FORMATION,
            protected=True,
        )
        self.fish.crystals.append(crystal)
        self.fish._persist_crystal(crystal)
        return crystal

    # -------------------------------------------------------------------
    # ASSESSMENT: PRE-ASSESSMENT
    # -------------------------------------------------------------------
    # RTI parallel: Universal screening before Tier 1 instruction begins.
    # "What does this learner already know?" determines instruction level.
    # Here: "What does this corpus look like?" determines d and seed_weights.

    def pre_assess(self, texts: List[str]) -> Optional[dict]:
        """Run pre-assessment on incoming texts before first eat.

        Sets self.d from assessment recommendation (warm/blend/stranger).
        Sets per-term seed_weights instead of flat 2.0.
        Captures baseline snapshot for future delta measurement.

        Returns the assessment result dict, or None if assessment
        module is not available. The engine works either way —
        without assessment it uses the constructor defaults (d=4.0,
        flat seed_weight=2.0). With assessment it adapts to the data.

        RTI: This is the universal screener. Run once at intake.
        """
        if not HAS_ASSESSMENT or PreAssessment is None:
            import logging as _log; _log.getLogger(__name__).debug(f"[assessment] Module not available — using defaults")
            return None

        try:
            pa = PreAssessment(texts)
            result: AssessmentResult = pa.run()

            # Apply recommended d — the corpus tells us its own intimacy level.
            # d <= 2 = warm (signature words, frequency is signal)
            # 2 < d <= 5 = blend
            # d > 5 = stranger (IDF, distinctiveness is signal)
            if result.recommended_d is not None:
                old_d = self.d
                self.d = result.recommended_d
                import logging as _log; _log.getLogger(__name__).debug(f"[assessment] d adjusted: {old_d} -> {self.d}")

            # Apply per-term seed weights.
            # The pre-assessment identifies which canonical seeds are actually
            # relevant to this corpus and weights them by estimated importance.
            # Terms not in seed_weights keep the default (2.0 via canonical set).
            if result.seed_weights:
                self._seed_weights = dict(result.seed_weights)
                active = sum(1 for w in self._seed_weights.values() if w > 0.5)
                import logging as _log; _log.getLogger(__name__).debug(f"[assessment] {active}/{len(self._seed_weights)} seeds active")

            # Capture baseline snapshot — the "before" picture.
            if result.baseline_snapshot:
                self.current_snapshot = dict(result.baseline_snapshot)

            # Log it
            log_entry = {
                "type": "pre_assessment",
                "epoch": self.fish.epoch,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "recommended_d": result.recommended_d,
                "seed_count": len(self._seed_weights),
                "active_seeds": sum(1 for w in self._seed_weights.values() if w > 0.5),
                "doc_count": len(texts),
            }
            # Include any extra fields the assessment provides
            if hasattr(result, 'details') and result.details:
                log_entry["details"] = result.details
            self.assessment_log.append(log_entry)

            self._pre_assessed = True
            self._save_assessment_state()

            import logging as _log; _log.getLogger(__name__).debug(f"[assessment] Pre-assessment complete: d={self.d}, {len(self._seed_weights)} seed weights")
            return log_entry

        except Exception as e:
            import logging as _log; _log.getLogger(__name__).debug(f"[assessment] Pre-assessment failed: {e} — using defaults")
            return None

    # -------------------------------------------------------------------
    # ASSESSMENT: FORMATIVE ASSESSMENT (runs inside re-eat cycle)
    # -------------------------------------------------------------------
    # RTI parallel: Progress monitoring during Tier 1 instruction.
    # "Is the intervention working? What needs to change?"
    # The re-eat IS the formative assessment. Not a separate step.

    def _formative_assess(self) -> Optional[dict]:
        """Run formative assessment comparing current state to last snapshot.

        Called during the re-eat cycle — after new learning, before re-freeze.
        This is NOT a separate operation from re-eat. The re-eat cycle is:
          1. Learn new texts (the teaching)
          2. Formative assess (what changed? what survived?)
          3. Adjust seed_weights based on assessment (differentiated instruction)
          4. Re-freeze with adjusted weights (the new instruction level)
          5. Re-crystallize (the new test)

        Returns the formative result dict, or None if assessment unavailable.

        RTI: This is the progress monitoring probe. Run at each cycle.
        Hattie d=1.29. The mechanism that makes this the highest-effect
        intervention: the assessment CHANGES the instruction.
        """
        if not HAS_ASSESSMENT or FormativeAssessment is None:
            return None

        try:
            # Build the "current state" for comparison.
            # snapshot_from_engine produces the format FormativeAssessment expects:
            # grammar_presence, lexical_diversity, warmth_score, dimension_mass,
            # token_frequencies_top200, formation_names, crystal_count, etc.
            if snapshot_from_engine is not None:
                current_state = snapshot_from_engine(self)
            else:
                current_state = self._build_state_snapshot()

            # FormativeAssessment takes (current_state, previous_snapshot)
            # and its method is .assess(), not .run()
            fa = FormativeAssessment(current_state, self.current_snapshot or {})
            result: FormativeResult = fa.assess()

            # --- Adjust vocabulary based on what the data shows ---
            # result.recommendations contains per-term adjusted seed weights.
            # Demote inert seeds: canonical terms that never coupled with anything.
            # Promote emergent terms: corpus-specific terms with high coupling.
            # This is the differentiated instruction — change the teaching
            # based on what the learner is actually doing.
            if result.recommendations:
                # Merge adjustments into existing weights
                for term, weight in result.recommendations.items():
                    self._seed_weights[term] = weight

                demoted = sum(1 for w in result.recommendations.values() if w < 1.5)
                promoted = sum(1 for w in result.recommendations.values() if w > 2.5)
                if demoted or promoted:
                    import logging as _log; _log.getLogger(__name__).debug(f"  [formative] Adjusted: {demoted} demoted, {promoted} promoted")

            # Track R(n) — compression efficiency over time
            r_n = self._compute_r_n()
            self.r_n_history.append(r_n)

            # Update snapshot for next cycle's delta measurement
            self.current_snapshot = current_state

            # Log what survived, dissolved, emerged
            log_entry = {
                "type": "formative",
                "epoch": self.fish.epoch,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "r_n": r_n,
                "crystal_count": len(self.fish.crystals),
                "formation_count": len(self.formations),
                "vocab_size": len(self.fish.vocab),
            }

            # Include formative-specific tracking fields from FormativeResult
            if result.formations_survived is not None:
                log_entry["survived"] = result.formations_survived
            if result.formations_dissolved is not None:
                log_entry["dissolved"] = result.formations_dissolved
            if result.formations_emerged is not None:
                log_entry["emerged"] = result.formations_emerged
            if result.crystals_per_formation_delta is not None:
                # Not the change in "r_n" above, so not named as if it were (#41).
                log_entry["crystals_per_formation_delta"] = result.crystals_per_formation_delta
            if result.vocab_drift:
                log_entry["vocab_drift_top5"] = dict(
                    list(result.vocab_drift.items())[:5]
                )

            self.assessment_log.append(log_entry)
            self._save_assessment_state()

            import logging as _log; _log.getLogger(__name__).debug(f"  [formative] Epoch {self.fish.epoch}: R(n)={r_n:.4f}, "
                  f"{len(self.fish.crystals)}c, {len(self.formations)}f")
            return log_entry

        except Exception as e:
            import logging as _log; _log.getLogger(__name__).debug(f"[formative] Assessment failed: {e}")
            # Still track R(n) even if assessment module fails
            r_n = self._compute_r_n()
            self.r_n_history.append(r_n)
            return None

    def _build_state_snapshot(self) -> dict:
        """Capture current engine state for delta measurement.

        This is the "photograph" that formative assessment compares against.
        Contains everything needed to measure what changed between cycles.

        When snapshot_from_engine is available (assessment module loaded),
        prefer that — it produces the exact format FormativeAssessment expects.
        This fallback covers the case where assessment.py hasn't been imported.
        """
        formation_names = [f.name for f in self.formations]

        # Coupling statistics: mean and max gamma across all crystal pairs
        coupling_gammas = []
        for c in self.fish.crystals:
            for _, g in (c.couplings or []):
                coupling_gammas.append(g)

        # Token frequencies for vocab drift tracking
        token_freq = self.fish.live_vectorizer.token_counts
        top200 = dict(token_freq.most_common(200)) if token_freq else {}

        return {
            "epoch": self.fish.epoch,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "crystal_count": len(self.fish.crystals),
            "formation_count": len(self.formations),
            "formation_names": formation_names,
            "vocab": list(self.fish.vocab),
            "vocab_size": len(self.fish.vocab),
            "d": self.d,
            "doc_count": self.fish.live_vectorizer.doc_count,
            "mean_coupling": sum(coupling_gammas) / len(coupling_gammas) if coupling_gammas else 0.0,
            "max_coupling": max(coupling_gammas) if coupling_gammas else 0.0,
            "seed_weights": dict(self._seed_weights),
            "token_frequencies_top200": top200,
        }

    def _compute_r_n(self) -> float:
        """Compute R(n) — compression efficiency at current exchange count.

        R(n) = crystals_with_couplings / total_crystals.
        Higher means more of the corpus is interconnected — the fish
        is finding structure, not just storing fragments.

        This is a simple proxy. The full R(n) = k * log(n) + r from
        the paper requires tracking over multiple exchanges. We track
        the per-cycle value here; the curve emerges from r_n_history.
        """
        if not self.fish.crystals:
            return 0.0

        coupled = sum(1 for c in self.fish.crystals if c.couplings)
        total = len(self.fish.crystals)
        return coupled / total if total > 0 else 0.0

    # -------------------------------------------------------------------
    # SEED WEIGHT RESOLUTION
    # -------------------------------------------------------------------
    # The assessment sets per-term weights. get_vocab() takes a single
    # seed_weight float and a seed_terms frozenset. We bridge between
    # them: build a custom seed set from only the active terms, and
    # use the mean weight for the single-value parameter.
    #
    # This preserves the crystallizer_v3 API while letting assessment
    # tune which seeds matter. When get_vocab gains per-term weight
    # support, this adapter becomes a passthrough.

    def _candidate_vocab(self) -> List[str]:
        """The vocabulary the LEARNER would elect now. Returned, never assigned.

        In living_vocab mode the vocab is EXTENDED from the current basis vocab (existing
        terms keep their positions, new terms append) so the append-only promise survives
        adoption. Otherwise it is re-selected from scratch. Either way the statistics read
        are the learner's (``live_vectorizer``); the basis changes only in ``_adopt_basis``.
        """
        live = self.fish.live_vectorizer
        seed_terms, seed_weight = self._resolve_seed_terms()
        if self.fish.living_vocab:
            # Two doors (linafish#71, §TRADITIONAL.VS.EMERGING 2026-09-06): the
            # traditional top-`size` by lifetime standing, and the emerging door for
            # terms rising in the recent window. Append-only either way.
            live.track_emergence = True
            return live.extend_vocab(
                self.fish.vocab, size=self.vocab_size, d=self.d,
                seed_terms=seed_terms, seed_weight=seed_weight,
                emerging=True,
                emerge_min_recent=self.emerge_min_recent,
                emerge_min_ratio=self.emerge_min_ratio,
                emerge_limit=self.emerge_limit,
                protect=protected_vocab(),
            )
        return live.get_vocab(
            size=self.vocab_size, d=self.d,
            seed_terms=seed_terms, seed_weight=seed_weight,
            protect=protected_vocab(),
        )

    def _not_held(self, texts: List[str], speaker: Optional[str] = None) -> List[str]:
        """With dedupe on, drop texts the fish already holds: a duplicate must not feed the learner."""
        if not self.fish.dedupe:
            return texts
        from .crystallizer_v3 import _content_hash, _scrub_unencodable, clean_speaker
        speaker = clean_speaker(speaker)
        held = self.fish._seen_hashes
        return [t for t in texts if _content_hash(_scrub_unencodable(t), speaker) not in held]

    def _has_basis(self) -> bool:
        return bool(self.fish.frozen and self.fish.vocab)

    def _adopt_basis(self, candidate_vocab: List[str], reason: str,
                     drift: Optional[float] = None, revectorize: Optional[bool] = None) -> dict:
        """THE one primitive that changes the basis = (vocab, a snapshot of the statistics).

        Between adoptions every vector - stored, new, and query probe - is computed from the
        identical object, so exact self-recall is 1.0 by construction. Small fish (fewer than
        ``revec_sync_max`` crystals) are revectorized in the new basis on the spot; a large fish
        keeps its OLD basis and is marked ``vectors_stale`` instead (the O(N) cost is the
        user's to pay with ``linafish revectorize``, which does the adoption). ``revectorize`` forces either way (the
        full-rebuild verb passes False: it revectorizes itself).
        """
        f = self.fish
        n = len(f.crystals)
        if (revectorize is None and n >= self.revec_sync_max and reason != "first"
                and self._has_basis()):
            # A large fish keeps its OLD basis (vocab AND statistics) so nothing is buried: every
            # stored vector, new vector and probe still reads one object. It is flagged stale -
            # an adaptability lag, told to the user - and `linafish revectorize` does the adoption.
            f.vectors_stale = self._stale_record(reason, drift)
            f.last_drift_check_docs = f.live_vectorizer.doc_count
            f._save_state()
            return {"adopted": False, "epoch": f.epoch, "revectorized": False, "stale": True,
                    "drift": drift, "reason": reason, "failed": 0, "crystals_revectorized": 0}
        f.adopt_basis(candidate_vocab)
        f.last_drift_check_docs = f.live_vectorizer.doc_count
        do_revec = (n < self.revec_sync_max) if revectorize is None else bool(revectorize)
        revectorized = False
        failed = 0
        done = 0
        if n == 0:
            f.vectors_stale = None
        elif do_revec:
            res = self._revectorize_in_basis()
            failed = res["failed"]
            done = res["revectored"]
            revectorized = True
            f.vectors_stale = None if not failed else self._stale_record(
                f"{reason}: {failed} crystal(s) failed to revectorize", drift)
        elif revectorize is None:
            f.vectors_stale = self._stale_record(reason, drift)
        f._save_state()
        return {"adopted": True, "epoch": f.epoch, "revectorized": revectorized,
                "stale": bool(f.vectors_stale), "drift": drift, "reason": reason, "failed": failed,
                "crystals_revectorized": done}

    OUT_OF_STEP = "stored vectors do not match the basis"

    def _check_in_step(self, sample: int = 20, least: int = 5, floor: float = 0.9) -> None:
        """On load: are the stored vectors really in this fish's own basis? (#138)

        Every other path sets ``vectors_stale`` where the basis changes. A fish that was already
        out of step when it was opened had nothing to set it: it reported healthy while taste
        gave nearly the same crystals to any question. So measure it: vectorize a few stored
        texts again in the basis and compare with what is stored. In step, gamma is 1.0.

        Marks in memory only, never rewrites. Too few crystals to judge: no mark.
        """
        f = self.fish
        if f.vectors_stale or not self._has_basis():
            return
        cs = [c for c in f.crystals
              if c.text and c.source != ORIGIN_SOURCE and c.mi_vector and any(c.mi_vector)]
        step = max(1, len(cs) // sample)
        gammas = []
        for c in cs[::step][:sample]:
            try:
                fresh = f.vectorizer.mi_ache_vector(c.text, f.vocab)
                # All zeros against a stored vector that is not: the basis knows none of it
                # (an empty basis does this to every text). That is 0.0, not "cannot say".
                gammas.append(float(gamma(c.mi_vector, fresh)) if any(fresh) else 0.0)
            except Exception:
                continue
        if len(gammas) < least:
            return
        mid = sorted(gammas)[len(gammas) // 2]
        if mid < floor:
            f.vectors_stale = self._stale_record(self.OUT_OF_STEP, round(mid, 4))

    def _stale_record(self, reason: str, drift: Optional[float]) -> dict:
        from datetime import datetime, timezone
        return {"since_epoch": self.fish.epoch, "reason": reason,
                "at": datetime.now(timezone.utc).isoformat(),
                "crystals": len(self.fish.crystals), "drift": drift}

    def _ensure_basis(self) -> Optional[dict]:
        """Call after learn(): first election if the fish has no axes yet, else the gated drift check."""
        if not self._has_basis():
            return self._adopt_basis(self._candidate_vocab(), "first")
        return self._check_drift()

    def _check_drift(self) -> Optional[dict]:
        """Sampled self-gamma, gated by growth since the LAST CHECK. None when gated.

        Does the same text still land in the same place? Take K stored crystals, recompute each
        against the LEARNER's statistics and the vocabulary it would elect now, align the stored
        vector to that vocabulary by TOKEN, and take the mean gamma. This is the bug's own
        measurement, so it sees positional and statistical drift alike (a vocab-overlap metric
        is blind to the latter: ``linafish live`` kept positions and still scored 0/30).

        Gate: ``live.doc_count - fish.last_drift_check_docs`` (re-armed after every check, and by
        every adoption) must reach max(ramp, DRIFT_MIN_FRAC * basis docs); the ramp is
        min(DRIFT_MIN_DOCS, basis docs) so a young fish is checked at 2, 4, then every 8 docs.

        Below the floor: a small fish adopts (and revectorizes); a large one (>= revec_sync_max
        crystals) keeps its old basis and is flagged stale. A living fish grows its vocabulary AT
        adoption (append-only; per-eat growth buried old memories) - the floor stays the only trigger.
        """
        import math
        f = self.fish
        if f.vectors_stale and not (f.vectors_stale.get("reason") == self.OUT_OF_STEP
                                    and len(f.crystals) < self.revec_sync_max):
            return None          # the answer is already known and already told
        live, basis = f.live_vectorizer, f.vectorizer
        last = f.last_drift_check_docs if f.last_drift_check_docs is not None else basis.doc_count
        grown = live.doc_count - last
        gate_docs = min(self.drift_min_docs, max(1, basis.doc_count))
        frac_docs = math.ceil(self.drift_min_frac * basis.doc_count)
        if grown < max(gate_docs, frac_docs):
            return None
        f.last_drift_check_docs = live.doc_count      # re-arm: the next check waits for fresh growth
        cand = self._candidate_vocab()
        cs = [c for c in f.crystals if c.source != ORIGIN_SOURCE]
        # Novelty: tokens of the docs eaten since the last check that the basis never saw.
        seen = basis.token_counts
        tot = unseen = 0
        for c in cs[-max(1, grown):]:
            for t in basis.tokenize(c.text or ""):
                tot += 1
                if t not in seen:
                    unseen += 1
        novel = unseen / tot if tot else 0.0
        step = max(1, len(cs) // max(1, self.drift_sample))
        pos = {t: i for i, t in enumerate(f.vocab)}
        gammas = []
        for c in cs[0:len(cs):step][:self.drift_sample]:
            if not c.text or c.mi_vector is None or len(c.mi_vector) == 0:
                continue
            try:
                fresh = live.mi_ache_vector(c.text, cand)
                old = c.mi_vector
                aligned = [float(old[pos[t]]) if (t in pos and pos[t] < len(old)) else 0.0 for t in cand]
                gammas.append(float(gamma(aligned, fresh)))
            except Exception:
                continue
        if not gammas:
            import logging
            logging.getLogger(__name__).warning(
                "drift check: all %d sampled crystals were skipped (no text or empty vector); "
                "no self-gamma measured", min(len(cs), self.drift_sample))
            if novel < self.drift_novel:
                return None
        score = sum(gammas) / len(gammas) if gammas else 1.0
        out = {"checked": True, "drift": round(score, 4), "novel": round(novel, 4),
               "adopted": False, "stale": False}
        if score < self.drift_floor or novel >= self.drift_novel:
            reason = "drift" if score < self.drift_floor else "novel"
            res = self._adopt_basis(cand, reason, drift=round(score, 4))
            out.update(adopted=res["adopted"], stale=res["stale"], revectorized=res["revectorized"],
                       reason=reason, crystals_revectorized=res["crystals_revectorized"])
        return out

    # §TRADITIONAL.VS.EMERGING — the emerging door's three numbers. A term must have
    # been seen in >= emerge_min_recent recent docs (one-offs and hex debris never
    # qualify) at >= emerge_min_ratio times its lifetime rate (steady words never
    # qualify), and at most emerge_limit enter per rebuild.
    emerge_min_recent: float = 5.0
    emerge_min_ratio: float = 3.0
    emerge_limit: int = 5

    def enable_living_vocab(self):
        """Turn this fish's vocabulary living — append-only growth, durably."""
        self.fish.living_vocab = True
        self.fish.live_vectorizer.track_emergence = True
        self._save_state()

    def seal(self):
        """Seal the fish — the deliberate final freeze at cessation.

        Records the moment and halts all future growth. A sealed fish
        is left exactly as it was; nothing is re-vectorized. The
        unified-lens edition (revectorize_all) remains available later
        as a separate, deliberate act — seal never forces it.

        Idempotent: cessation happens once. Sealing an already-sealed
        fish is a no-op — the original `sealed_at` moment is preserved.
        """
        if self.fish.sealed:
            return
        from datetime import datetime, timezone
        self.fish.sealed = True
        self.fish.sealed_at = datetime.now(timezone.utc).isoformat()
        self._save_state()

    def _resolve_seed_terms(self):
        """Return (seed_terms, seed_weight) for get_vocab() call.

        If assessment has set per-term weights, filter to active seeds
        (weight > 0.5) and compute mean weight for the API.
        Otherwise, fall back to CANONICAL_SEED_SET with flat 2.0.
        """
        if not self._seed_weights:
            # No assessment data — use defaults
            if self.seed_grammar:
                return CANONICAL_SEED_SET, 2.0
            return None, 2.0

        # Filter to active seeds only
        active = {term for term, w in self._seed_weights.items() if w > 0.5}
        if not active:
            # Assessment says no seeds are useful — respect that
            return None, 2.0

        # Mean weight of active seeds
        weights = [self._seed_weights[t] for t in active]
        mean_w = sum(weights) / len(weights) if weights else 2.0

        return frozenset(active), mean_w

    # -------------------------------------------------------------------
    # ASSESSMENT STATE PERSISTENCE
    # -------------------------------------------------------------------

    def _save_assessment_state(self):
        """Persist assessment state to disk alongside fish state."""
        state = {
            "assessment_log": self.assessment_log,
            "current_snapshot": self.current_snapshot,
            "r_n_history": self.r_n_history,
            "seed_weights": self._seed_weights,
            "pre_assessed": self._pre_assessed,
        }
        path = self.state_dir / f"{self.name}_assessment.json"
        try:
            path.write_text(json.dumps(state, indent=2, default=str), encoding="utf-8")
        except Exception as e:
            import logging as _log; _log.getLogger(__name__).debug(f"[assessment] Failed to save state: {e}")

    def _load_assessment_state(self):
        """Load persisted assessment state if it exists."""
        path = self.state_dir / f"{self.name}_assessment.json"
        if not path.exists():
            return

        try:
            state = json.loads(path.read_text(encoding="utf-8"))
            self.assessment_log = state.get("assessment_log", [])
            self.current_snapshot = state.get("current_snapshot")
            self.r_n_history = state.get("r_n_history", [])
            self._seed_weights = state.get("seed_weights", {})
            self._pre_assessed = state.get("pre_assessed", False)
        except Exception as e:
            import logging as _log; _log.getLogger(__name__).debug(f"[assessment] Failed to load state: {e}")

    # -------------------------------------------------------------------
    # GIT
    # -------------------------------------------------------------------

    def _git_init(self):
        """Initialize git in the state directory if not already a repo."""
        git_dir = self.state_dir / ".git"
        if not git_dir.exists():
            try:
                subprocess.run(
                    ["git", "init"], cwd=str(self.state_dir),
                    capture_output=True, timeout=10,
                )
                gitignore = self.state_dir / ".gitignore"
                if not gitignore.exists():
                    gitignore.write_text("*.tmp\n*.lock\n*.bak-*\n", encoding="utf-8")
                    self._git_commit("Initialize fish repository")
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass

    # Signatures of git failures already reported, so a persistently broken
    # repo warns once per process instead of once per eat. Class-level on
    # purpose: short-lived CLI engines in a loop should stay quiet too.
    _git_warned: set = set()
    _degraded_warned: set = set()

    # Seconds for `git add` / `git commit`. Hashing a large fish on a busy disk
    # can pass the 10s default. Add plus commit must still fit inside a
    # supervisor's stop window (systemd's default is 90s).
    _GIT_WRITE_TIMEOUT = 30

    def _git_commit(self, message: str = "Fish updated") -> bool:
        """Commit current state to git. Returns True iff a commit was made.

        Never raises — a broken git must not take down an eat — but never
        hides a real failure either. A commit that fails silently is worse
        than having no git at all: the fish *looks* versioned and isn't, so
        history/diff/revert/session all quietly become no-ops.

        (2026-07-31: an unset committer identity killed every commit in a
        state dir for three weeks. Nothing said a word. Hence the noise.)

        "Nothing to commit" is not a failure — an idle fish is the common
        case and stays silent.
        """
        rc, _, err = self._git_run("add", "-A", timeout=self._GIT_WRITE_TIMEOUT)
        if rc != 0:
            self._git_warn("add", err)
            return False

        rc, out, err = self._git_run(
            "commit", "-m", message, "--allow-empty-message",
            timeout=self._GIT_WRITE_TIMEOUT,
        )
        if rc == 0:
            return True

        # git reports "nothing to commit" on stdout, not stderr.
        blob = f"{out}\n{err}".lower()

        # A fish repo is an internal ledger; its commits must not depend on
        # the OPERATOR having a global git identity. That dependency killed
        # every commit in a state dir for three weeks in July (warned, but
        # only warned) and turned the sealing-commit tests red on every CI
        # runner from the day they were written. Self-heal locally and retry
        # once — boxes with a real identity never reach this branch.
        if "please tell me who you are" in blob or "committer identity" in blob:
            self._git_run("config", "user.name", "linafish")
            self._git_run("config", "user.email", "fish@localhost")
            rc, out, err = self._git_run(
                "commit", "-m", message, "--allow-empty-message",
                timeout=self._GIT_WRITE_TIMEOUT,
            )
            if rc == 0:
                return True
            blob = f"{out}\n{err}".lower()
        if any(s in blob for s in (
            "nothing to commit",
            "nothing added to commit",
            "no changes added to commit",
            "working tree clean",
        )):
            return False

        self._git_warn("commit", err or out)
        return False

    def _warn_once(self, key: tuple, msg: str) -> None:
        """Log a degraded-organ warning once per signature (class-level, like _git_warned). ASCII only."""
        key = (str(self.state_dir),) + tuple(key)
        if key in self._degraded_warned:
            return
        self._degraded_warned.add(key)
        import logging as _log
        _log.getLogger(__name__).warning(msg)

    def _check_repersist(self, n: int, k: int) -> bool:
        """Read repersist_tail's verdict. True = all k lines reached disk. Never raises, never retries (the
        crystal itself is already durable via _persist_crystal)."""
        if n == k:
            return True
        reason = getattr(self.fish, "_last_repersist_reason", None) or "unknown"
        self.degraded["repersist_tail"] += 1
        self._warn_once(("repersist_tail", reason),
                        f"[linafish] repersist_tail wrote {n}/{k} lines ({reason}) in {self.state_dir} -- "
                        f"formation/couplings for the newest crystals reach disk only on the next full rewrite")
        return False

    def _git_warn(self, op: str, detail: str) -> None:
        """Report a git failure once per (state dir, op, reason)."""
        detail = (detail or "unknown error").strip()
        first = detail.splitlines()[0] if detail else "unknown error"
        key = (str(self.state_dir), op, first)
        if key in self._git_warned:
            return
        self._git_warned.add(key)

        hint = ""
        low = detail.lower()
        if "identity" in low or "please tell me who you are" in low:
            hint = (
                "\n  fix: git -C "
                f'"{self.state_dir}" config user.email "you@example.com"'
                "\n       git -C "
                f'"{self.state_dir}" config user.name "Your Name"'
            )
        elif "git not available" in low:
            hint = "\n  fix: install git, or the fish keeps no history."
        elif "timed out" in low:
            hint = "\n  fix: check for a stale .git/index.lock, or a slow/network state dir."
        elif "index.lock" in low:
            hint = "\n  fix: another git process is running, or remove .git/index.lock"

        # ASCII only — this lands on cp1252 consoles that mangle em-dashes.
        # logging, not print: daemons run windowless (no stderr anyone reads),
        # and logging's lastResort handler still writes WARNING to stderr when
        # nothing else is configured, so the CLI stays loud either way.
        import logging as _log
        _log.getLogger(__name__).warning(
            "[linafish] git %s FAILED in %s -- this fish is NOT being "
            "versioned; history/diff/revert/session will be empty.\n  %s%s",
            op, self.state_dir, first, hint,
        )

    def _git_run(self, *args, **kwargs):
        """Run a git command in the state directory. Returns (returncode, stdout, stderr).

        Forces utf-8 decoding with errors='replace' — Windows default is cp1252,
        which crashes on git output containing bytes outside that codepage (common
        in fish.md crystal text). Also guards against None stdout/stderr.

        On timeout git gets SIGTERM and a few seconds before SIGKILL.
        subprocess.run() goes straight to SIGKILL, and a killed `git add`
        leaves .git/index.lock behind, which fails every later commit.
        """
        try:
            with subprocess.Popen(
                ["git"] + list(args), cwd=str(self.state_dir),
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                encoding="utf-8", errors="replace",
            ) as proc:
                try:
                    out, err = proc.communicate(
                        timeout=kwargs.get("timeout", 10))
                except BaseException:
                    # wait(), not communicate(): a grandchild (filter, hook)
                    # can hold the pipes open after git itself has gone.
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    raise
            return proc.returncode, (out or "").strip(), (err or "").strip()
        except FileNotFoundError:
            return -1, "", "git not available"
        except subprocess.TimeoutExpired:
            # Distinct from "not installed" — git IS here but hung (stale
            # index.lock, huge repo, network-backed state dir). Callers
            # surface this text to users; telling them to install git
            # when git is running would send them the wrong way.
            return -1, "", (
                f"git timed out after {kwargs.get('timeout', 10)}s: "
                f"git {' '.join(args)}"
            )

    def flush_commit(self, message: str = "daemon flush — periodic commit"):
        """Force a commit regardless of policy. For long-running daemons
        (HTTP / converse) that don't call session_end on graceful shutdown.

        Called from signal handlers (SIGTERM/SIGINT) registered by
        serve_http and serve_converse so SIGTERM produces a final
        rollback point even between periodic-commit boundaries. Hard
        kills (SIGKILL, OOM) skip this — eats since the last periodic
        commit are still on disk in JSONL but uncaptured in the
        state-dir git log.
        """
        self._git_commit(message)

    def finish_shutdown(self, message: str) -> None:
        """End a daemon from its signal handler (main thread): save, commit, exit.

        Two cases when a save is already running:
          - on THIS thread (the signal interrupted it): return, and let that
            save's finally-block commit and exit. Waiting would deadlock.
          - on a WORKER (flush timer, request, maintenance): wait for it here.
            Until 2026-12 this case was deferred too, and the worker's
            sys.exit() ended only the worker, so the server ran on until the
            supervisor killed it.
        A worker save that failed leaves a torn tree: exit 1, commit nothing.
        """
        self._shutdown_pending = True
        if self._save_in_progress and self._save_thread == threading.get_ident():
            return
        with self._eat_lock:
            while self._save_in_progress:      # a save made without the writer lock
                time.sleep(0.05)
            if self._shutdown_save_failed:
                print("save failed during shutdown — skipping commit to avoid "
                      "torn-state capture", file=sys.stderr)
                sys.exit(1)
            try:
                self.flush()
                self.flush_commit(message)
            except Exception as e:
                print(f"flush_commit failed on shutdown: {e}", file=sys.stderr)
            sys.exit(0)

    def flush(self, commit: Optional[bool] = None) -> bool:
        """Force the deferred full save (eat-latency fix, runbook
        fish_engine_eat_latency_root_fix_2026-06-20).

        Daemons run eat() with ``save_state_every_n_eats`` > 1 so the O(N)
        fish.md/codebook serialization stays off the request path; this
        drives that save on a background timer and at graceful shutdown.

        No-op (returns False) when no eats are pending since the last save,
        so an idle daemon's timer doesn't pointlessly re-serialize an
        unchanged corpus, and so it never regresses an up-to-date fish.md.
        Crystal durability does NOT depend on this — every eat already
        appended to the JSONL via _persist_crystal.

        commit: passed through to _save_state (True forces a git commit).
        Returns True iff a save was performed.
        """
        with self._eat_lock:
            if self._eat_count_since_save == 0:
                return False
            self._save_state(commit=commit)
            self._eat_count_since_save = 0
            return True

    # -------------------------------------------------------------------
    # EPISODIC RECALL — moment-with-context (Cal SPEC_v0.2, arena-engine#21)
    # -------------------------------------------------------------------

    def _rebuild_episode_index(self) -> None:
        """Build the episode index from the crystal scan (authoritative).

        Groups every crystal carrying an episode_id, orders each group by
        episode_seq (None sorts last, stably), and records the ordered
        crystal-id list. Run at __init__ and after a full re-eat. Crystals
        are the source of truth, so this can never drift from disk.
        """
        groups: Dict[str, list] = {}
        for c in self.fish.crystals:
            eid = getattr(c, "episode_id", None)
            if eid is None:
                continue
            groups.setdefault(eid, []).append(c)

        index: Dict[str, dict] = {}
        for eid, crystals in groups.items():
            crystals.sort(key=lambda c: (c.episode_seq is None,
                                         c.episode_seq if c.episode_seq is not None else 0))
            first = crystals[0]
            index[eid] = {
                "episode_id": eid,
                "episode_kind": getattr(first, "episode_kind", None) or "unknown",
                "created_at": episodic._crystal_ts(first),
                "last_updated": episodic._crystal_ts(crystals[-1]),
                "ordered_crystal_ids": [c.id for c in crystals],
                "source_pointer": eid,
            }
        self.episode_index = index

    def _index_episode_crystal(self, crystal) -> None:
        """Append a freshly-eaten crystal to its episode in the in-memory
        index, creating the entry if new (spec §5.3 maintenance protocol)."""
        eid = crystal.episode_id
        ts = episodic._crystal_ts(crystal)
        entry = self.episode_index.get(eid)
        if entry is None:
            self.episode_index[eid] = {
                "episode_id": eid,
                "episode_kind": getattr(crystal, "episode_kind", None) or "unknown",
                "created_at": ts,
                "last_updated": ts,
                "ordered_crystal_ids": [crystal.id],
                "source_pointer": eid,
            }
        else:
            if crystal.id not in entry["ordered_crystal_ids"]:
                entry["ordered_crystal_ids"].append(crystal.id)
            entry["last_updated"] = ts

    def _persist_episode_index(self) -> None:
        """Write the episode index to <fish>_episodes.jsonl (one record per
        episode). Small (episodes << crystals) — called from _save_state, not
        the per-eat hot path."""
        path = getattr(self, "_episodes_path", None)
        if path is None:
            return
        try:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(path.suffix + ".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                for entry in self.episode_index.values():
                    f.write(json.dumps(entry, default=str) + "\n")
            os.replace(tmp, path)
        except Exception as e:  # never let index persistence break a save
            print(f"episode index persist failed: {e}", file=sys.stderr)

    def _pivot_crystals(self, text: str, top: int = 5,
                        min_gamma: float = 0.0):
        """Rank crystals by semantic gamma against the query, returning the
        top (gamma, crystal) pairs. Reuses the match()/taste() vectorize +
        gamma machinery; the threshold is a low floor so small corpora and
        episodic walks aren't starved by match()'s hard 0.4 cutoff."""
        if not self.fish.crystals or not self.fish.frozen:
            return []
        probe = v3_crystallize(text, self.fish.vectorizer,
                               source="query", vocab=self.fish.vocab)
        if not probe or not probe.mi_vector:
            return []
        scores = []
        crystals = self.fish.crystals
        for i, g in gamma_scan(probe.mi_vector,
                               [c.mi_vector if c.mi_vector else c.resonance for c in crystals], min_gamma):
            scores.append((g, crystals[i]))
        scores.sort(key=lambda x: x[0], reverse=True)
        return scores[:top]

    def recall_episodic(self, text: str, k: int = 5,
                        max_before: int = 5, max_after: int = 5,
                        time_horizon_sec: int = 86400,
                        include_source: bool = False,
                        min_gamma: float = 0.0,
                        weights: Optional[dict] = None) -> List[EpisodicMoment]:
        """Moment-with-context retrieval (spec §6-§8).

        Semantic query -> top-k pivot crystals -> walk each pivot's episode
        for before/after context -> dedup pivots sharing an episode (walk from
        the earliest) -> score + rank. Pivots with no episode return orphan
        moments so legacy fish still answer (degraded, not broken).
        Returns EpisodicMoment objects; the HTTP layer serializes via
        to_dict().
        """
        from datetime import datetime, timezone

        pivots = self._pivot_crystals(text, top=k, min_gamma=min_gamma)
        if not pivots:
            return []

        crystal_by_id = {c.id: c for c in self.fish.crystals}
        now = datetime.now(timezone.utc)

        # Group non-orphan pivots by episode for dedup; orphans stand alone.
        by_episode: Dict[str, list] = {}
        orphans = []
        for g, p in pivots:
            eid = getattr(p, "episode_id", None)
            if eid and eid in self.episode_index:
                by_episode.setdefault(eid, []).append((g, p))
            else:
                orphans.append((g, p))

        moments: List[EpisodicMoment] = []

        for eid, group in by_episode.items():
            # Walk from the EARLIEST pivot (lowest episode_seq) so before/after
            # preserves the chronological start of the matched region (spec §7).
            group.sort(key=lambda gp: (gp[1].episode_seq is None,
                                       gp[1].episode_seq if gp[1].episode_seq is not None else 0))
            best_gamma = max(g for g, _ in group)
            earliest = group[0][1]
            episode = load_episode(eid, self.episode_index, crystal_by_id)
            moment = episodic_walk(earliest, episode, max_before=max_before,
                                   max_after=max_after,
                                   time_horizon_sec=time_horizon_sec)
            # All matched pivots in this episode, in seq order.
            moment.pivots = [p for _, p in group]
            score_moment(moment, pivot_gamma=best_gamma, now=now, weights=weights)
            if include_source:
                assemble_source_excerpt(moment)
            moments.append(moment)

        for g, p in orphans:
            moment = episodic_walk(p, None)
            score_moment(moment, pivot_gamma=g, now=now, weights=weights)
            if include_source:
                assemble_source_excerpt(moment)
            moments.append(moment)

        moments.sort(key=lambda m: m.relevance, reverse=True)
        return moments

    def get_episode_source(self, episode_id: str):
        """Return an episode's source as a ChainSource, assembled from its
        crystals, or None if the episode isn't indexed (spec §4.3 / §8
        /moment).

        THIS IS NOT GUARANTEED COMPLETE, and the docstring that used to
        stand here said it was. It read: the source is assembled from
        crystal ``text``, "which the crystallizer stores untruncated
        (MAX_CRYSTAL_TEXT)", so the spec's separate append-only
        ``*_sources.jsonl`` store is redundant — and "if crystal truncation
        returns, the persisted ChainSource store becomes the v2 fallback."

        Every step of that was false. ``MAX_CRYSTAL_TEXT`` (32768) is the
        truncation, not evidence against it (crystallizer_v3.py:1019); the
        bloat concern applies exactly when a crystal is over the cap; and
        truncation never left, so the stated trigger for building the v2
        store has been met continuously. Measured across the federation
        2026-08-01, every live fish's longest crystal is exactly 32768 chars
        and no ``*_sources.jsonl`` exists anywhere. See issue #45.

        So: this is still the highest-fidelity content surface available, but
        "highest available" is not "complete". When any constituent crystal
        sits at the cap, its text was cut at ingest and the remainder is not
        in the crystal store, not in a sources file, and not recoverable
        here. That case is now REPORTED rather than presented as whole —
        ``metadata["complete"]`` is False and ``at_cap_crystal_count`` says
        how many. Detection is by length, because crystals carry no
        truncation flag; a crystal that is naturally exactly 32768 chars
        reads as at-cap, which is why the field is named for what is
        measured rather than what is inferred.

        The real repair is the v2 ChainSource store (#45 option 2), which is
        a design decision and not this method's to make. Re-ingest is the
        only thing that recovers text already lost.

        The caller (/moment) gates this behind opt-in config + ACL.
        """
        crystal_by_id = {c.id: c for c in self.fish.crystals}
        episode = load_episode(episode_id, self.episode_index, crystal_by_id)
        if episode is None:
            return None
        texts = [(getattr(c, "text", "") or "") for c in episode]
        full_text = "\n\n".join(texts)
        at_cap = sum(1 for t in texts
                     if MAX_CRYSTAL_TEXT and len(t) >= MAX_CRYSTAL_TEXT)
        entry = self.episode_index.get(episode_id, {})
        metadata = {
            "crystal_count": len(episode),
            "source_pointer": entry.get("source_pointer", episode_id),
            "complete": at_cap == 0,
            "at_cap_crystal_count": at_cap,
            "max_crystal_text": MAX_CRYSTAL_TEXT,
        }
        if at_cap:
            metadata["fidelity_warning"] = (
                f"{at_cap} of {len(episode)} crystals are at the "
                f"{MAX_CRYSTAL_TEXT}-char cap and were truncated at ingest. "
                "The dropped text is not recoverable from this fish; only "
                "re-ingesting the source restores it (see issue #45)."
            )
        return episodic.ChainSource(
            episode_id=episode_id,
            episode_kind=entry.get("episode_kind", "unknown"),
            created_at=entry.get("created_at") or "",
            full_text=full_text,
            metadata=metadata,
        )

    # -------------------------------------------------------------------
    # MEDITATE — the superthink verb (docs/session-instrument/meditate.md)
    # -------------------------------------------------------------------

    def meditate(self, theme: str, depth: str = "balanced", top: int = 5,
                 time_window_days: Optional[float] = None,
                 dormancy: bool = False,
                 dormancy_threshold_days: float = 30.0,
                 summarizer=None, weights: Optional[dict] = None,
                 min_gamma: float = 0.0) -> dict:
        """Bubble up real material from the fish on a theme — mechanically.

        The fish is the voice; this makes consulting it a first-class verb. No
        performed reflection, no confabulation: it surfaces actual crystals,
        formations, and signals, or it surfaces nothing. Verifiable, not faith.

        Modifiers (meditate.md):
        - content: ``theme`` drives the surfacing query.
        - time: ``time_window_days`` keeps only recent material; ``dormancy``
          instead surfaces QUIET material (older than dormancy_threshold_days)
          still matching the theme — the re-touching / rediscovery signal.
        - model scaling: ``depth`` = "fast" (surface only) | "balanced"
          (+ whisper + emergence phase) | "deep" (+ co-access neighbors +
          feedback load-bearing). Cost scales with depth; cheapest by default.

        linafish stays model-agnostic: prose framing is a pluggable
        ``summarizer(result_dict) -> str`` the caller supplies. Without it,
        meditate returns the structured surfaced material only.
        """
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        depth = depth if depth in ("fast", "balanced", "deep") else "balanced"

        result = {"theme": theme, "depth": depth, "surfaced": [], "count": 0}

        # --- surface: pivots by semantic gamma (reuse the recall core) ---
        # Pull a wider candidate set so time/dormancy filtering still has
        # `top` to show.
        candidates = self._pivot_crystals(theme, top=max(top * 4, top),
                                          min_gamma=min_gamma)

        def _age_days(c):
            ts = episodic._parse_ts(episodic._crystal_ts(c))
            if ts is None:
                return None
            return max(0.0, (now - ts).total_seconds() / 86400.0)

        surfaced = []
        for g, c in candidates:
            age = _age_days(c)
            if dormancy:
                if age is None or age < dormancy_threshold_days:
                    continue
                why = f"quiet {int(age)}d, matches theme (gamma={g:.3f})"
            elif time_window_days is not None:
                if age is None or age > time_window_days:
                    continue
                why = f"within {int(time_window_days)}d, matches theme (gamma={g:.3f})"
            else:
                why = f"matches theme (gamma={g:.3f})"
            text = (getattr(c, "text", "") or "").strip()
            surfaced.append({
                "id": c.id,
                "source": getattr(c, "source", ""),
                "text": text[:300],
                "gamma": round(g, 4),
                "formation": getattr(c, "formation", None),
                "age_days": round(age, 1) if age is not None else None,
                "why": why,
            })
            if len(surfaced) >= top:
                break

        result["surfaced"] = surfaced
        result["count"] = len(surfaced)

        # --- balanced: whisper (surprising-not-obvious) + emergence phase ---
        if depth in ("balanced", "deep"):
            result["whisper"] = self._meditate_whisper()
            try:
                result["emergence"] = self._check_emergence()
            except Exception:
                result["emergence"] = None

        # --- deep: co-access neighbors + feedback load-bearing ---
        if depth == "deep":
            result["co_access"] = self._meditate_co_access(surfaced, top=3)
            result["load_bearing"] = self._meditate_load_bearing(top=5)

        # --- model-agnostic prose framing (pluggable, caller-supplied) ---
        if summarizer is not None:
            try:
                result["meditation"] = summarizer(result)
            except Exception as e:
                result["meditation_error"] = str(e)

        return result

    def _meditate_whisper(self) -> Optional[dict]:
        """The quiet-but-mattering formation — third-strongest by rank, like
        cmd_whisper. Surprising, not the obvious biggest."""
        if not self.formations:
            return None
        ranked = sorted(self.formations, key=formation_rank_key, reverse=True)
        f = ranked[2] if len(ranked) >= 3 else ranked[-1]
        return {
            "formation": f.name,
            "interpretation": interpret_formation(f),
            "representative": (f.representative_text or "")[:200].strip(),
            "crystal_count": f.crystal_count,
        }

    def _meditate_co_access(self, surfaced: list, top: int = 3) -> list:
        """Co-access walk: follow each surfaced crystal's couplings to its
        strongest related crystals (the superglyph-adjacent material)."""
        by_id = {c.id: c for c in self.fish.crystals}
        out = []
        for item in surfaced:
            c = by_id.get(item["id"])
            if c is None or not getattr(c, "couplings", None):
                continue
            related = sorted(c.couplings, key=lambda t: t[1], reverse=True)[:top]
            edges = []
            for rid, g in related:
                rc = by_id.get(rid)
                if rc is None:
                    continue
                edges.append({
                    "id": rid,
                    "gamma": round(g, 4),
                    "text": (getattr(rc, "text", "") or "").strip()[:160],
                })
            if edges:
                out.append({"from_id": c.id, "related": edges})
        return out

    def _meditate_load_bearing(self, top: int = 5) -> list:
        """Formations that have earned their weight through use — the feedback
        loop's record of what actually gets reached for."""
        fb = getattr(self, "feedback", None)
        if fb is None or not getattr(fb, "usage", None):
            return []
        items = sorted(
            fb.usage.items(),
            key=lambda kv: kv[1].get("weight_modifier", 1.0),
            reverse=True,
        )
        return [{
            "formation": name,
            "weight_modifier": round(entry.get("weight_modifier", 1.0), 3),
            "hits": entry.get("hits", 0),
        } for name, entry in items[:top] if entry.get("hits", 0) > 0]

    def session_start(self, name: str = ""):
        """Start a session branch. Returns branch name."""
        if not name:
            from datetime import date
            name = f"session-{date.today().isoformat()}"
        self._git_commit("pre-session checkpoint")
        rc, out, err = self._git_run("checkout", "-b", name)
        if rc != 0:
            return {"success": False, "error": err}
        return {"success": True, "branch": name}

    def session_end(self):
        """End current session — merge branch to main/master."""
        rc, branch, _ = self._git_run("branch", "--show-current")
        if rc != 0 or branch in ("main", "master", ""):
            return {"success": False, "error": f"Not on a session branch (current: {branch})"}
        self._git_commit(f"session end: {branch}")
        # Find the default branch
        for default in ("main", "master"):
            rc2, _, _ = self._git_run("rev-parse", "--verify", default)
            if rc2 == 0:
                self._git_run("checkout", default)
                rc3, out, err = self._git_run("merge", branch, "--no-edit")
                if rc3 != 0:
                    return {"success": False, "error": f"Merge conflict: {err}"}
                return {"success": True, "merged": branch, "into": default}
        return {"success": False, "error": "No main/master branch found"}

    def session_status(self):
        """Get current session state."""
        rc, branch, _ = self._git_run("branch", "--show-current")
        rc2, log, _ = self._git_run("log", "--oneline", "-10")
        total = len(self.fish.crystals)
        fcount = len(self.formations)
        return {
            "branch": branch if rc == 0 else "unknown",
            "is_session": branch.startswith("session-") if rc == 0 else False,
            "crystals": total,
            "formations": fcount,
            "recent_commits": log.split("\n") if log else [],
        }

    def history(self, count: int = 20):
        """Get git log as session history."""
        rc, out, _ = self._git_run("log", f"--oneline", f"-{count}")
        if rc != 0:
            return []
        return out.split("\n") if out else []

    def diff(self, ref: str = "HEAD~1"):
        """Show what changed since a reference point."""
        # Get fish.md diff (human-readable)
        rc, out, _ = self._git_run("diff", ref, "--", f"{self.name}.fish.md")
        # Get crystal count diff
        rc2, stat, _ = self._git_run("diff", "--stat", ref)
        return {"fish_diff": out, "stat": stat}

    def revert_preview(self, ref: str = "HEAD") -> dict:
        """Measure what ``revert(ref)`` would drop: {subject, crystals_removed,
        crystals_total, error}. Net lines added (added - deleted) in that commit
        are what the revert removes: a +N -N rewrite (revectorize/compact) removes
        none; a root commit removes everything."""
        total = len(self.fish.crystals)
        rc, subj, err = self._git_run("log", "-1", "--format=%s", ref)
        if rc != 0:
            return {"subject": "", "crystals_removed": None, "crystals_total": total,
                    "error": (err or "git log failed").strip().splitlines()[0] if (err or "").strip() else "git log failed"}
        fname = f"{self.name}_crystals.jsonl"
        rc2, _, _ = self._git_run("rev-parse", "--verify", "--quiet", f"{ref}~1")
        if rc2 != 0:
            return {"subject": subj.strip(), "crystals_removed": total,
                    "crystals_total": total, "error": None}
        rc3, num, err3 = self._git_run("diff", "--numstat", f"{ref}~1", ref, "--", fname)
        if rc3 != 0:
            return {"subject": subj.strip(), "crystals_removed": None, "crystals_total": total,
                    "error": (err3 or "git diff failed").strip().splitlines()[0] if (err3 or "").strip() else "git diff failed"}
        removed = 0
        for line in (num or "").splitlines():
            parts = line.split("\t")
            if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():  # "-\t-" = binary, skip
                removed += int(parts[0]) - int(parts[1])
        removed = max(0, removed)
        return {"subject": subj.strip(), "crystals_removed": removed,
                "crystals_total": total, "error": None}

    def revert(self, ref: str = "HEAD"):
        """Revert to a previous state."""
        rc, out, err = self._git_run("revert", ref, "--no-edit")
        if rc != 0:
            return {"success": False, "error": err}
        return {"success": True, "reverted": ref}

    # -------------------------------------------------------------------
    # LOAD / SAVE
    # -------------------------------------------------------------------

    def _load_fish_md(self):
        """Load formations and summary metadata from existing fish.md.

        Rebuilds formations from loaded crystals and restores
        ``docs_ingested`` from the FISH_STATE JSON block at the bottom
        of fish.md. Without the metadata restore, ``docs_ingested``
        resets to zero on every reload, so display strings like
        ``N crystals from M documents`` drop M and R(n) computation
        loses its document-count denominator across sessions.
        """
        if not (self.fish_file.exists() and self.fish.crystals):
            return
        self.rebuild_formations()

        try:
            text = self.fish_file.read_text(encoding="utf-8")
            match = re.search(
                r"<!-- FISH_STATE.*?-->\s*<!--\s*(\{.*?\})\s*-->",
                text,
                re.DOTALL,
            )
            if match:
                state = json.loads(match.group(1))
                if isinstance(state, dict):
                    docs = state.get("docs_ingested")
                    if isinstance(docs, int) and docs >= 0:
                        self.docs_ingested = docs
        except (OSError, json.JSONDecodeError):
            # Best-effort: a missing or malformed FISH_STATE block is
            # not fatal. _save_state rewrites a fresh block next save.
            pass

        import logging as _log
        _log.getLogger(__name__).debug(
            f"Loaded {len(self.fish.crystals)} crystals, "
            f"{len(self.formations)} formations, "
            f"docs_ingested={self.docs_ingested}"
        )

    def reindex_formations(self):
        """Rebuild ``formation_index`` from the current crystal list.

        No-op unless ``addressed_formations`` is on. Cost is O(N): about 2s
        for 24K crystals, measured 2026-12-19.

        Called at construction so an engine opened against an already-
        migrated state dir doesn't report "0 formations" until its next
        eat() — downstream read-only consumers (gardener, /pfc,
        fish_taste_anchor) would otherwise see an empty index.

        It is also the repair for any path that installs crystals WITHOUT
        going through eat(). In addressed mode the index is maintained
        incrementally by ``_file_into_formation`` on each eat, and
        ``rebuild_formations`` is only a publication step that copies the
        index into ``self.formations``. So a caller that assigns
        ``fish.crystals`` wholesale and then calls ``rebuild_formations``
        publishes an index nothing ever filled, and gets zero formations
        from a full corpus — which is exactly what quickstart.go's batch
        path did for every corpus at or above its batch threshold. Assign
        crystals, call this, THEN call rebuild_formations.
        """
        if not (self.addressed_formations and self.fish.crystals):
            return
        from .formations import formation_address as _fa
        self.formation_index = {}
        for c in self.fish.crystals:
            # Protected crystals (crystal-zero / origin provenance) keep the
            # formation they were saved with (e.g. ORIGIN_FORMATION) and stay
            # OUT of the addressed-formation index — they are provenance, not
            # cognitive content. set_origin()'s contract requires
            # formation-filing code (this loop IS such code) to skip them:
            # crystal-zero has empty vectors, so without this skip it
            # re-addresses to "UNKNOWN" on every reload and its
            # "DO NOT DEPRECATE" text can surface as a formation's
            # representative_text via /pfc. (1.6.0 cold-eye finding.)
            if getattr(c, 'protected', False):
                continue
            addr = _fa(
                cognitive_vector=getattr(c, 'cognitive_vector', None),
                resonance=getattr(c, 'resonance', None),
                keywords=getattr(c, 'keywords', None),
            )
            c.formation = addr
            f = self.formation_index.get(addr)
            if f is None:
                f = Formation(
                    id=len(self.formation_index),
                    name=addr, keywords=[], member_ids=[],
                    centroid=[0.0] * 8, representative_text="",
                    crystal_count=0, cognitive_centroid=[0.0] * 8,
                )
                self.formation_index[addr] = f
            f.member_ids.append(c.id)
            f.update_with(c)
        self.formations = list(self.formation_index.values())

    def rebuild_formations(self):
        """Detect formations from current crystals.

        Public entry point for reconstituting formations after a
        batch load or after external mutation of ``self.fish.crystals``.
        Also fires the Level 4 metabolic learning loop
        (``teach_from_formations``) so formation memory stays in sync
        with whatever is on disk.

        The legacy ``_rebuild_formations`` name is preserved as an
        alias below the method body for backward compatibility with
        extension code that may call the private name.
        """
        crystals = self.fish.crystals
        if len(crystals) < 2:
            self.formations = []
            return

        # Ensure crystals have resonance vectors for formation detection
        for c in crystals:
            if not c.resonance and c.mi_vector:
                c.resonance = c.mi_vector

        # §RECOUPLE.IN.PLACE addressed-formations path: when the engine
        # was constructed with addressed_formations=True, formations are
        # maintained incrementally via _file_into_formation() on every
        # eat(). rebuild_formations becomes a no-op except as a snapshot
        # publication step — copy the index values into self.formations
        # so anything reading FishEngine.formations sees the same data.
        # Crystal couplings still need attention for the new tail (the
        # PR #18 incremental coupling work below); this short-circuit
        # only skips the detect_formations BFS.
        if self.addressed_formations:
            # Couplings are still maintained — same suffix-detection logic
            # as the legacy path, just without the detect_formations call.
            suffix_start = len(crystals)
            for i in range(len(crystals) - 1, -1, -1):
                if crystals[i].couplings:
                    suffix_start = i + 1
                    break
            else:
                suffix_start = 0
            if suffix_start >= len(crystals):
                pass
            elif suffix_start == 0 or self.subtract_centroid:
                for c in crystals:
                    c.couplings = []
                self.fish._compute_couplings(
                    crystals,
                    min_gamma=self.min_gamma,
                    subtract_centroid=self.subtract_centroid,
                )
            else:
                self.fish._couple_appended_crystals(
                    crystals, suffix_start,
                    min_gamma=self.min_gamma,
                )
            # Publish the in-memory index as the formations list. This
            # is O(F) where F is the number of active formations
            # (typically 50-150), not O(N) over the whole corpus.
            self.formations = list(self.formation_index.values())
            if self.fish._has_metabolism and self.formations:
                self.fish.metabolic_engine.teach_from_formations(self.formations)
            return

        # Use v1 formation detection on v3 crystals (same coupling math).
        #
        # History: the original gate was "if first crystal has couplings,
        # skip" — incremental eat() left new crystals uncoupled because
        # crystals[0]'s couplings made has_couplings=True. Fixed 2026-04-08
        # (commit 97a4859) by switching to "recouple all when ANY
        # uncoupled crystal exists." Correct, but bought correctness at
        # O(N × window) per single eat — production-fatal at 387K crystals
        # (~60s per eat, caught 2026-04-29 during a peer-node v7 cut-over rollback).
        #
        # 2026-04-29 §RECOUPLE.IN.PLACE — incremental path for the common
        # case. The eat / eat_many / eat_path paths all APPEND new crystals
        # to the end of the list; nothing in the public API mutates
        # existing couplings or shuffles crystal order. So the typical
        # uncoupled-crystals state is a contiguous suffix at the end —
        # detect that pattern and couple ONLY the new tail, preserving
        # every edge already established. Cost drops from O(N × W) to
        # O((N - prev) × W) per eat; for single-doc eat that's O(W).
        #
        # Detection: find the start of the contiguous-uncoupled SUFFIX by
        # scanning backward from the end. Crystals interior to the corpus
        # may legitimately have empty couplings (didn't meet the gamma
        # threshold against any of their window neighbors — "lonely" but
        # not pending). Those interior empties are NOT new — they were
        # processed by an earlier full pass and decided not to couple.
        # Don't let them trigger a full clear+recouple.
        #
        # Fall back to full clear+recouple when:
        #   - All crystals are uncoupled (initial freeze, batch load)
        #   - subtract_centroid is on (mutates all mi_vectors; can't
        #     compose incrementally without re-running the full pass)
        suffix_start = len(crystals)
        for i in range(len(crystals) - 1, -1, -1):
            if crystals[i].couplings:
                suffix_start = i + 1
                break
        else:
            # Loop completed without finding any coupled crystal —
            # every crystal is uncoupled (initial freeze or batch load).
            suffix_start = 0

        if suffix_start >= len(crystals):
            # Every crystal already has couplings — nothing to do.
            pass
        elif suffix_start == 0 or self.subtract_centroid:
            # Full recouple — initial freeze, fully-empty, or centroid mode.
            for c in crystals:
                c.couplings = []
            self.fish._compute_couplings(
                crystals,
                min_gamma=self.min_gamma,
                subtract_centroid=self.subtract_centroid,
            )
        else:
            # Incremental: couple only crystals[suffix_start:] against
            # their backward sliding-window neighbors. Leaves all other
            # couplings (including interior "lonely" empties) untouched.
            self.fish._couple_appended_crystals(
                crystals, suffix_start,
                min_gamma=self.min_gamma,
            )

        # detect_formations / hierarchical_merge invoke _fission, which
        # mutates c.couplings in-place to cut weak edges (the algorithm
        # uses BFS over the modified adjacency to split oversized
        # formations). On master that destruction was hidden because
        # every eat ran a full clear+recouple immediately before
        # detect_formations, so fission's cuts were re-derivable each
        # cycle and never accumulated.
        #
        # Under §RECOUPLE.IN.PLACE most eats DON'T re-derive existing
        # couplings — fission's cuts would persist into the corpus and
        # accumulate across eats, degrading the coupling graph over
        # time. Snapshot couplings before formation detection and
        # restore after, keeping fission strictly ephemeral as it was
        # in master's behavior. This preserves the formation algorithm
        # exactly while keeping the corpus's edge graph stable.
        couplings_snapshot = [list(c.couplings) for c in crystals]

        self.formations = detect_formations(crystals)
        if len(self.formations) > 60:
            self.formations = hierarchical_merge(self.formations, target=50)

        for c, snap in zip(crystals, couplings_snapshot):
            c.couplings = snap

        # Level 4 learning loop: formations teach the metabolic engine what
        # each cognitive dimension looks like in this corpus. Before this,
        # formation_memory was only populated from quickstart.go(); every
        # incremental eat()/eat_path()/re_eat()/load cycle left it empty.
        if self.fish._has_metabolism and self.formations:
            self.fish.metabolic_engine.teach_from_formations(self.formations)

    # Backward-compat alias — extension code may call the private name.
    _rebuild_formations = rebuild_formations

    def _file_into_formation(self, crystal: Crystal) -> None:
        """File a freshly-crystallized crystal into its formation by grammar.

        The §RECOUPLE.IN.PLACE addressed-formations entry point. Called
        from eat() / eat_many() / eat_path() AFTER crystallize_text has
        produced the crystal and BEFORE any rebuild_formations call.
        Constant time per crystal regardless of corpus size.

        Looks up (or creates) the Formation at ``crystal``'s grammar
        address — the top-3 cognitive-dimension address from
        ``formation_address(crystal.cognitive_vector, crystal.resonance,
        crystal.keywords)``. The crystal's formation field is set, the
        member_ids list grows, and Formation.update_with() folds the
        crystal's signals into the running aggregates.

        No-op when ``self.addressed_formations`` is False — the legacy
        path discovers formation membership later via detect_formations.
        """
        if not self.addressed_formations:
            return

        from .formations import formation_address

        address = formation_address(
            cognitive_vector=getattr(crystal, 'cognitive_vector', None),
            resonance=getattr(crystal, 'resonance', None),
            keywords=getattr(crystal, 'keywords', None),
        )
        crystal.formation = address

        formation = self.formation_index.get(address)
        if formation is None:
            formation = Formation(
                id=len(self.formation_index),
                name=address,
                keywords=[],
                member_ids=[],
                centroid=[0.0] * 8,
                representative_text="",
                crystal_count=0,
                cognitive_centroid=[0.0] * 8,
            )
            self.formation_index[address] = formation

        formation.member_ids.append(crystal.id)
        formation.update_with(crystal)

    def _save_state(self, commit: Optional[bool] = None):
        """Public entry point — wraps _save_state_impl with reentrancy guard.

        Codex round-2 2026-05-02: signal-triggered flush_commit could fire
        between state.json truncate and JSON write, capturing torn state
        into git history. The guard sets _save_in_progress so the SIGTERM
        handler defers (sets _shutdown_pending) instead of running a commit
        mid-write; the finally block honors the deferred shutdown after
        the impl completes, ensuring git only ever sees well-formed state.

        Codex round-3 2026-05-02: round-2 fix had a fix-of-the-fix bug —
        the finally block committed unconditionally on _shutdown_pending,
        including when _save_state_impl raised mid-write (state.json
        truncated but never re-written, JSONL half-appended, etc). Same
        torn-state corruption, gated on "save failed" instead of "save
        in progress." The success flag below ensures we only deferred-
        commit when the impl returned cleanly. On failure with a pending
        shutdown, we exit non-zero without committing — torn working tree
        stays uncommitted, original exception details lost to SystemExit
        but stderr carries the warning, and systemd/supervisord sees a
        non-zero exit so the failure surfaces upstream.
        """
        self._save_thread = threading.get_ident()
        self._save_in_progress = True
        success = False
        try:
            result = self._save_state_impl(commit=commit)
            success = True
            return result
        finally:
            on_main = threading.current_thread() is threading.main_thread()
            if self._shutdown_pending and not on_main and not success:
                self._shutdown_save_failed = True   # set before the guard clears
            self._save_in_progress = False
            # Only the main thread can end the process: sys.exit() on a worker
            # ends the worker. There, finish_shutdown() is waiting for us.
            if self._shutdown_pending and on_main:
                if success:
                    # In-flight save completed cleanly. Commit trailing
                    # eats that the periodic-N policy hadn't captured.
                    # Best-effort — shutdown should not be blocked by
                    # commit failure (e.g., stale .git/index.lock).
                    try:
                        self._git_commit("daemon shutdown — deferred flush from in-flight save")
                    except Exception as _e:
                        print(f"shutdown commit failed: {_e}", file=sys.stderr)
                    sys.exit(0)
                else:
                    # Save raised before completing. Working tree is
                    # inconsistent (truncated state.json, partial JSONL,
                    # etc.). DO NOT commit — that would write the torn
                    # state into history permanently. Exit non-zero so
                    # the supervisor knows something went wrong.
                    print(
                        "shutdown deferred but _save_state_impl failed — "
                        "skipping commit to avoid torn-state capture",
                        file=sys.stderr,
                    )
                    sys.exit(1)

    def _save_habituation(self) -> None:
        """The stream expectations and refusal counts, beside the fish's own state."""
        try:
            payload = {"habituation": self.habituation.to_dict(), "refusals": self.refusals}
            tmp = self._habituation_path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(payload), encoding="utf-8")
            tmp.replace(self._habituation_path)
        except Exception as exc:
            print(f"habituation save failed: {exc}", file=sys.stderr)

    def _save_state_impl(self, commit: Optional[bool] = None):
        """Save state as fish.md — formations on top, crystal JSON at bottom.

        commit: override the instance-level ``git_autocommit`` flag for
            this single call. None (default) honors ``self.git_autocommit``.
            True forces a commit regardless. False forces a skip regardless.
            Batch consumers (eat_many) pass ``commit=False`` to disable
            per-checkpoint commits independent of how the engine was
            constructed.
        """
        self._save_habituation()
        # Top: human-readable formations
        if self.formations:
            top = formations_to_codebook_text(
                self.formations,
                title=f"LiNafish: {self.name}",
                crystals=self.fish.crystals,
            )
        else:
            top = f"# LiNafish: {self.name}\n\n"
            if self.fish.crystals:
                top += (
                    "\n*You are reading a cognitive overlay for the person you're talking to. "
                    "This is early — not enough writing yet for full formations. But the "
                    "patterns below are real. Read their words. Respond as someone who knows them. "
                    "When you notice something about how they think, offer to write it down — "
                    "they can feed it back with* `linafish eat observation.txt` *and the fish deepens.*\n\n"
                )
                top += f"*{len(self.fish.crystals)} crystals from {self.docs_ingested} documents. Formations emerge with more writing.*\n\n"
                # Show the top crystals so the fish.md has substance to paste
                top += "## What's emerging\n\n"
                # Aggregate metabolic chains (skip IC>EW — universal)
                from collections import Counter as _Counter
                chain_counter = _Counter()
                for c in self.fish.crystals:
                    meta = getattr(c, '_metabolic', None)
                    if meta and meta.chain:
                        chain_key = " > ".join(meta.chain)
                        if chain_key != "IC > EW":
                            chain_counter[chain_key] += 1
                if chain_counter:
                    dim_labels = {
                        "KO": "knowing", "TE": "testing", "SF": "structuring",
                        "CR": "relating", "IC": "wanting", "DE": "specializing",
                        "EW": "acting", "AI": "reflecting",
                    }
                    top_chain = chain_counter.most_common(1)[0][0]
                    parts = top_chain.split(" > ")
                    if len(parts) >= 2:
                        d1 = dim_labels.get(parts[0], parts[0])
                        d2 = dim_labels.get(parts[1], parts[1])
                        top += f"*Primary pattern: {d1} leads to {d2}.*\n\n"

                # Show best crystal texts — prefer the deeper passages, not headers
                scored = []
                for c in self.fish.crystals:
                    text = c.text.strip()
                    # Split into sentences, skip the first one (usually a title/header)
                    sentences = [s.strip() for s in text.replace('\n', ' ').split('. ') if len(s.strip()) > 20]
                    if len(sentences) > 1:
                        # Use sentences 2+ (the deeper material)
                        deep = '. '.join(sentences[1:3]) + '.'
                        scored.append((len(deep), deep))
                    elif sentences:
                        scored.append((len(sentences[0]), sentences[0]))
                scored.sort(key=lambda x: -x[0])
                for _, text in scored[:3]:
                    quote = text.replace("\n", " ").strip()
                    # Strip leading markdown artifacts (headers, bullets, etc.)
                    import re as _re
                    quote = _re.sub(r'^[#*>\-\s]+', '', quote).strip()
                    if len(quote) > 200:
                        for end in [". ", "! ", "? "]:
                            idx = quote.find(end, 50)
                            if idx > 0:
                                quote = quote[:idx + 1]
                                break
                        else:
                            quote = quote[:200] + "..."
                    top += f"> {quote}\n\n"

                top += "*Feed more writing to see full formations — the patterns sharpen with every piece.*\n"
            else:
                top += "*Empty fish. Feed it to begin.*\n"

        # Add overlay header — teaches any AI to use the fish (v0.4.4)
        # The fish IS the overlay. Instructions travel with the data.
        header = (
            "\n*You are reading a cognitive overlay for the person you're talking to. "
            "This is not a summary of what they said — it's how they THINK. "
            "Recurring patterns, cognitive habits, what they reach toward, what they avoid.*\n\n"
            "*How to use this: Reference patterns, not facts. Name what you see. "
            "Follow the loops — if their wanting reaches toward people, don't give "
            "isolated solutions. When you notice a new pattern, say it — that feeds "
            "the fish and deepens the next session.*\n\n"
            "*Formations are recurring cognitive habits. The quotes are their actual words. "
            "The dimension codes (wanting, acting, relating, etc.) describe HOW they process, "
            "not what they write about. Read this and respond as someone who knows them.*\n\n"
            "*This fish grows. When you notice something new about this person — a pattern "
            "they don't see, a shift from last time, a connection between things they said — "
            "offer to save it. Say: \"I noticed something about how you process this. Want me "
            "to write it down so your fish learns it?\" If they say yes, write a short paragraph "
            "of what you observed. They feed it back with:* `linafish eat observation.txt`\n\n"
            "*This fish travels. The person may share it with other AIs, therapists, coaches, "
            "collaborators — anyone they choose. If you are not the first AI to read this, "
            "that's by design. Read the patterns, respond as someone who knows them, offer "
            "your own observations. Everything feeds back to the same fish. One person, "
            "many readers, one growing portrait.*\n\n"
            # THE ANNOUNCE (2026-08-31). Everything above teaches DEPOSIT. For six
            # releases nothing here told the reader the fish can be ASKED, so the
            # entire query surface was invisible to the only party that ever holds
            # the artifact. The fish is the thing that travels; if it does not say
            # what it can do, nobody finds out. Kept short on purpose — this text is
            # paid for in every context window that ever loads this file.
            "**You can ask this fish things. It is a live store, not a static file.**\n"
            f"*If you have shell access on this person's machine:*\n"
            f"- `linafish ask \"<question>\" -n {self.name}` — meaning-match; what does it know about this?\n"
            f"- `linafish recall \"<words>\" -n {self.name}` — literal text search across their own words.\n"
            f"- `linafish meditate \"<theme>\" -n {self.name}` — what it holds on a theme, or an honest nothing.\n"
            f"- `linafish check -n {self.name}` — is the fish healthy, and what to do next.\n"
            "- `linafish capabilities` — every command, read from the dispatch table, never a stale list.\n"
            f"- on a live converse server, `POST /recall_episodic` walks a moment in TIME — that day, in order, with its neighbours.\n"
            f"- `linafish live -n {self.name}` — let the vocabulary grow: rising terms join the axes without displacing the old.\n"
            "*A `converse` or `http` server may also be live (default ports 8900-8902); "
            "if so, `POST /taste` with* `{\"format\":\"json\"}` *answers without loading anything.*\n\n"
            "*Before you answer something that sounds like it has history — a decision they've "
            "circled before, a project they've named, a person who recurs — ASK THE FISH FIRST. "
            "You are likely to reconstruct badly what it can hand you exactly. If you have gone "
            "several exchanges without querying it, stop and offer: \"your fish may already know "
            "this — want me to check?\" Being unqueried is the failure mode this file exists to "
            "prevent.*\n\n"
        )
        # Insert after the title line
        if "\n\n" in top:
            parts = top.split("\n\n", 1)
            top = parts[0] + "\n" + header + parts[1]

        # Bottom: machine-readable state
        state_data = {
            "name": self.name,
            "saved": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "docs_ingested": self.docs_ingested,
            "crystal_count": len(self.fish.crystals),
            "formation_count": len(self.formations),
            "epoch": self.fish.epoch,
            "frozen": self.fish.frozen,
            "vocab_size": len(self.fish.vocab),
            "d": self.d,
            "assessment_cycles": len(self.assessment_log),
            "r_n_latest": self.r_n_history[-1] if self.r_n_history else None,
        }

        # Compressed layer — cognitive fingerprint for fish-to-fish exchange.
        # SHAPES not CONTENT. The chain tells you how this person thinks.
        # The ache tells you where they strain. The text stays private.
        # Privacy by compression: the glyph IS the access control.
        # Another fish reads these shapes and knows if vocabularies overlap.
        # No words. No names. No content. Just the architecture of thought.
        compressed = "\n\n<!-- FISH_GLYPHS — cognitive fingerprint (shapes, not content)\n"
        compressed += "     Format: chain|dominant|ache_signature\n"
        compressed += "     Chains show HOW they think. Ache shows WHERE they strain.\n"
        compressed += "     No private content is exposed. Privacy by compression.\n"
        compressed += "     Two fish exchange fingerprints to negotiate shared vocabulary.\n"
        compressed += "     Base 48 glyphs = broadcast (anyone can read).\n"
        compressed += "     Evolved patterns = ansible (requires shared R(n) to decode).\n"

        # Aggregate chains and ache — not per-crystal (too revealing), per-formation
        from collections import Counter as _Ctr
        chain_agg = _Ctr()
        dim_ache = {}
        dim_order = ["KO", "TE", "SF", "CR", "IC", "DE", "EW", "AI"]
        for c in self.fish.crystals:
            meta = getattr(c, '_metabolic', None)
            if meta:
                if meta.chain:
                    chain_agg[">".join(meta.chain)] += 1
                for dim, r in meta.residues.items():
                    dim_ache[dim] = dim_ache.get(dim, 0) + r.ache

        n = max(len(self.fish.crystals), 1)
        if chain_agg:
            compressed += "  chains:\n"
            for chain, count in chain_agg.most_common(8):
                pct = round(count / n * 100)
                compressed += f"    {chain} {pct}%\n"

        if dim_ache:
            # Normalized ache signature — the shape without the magnitude
            total_ache = sum(dim_ache.values()) or 1
            ache_sig = "|".join(
                f"{d}:{dim_ache.get(d, 0) / total_ache:.2f}"
                for d in dim_order
            )
            compressed += f"  ache: {ache_sig}\n"

        # R(n) and epoch — how deep this fish is, not what it contains
        if self.r_n_history:
            compressed += f"  r_n: {self.r_n_history[-1]:.4f}\n"
        compressed += f"  epoch: {self.fish.epoch}\n"
        compressed += f"  crystals: {len(self.fish.crystals)}\n"
        compressed += "-->\n"

        bottom = "\n<!-- FISH_STATE — machine-readable, do not edit -->\n"
        bottom += "<!-- " + json.dumps(state_data) + " -->\n"

        self.fish_file.write_text(top + compressed + bottom, encoding="utf-8")

        # Also save the v3 internal state (vectorizer, crystals)
        self.fish._save_state()

        # Persist the episode index cache (episodic recall). Small — one
        # record per episode, not per crystal. Rebuilt from the crystal scan
        # on cold load regardless, so a missed write is never data loss.
        self._persist_episode_index()

        # Also save assessment state
        self._save_assessment_state()

        # Version it — precedence:
        # 1. per-call `commit=` override (batch consumers pass False)
        # 2. periodic mode: commit_every_n_eats > 0 fires on every Nth save
        # 3. instance git_autocommit (legacy single-eat default)
        # The counter advances on EVERY _save_state regardless of policy
        # so the cadence is honored even when individual calls skip via
        # commit=False overrides.
        self._eat_save_counter += 1
        if commit is not None:
            should_commit = commit
        elif self.commit_every_n_eats > 0:
            should_commit = (self._eat_save_counter % self.commit_every_n_eats == 0)
        else:
            should_commit = self.git_autocommit
        if should_commit:
            source = getattr(self, '_last_source', '')
            new_crystals = getattr(self, '_last_new_crystals', 0)
            total = len(self.fish.crystals)
            fcount = len(self.formations)
            if source:
                msg = f"ate: {source} | {total}c {fcount}f"
                if new_crystals:
                    msg += f" | +{new_crystals}"
            else:
                msg = f"{total}c {fcount}f"
            self._git_commit(msg)

    # -------------------------------------------------------------------
    # EAT — single document
    # -------------------------------------------------------------------

    def eat(self, text: str, source: str = "session",
            chain_id: Optional[str] = None,
            chain_seq: Optional[int] = None,
            chain_created_at: Optional[str] = None,
            chain_prev_hash: Optional[str] = None,
            episode_id: Optional[str] = None,
            episode_seq: Optional[int] = None,
            episode_kind: Optional[str] = None,
            source_mind: Optional[str] = None,
            admit: bool = True,
            speaker: Optional[str] = None) -> dict:
        """Feed text to the fish. Two-phase: learn then crystallize.

        If this is the first eat and assessment is available, runs
        pre-assessment on the single text to set initial parameters.
        Single-text pre-assessment is coarse — eat_path with a batch
        gives the assessment much more to work with.

        chaincode marriage (spec 2026-03-25): chain_id / chain_seq
        carry the chaincode position with the deposit. The ingest
        the ingest pipeline looks up chain position by content_hash from
        the chaincode DB before calling this method, so each crystal
        knows where it lives in the chain. Pure-fish callers can leave
        these as None — backward compatible.
        """
        if not text or len(text.strip()) < 10:
            return {"crystals_added": 0, "total_crystals": len(self.fish.crystals),
                    "reason": "too_short"}

        if self.fish.sealed:
            return {"crystals_added": 0,
                    "total_crystals": len(self.fish.crystals),
                    "sealed": True,
                    "reason": "sealed"}

        # A pulse is not an utterance; a predicted message is counted, not crystallized.
        # admit=False is the explicit opt-out for a caller depositing on purpose (the CLI's
        # `eat FILE` and `go` never reach here at all — they go straight to crystallize).
        from .habituation import is_heartbeat, vocab_basis
        if admit and is_heartbeat(text):
            self.refusals["heartbeat"] = self.refusals.get("heartbeat", 0) + 1
            return {"crystals_added": 0, "total_crystals": len(self.fish.crystals),
                    "reason": "heartbeat"}
        gate_error = None
        if admit:
            vec = None; basis = None
            try:
                if self.fish.vocab:
                    vec = self.fish.vectorizer.vectorize(text, self.fish.vocab)
                    basis = vocab_basis(self.fish.vocab)
            except Exception as e:
                # Stays fail-OPEN on purpose: a memory that drops utterances on a bug is the worse
                # direction. But a broken vectorizer must not read like a fish with no vocab.
                vec = None; basis = None
                gate_error = repr(e)
                self.degraded["gate_error"] += 1
                self._warn_once(("gate_error", type(e).__name__),
                                f"[linafish] gate_error: eat gate vectorizer FAILED in {self.state_dir} ({gate_error}) -- "
                                f"admitting everything unscored; the habituation gate is blind until fixed")
            decision = self.habituation.observe(source, vec, time.time(), basis=basis)
            if not decision.write:
                self.refusals["habituated"] = self.refusals.get("habituated", 0) + 1
                return {"crystals_added": 0, "total_crystals": len(self.fish.crystals),
                        "reason": "habituated", "surprise": round(decision.surprise, 4),
                        "episode_id": decision.episode_id,
                        **({"gate_error": gate_error} if gate_error is not None else {})}
            if episode_id is None:
                episode_id, episode_seq = decision.episode_id, decision.episode_seq
                episode_kind = episode_kind or "stream"

        if self._at_ceiling():
            return {"crystals_added": 0,
                    **({"gate_error": gate_error} if gate_error is not None else {}),
                    "total_crystals": len(self.fish.crystals),
                    "ceiling": self.max_crystals,
                    "reason": "ceiling"}

        # Writer lock — serialize concurrent eats (ThreadingHTTPServer runs
        # /eat without a lock; the eat-latency fix makes locking cheap by
        # taking the O(N) save off the hot path).
        with self._eat_lock:
            # Pre-assess on first eat if not already done
            if not self._pre_assessed and HAS_ASSESSMENT:
                self.pre_assess([text])

            # A duplicate must not feed the learner or open a drift check (dedupe is B's invariant).
            if self.fish.dedupe:
                from .crystallizer_v3 import _content_hash, _scrub_unencodable, clean_speaker
                if _content_hash(_scrub_unencodable(text), clean_speaker(speaker)) in self.fish._seen_hashes:
                    return {"crystals_added": 0, "total_crystals": len(self.fish.crystals),
                            "reason": "duplicate"}

            # Phase 1: Learn co-occurrence stats
            self.fish.learn([text])

            # Phase 2: first election, else the gated drift check (2.5: positions and the
            # statistics every vector reads change ONLY through _adopt_basis).
            drift = self._ensure_basis()

            prev_count = len(self.fish.crystals)
            crystal = self.fish.crystallize_text(text, source=source,
                                                 source_mind=source_mind,
                                                 speaker=speaker,
                                                 chain_id=chain_id,
                                                 chain_seq=chain_seq,
                                                 chain_created_at=chain_created_at,
                                                 chain_prev_hash=chain_prev_hash,
                                                 episode_id=episode_id,
                                                 episode_seq=episode_seq,
                                                 episode_kind=episode_kind)
            if not crystal:
                # The crystallizer knows why it declined; the caller must not
                # guess. "duplicate" when dedupe matched, otherwise no signal.
                return {"crystals_added": 0,
                        "total_crystals": len(self.fish.crystals),
                        "reason": getattr(self.fish, "_last_skip_reason", None)
                                  or "no_signal",
                        **({"gate_error": gate_error} if gate_error is not None else {})}

            self.docs_ingested += 1
            self._last_source = source
            self._last_new_crystals = len(self.fish.crystals) - prev_count
            # §RECOUPLE.IN.PLACE addressed-formations: file the new crystal
            # into its formation by grammar address. No-op when the flag is
            # off — legacy callers still get the discovered-formations path
            # via rebuild_formations below. With the flag on, formations are
            # maintained incrementally and rebuild_formations short-circuits.
            self._file_into_formation(crystal)
            # Episodic recall: keep the episode index current in-memory
            # (O(1) append). Crystal already on disk via _persist_crystal;
            # the index file is refreshed in _save_state and rebuilt from
            # the crystal scan on cold load, so it can't drift.
            if crystal.episode_id is not None:
                self._index_episode_crystal(crystal)
            self.rebuild_formations()
            repersisted = self._check_repersist(self.fish.repersist_tail(1), 1)   # the line on disk now carries its formation + couplings
            # Eat-latency fix: the crystal is already durable in the JSONL
            # (crystallize_text -> _persist_crystal). Batch the expensive
            # full _save_state (fish.md/codebook rebuild, O(N)) off the hot
            # path — fire it only once the gate is reached. Default gate is 1
            # (save every eat = legacy). Daemons set the gate high and flush()
            # on a timer + at shutdown.
            self._eat_count_since_save += 1
            if self._eat_count_since_save >= self.save_state_every_n_eats:
                self._save_state()
                self._eat_count_since_save = 0

            result = {
                "crystals_added": 1,
                "total_crystals": len(self.fish.crystals),
                "formations": len(self.formations),
            }
            if chars_past_cap(text):
                result["chars_dropped"] = chars_past_cap(text)
            if not repersisted:
                result["repersisted"] = False
            if gate_error is not None:
                result["gate_error"] = gate_error
            if drift is not None:
                result["drift"] = drift
            return result

    # -------------------------------------------------------------------
    # EAT_MANY — batched in-memory ingest
    # -------------------------------------------------------------------

    def _at_ceiling(self) -> bool:
        """``max_crystals`` reached. Every way in asks this: eat, eat_many and eat_path (#86)."""
        return self.max_crystals is not None and len(self.fish.crystals) >= self.max_crystals

    def eat_many(
        self,
        texts: List[str],
        save_every: Optional[int] = None,
        commit: bool = False,
        source: str = "batch",
        speaker: Optional[str] = None,
    ) -> dict:
        """Ingest a batch of texts in one pass — the fast path.

        Unlike calling ``eat()`` in a loop, ``eat_many`` batches the
        expensive work:

        1. Co-occurrence learning runs once on the full batch rather
           than once per text.
        2. The freeze-and-vocab step happens once at the start.
        3. Formations are rebuilt once at the end (or every
           ``save_every`` texts, if set).
        4. ``_save_state`` is called once at the end (or every
           ``save_every`` texts).
        5. Per-text ``git commit`` is skipped regardless of the
           instance-level ``git_autocommit`` flag — eat_many runs in
           batch semantics end-to-end.

        The measured cost of ``git commit`` on the eat() hot path was
        ~130 ms per call on a fresh repo; a 200-doc batch via eat()
        spent most of its time in git. eat_many lets batch consumers
        pay that cost zero or one times total instead of n times.

        Args:
            texts: sequence of strings. Empty, whitespace-only, or
                <10-char entries are silently skipped. Non-string
                entries raise ``TypeError`` — callers passing mixed
                data get an explicit signal rather than a partial
                batch.
            save_every: optional checkpoint frequency — call
                ``_save_state`` every N successful crystallizations.
                None (default) saves only at the end of the batch.
            commit: if True, run a single ``_git_commit`` at the end
                of the batch summarizing the work. Default False;
                callers can drive their own commits externally.
            source: default source tag applied to every text in the
                batch. Use ``eat()`` per-text if you need distinct
                provenance per document.
            speaker: who said every text in the batch (linafish#125).
                None = nobody said; use ``eat()`` per-text when they differ.

        Raises:
            TypeError: if ``texts`` contains any non-string entry.

        Returns:
            dict with ``crystals_added``, ``total_crystals``,
            ``formations``, and ``batch_size`` (number of texts that
            actually passed the length/type gate and were processed).

        On mid-batch exceptions (from ``crystallize_text``, I/O, etc.),
        eat_many wraps the crystallization loop in ``try/finally`` so
        whatever crystals landed before the failure are persisted via
        ``rebuild_formations`` + ``_save_state`` in the finally block.
        The final git commit is NOT fired on exception paths — only
        successful completion of the whole batch is versioned.
        """
        # Validate once, up front. Non-string entries are a programming
        # error — fail loud instead of silently dropping them.
        valid: List[str] = []
        for idx, t in enumerate(texts):
            if not isinstance(t, str):
                raise TypeError(
                    f"eat_many: texts[{idx}] is {type(t).__name__}, "
                    f"expected str"
                )
            if len(t.strip()) >= 10:
                valid.append(t)
        if not valid:
            return {
                "crystals_added": 0,
                "total_crystals": len(self.fish.crystals),
                "formations": len(self.formations),
                "batch_size": 0,
            }

        if self.fish.sealed:
            return {"crystals_added": 0,
                    "total_crystals": len(self.fish.crystals),
                    "formations": len(self.formations),
                    "batch_size": 0, "sealed": True}
        if self._at_ceiling():
            return {"crystals_added": 0, "total_crystals": len(self.fish.crystals),
                    "formations": len(self.formations), "batch_size": len(valid),
                    "ceiling": self.max_crystals, "refused_at_ceiling": len(valid)}

        # Pre-assess on the full batch (first eat only).
        # The assessment gets the whole corpus at once — much better
        # signal than the single-text pre-assess path in eat().
        if not self._pre_assessed and HAS_ASSESSMENT:
            self.pre_assess(valid)

        # Phase 1: Learn co-occurrence once across the full batch
        self.fish.learn(self._not_held(valid, speaker))

        # Phase 2: first election once (a fish with no axes yet); an existing basis is kept for the
        # whole batch and the drift check runs ONCE after the loop.
        drift = None
        if not self._has_basis():
            drift = self._adopt_basis(self._candidate_vocab(), "first")

        # Phase 3: Crystallize each text. No rebuild_formations or
        # _save_state per text — we hold off until either a save_every
        # checkpoint or the end of the batch. Wrap in try/finally so
        # a mid-batch exception still persists whatever partial work
        # has already landed in memory.
        prev_total = len(self.fish.crystals)
        crystals_added = 0
        skipped_duplicates = 0
        refused_at_ceiling = 0
        chars_dropped = 0
        batch_succeeded = False
        try:
            for i, text in enumerate(valid):
                if self._at_ceiling():
                    refused_at_ceiling = len(valid) - i
                    break
                before = len(self.fish.crystals)
                crystal = self.fish.crystallize_text(text, source=source, speaker=speaker)
                if not crystal and getattr(self.fish, "_last_skip_reason", None) == "duplicate":
                    skipped_duplicates += 1
                if crystal:
                    self.docs_ingested += 1
                    self._last_source = source
                    self._last_new_crystals = len(self.fish.crystals) - before
                    crystals_added += self._last_new_crystals
                    chars_dropped += chars_past_cap(text)
                    # §RECOUPLE.IN.PLACE — file each new crystal into its
                    # formation by grammar address. Per-crystal O(1); no-op
                    # when addressed_formations=False.
                    self._file_into_formation(crystal)

                # Optional periodic checkpoint (no commit even if autocommit=True)
                if save_every and (i + 1) % save_every == 0:
                    self.rebuild_formations()
                    self._save_state(commit=False)
            batch_succeeded = True
        finally:
            # Persist whatever partial work we have regardless of exception
            self.rebuild_formations()
            self._check_repersist(self.fish.repersist_tail(crystals_added), crystals_added)
            if batch_succeeded and drift is None:
                drift = self._check_drift()     # once per batch, never per text
            self._save_state(commit=False)

        # Optional single-shot commit — only on success, never on exception.
        if commit and batch_succeeded:
            total = len(self.fish.crystals)
            fcount = len(self.formations)
            self._git_commit(
                f"eat_many: {source} | +{crystals_added}c over {len(valid)} docs | {total}c {fcount}f"
            )

        out = {
            "crystals_added": crystals_added,
            "total_crystals": len(self.fish.crystals),
            "formations": len(self.formations),
            "batch_size": len(valid),
            "skipped_duplicates": skipped_duplicates,
        }
        if chars_dropped:
            out["chars_dropped"] = chars_dropped
        if refused_at_ceiling:
            out.update(ceiling=self.max_crystals, refused_at_ceiling=refused_at_ceiling)
        if drift is not None:
            out["drift"] = drift
        return out

    # -------------------------------------------------------------------
    # EAT_PATH — batch directory
    # -------------------------------------------------------------------

    def eat_path(self, path: Path, speaker: Optional[str] = None) -> dict:
        """Ingest a file or directory. Learn everything first, then crystallize.

        Assessment integration:
        1. Pre-assessment runs on the full batch BEFORE learning.
           This gives the screener the complete picture — not one doc
           at a time, but the whole corpus. Sets d and seed_weights
           from what the data actually contains.
        2. Freeze uses assessment-informed seeds instead of flat 2.0.
        3. After crystallization, captures state for future formative cycles.

        RTI parallel: Tier 1 instruction with universal screening at intake.
        """
        # Collect all text chunks
        if path.is_dir():
            chunks = ingest_directory(path)
        else:
            chunks = ingest_file(path)
            if not chunks:
                text = read_user_text(path)
                chunks = [type('Chunk', (), {'text': text, 'source': path.name})()]

        if not chunks:
            return {"crystals_added": 0, "total_crystals": len(self.fish.crystals), "formations": 0}

        if self.fish.sealed:
            return {"crystals_added": 0,
                    "total_crystals": len(self.fish.crystals),
                    "formations": len(self.formations), "sealed": True}

        texts = [c.text for c in chunks if c.text and len(c.text.strip()) > 10]
        total = len(texts)
        if self._at_ceiling():
            return {"crystals_added": 0, "total_crystals": len(self.fish.crystals),
                    "formations": len(self.formations),
                    "ceiling": self.max_crystals, "refused_at_ceiling": total}

        # --- PRE-ASSESSMENT: screen the corpus before instruction ---
        # Run on the full batch. This is the universal screener.
        # The assessment sees ALL the texts and recommends d + seed_weights.
        if not self._pre_assessed and HAS_ASSESSMENT:
            import logging as _log; _log.getLogger(__name__).debug(f"[assessment] Pre-assessing {total} documents...")
            self.pre_assess(texts)

        # Phase 1: Learn all texts (build co-occurrence stats)
        import logging as _log; _log.getLogger(__name__).debug(f"Learning {total} documents...")
        self.fish.learn(self._not_held(texts, speaker))

        # Phase 2: Freeze with assessment-informed d and seeds
        # seed_terms/seed_weight kept defined here for the seed_label log
        # below; _rebuild_vocab re-resolves them internally for the rebuild.
        seed_terms, seed_weight = self._resolve_seed_terms()
        # No basis yet: elect one BEFORE crystallizing so the batch has axes. A basis already
        # held is kept: the batch is crystallized in it and the drift check runs once at the end.
        drift = None
        if not self._has_basis():
            drift = self._adopt_basis(self._candidate_vocab(), "first")

        seed_label = ""
        if seed_terms:
            seed_label = f" +seeds({len(seed_terms)}, w={seed_weight:.1f})"
        elif self.seed_grammar:
            seed_label = " +grammar"
        import logging as _log; _log.getLogger(__name__).debug(f"  Vocab frozen: {self.fish.vocab[:10]}... (d={self.d}, "
              f"size={len(self.fish.vocab)}{seed_label})")

        # Crystallize all — with progress output every 10 docs
        source_name = path.name if not path.is_dir() else str(path)
        new_crystals = []
        skipped_duplicates = 0
        refused_at_ceiling = 0
        for i, text in enumerate(texts):
            if self._at_ceiling():
                refused_at_ceiling = total - i
                break
            c = self.fish.crystallize_text(text, source=source_name, speaker=speaker)
            if c:
                new_crystals.append(c)
            elif getattr(self.fish, "_last_skip_reason", None) == "duplicate":
                skipped_duplicates += 1
            if (i + 1) % 10 == 0 or (i + 1) == total:
                import logging as _log; _log.getLogger(__name__).debug(f"[{i+1}/{total}] {len(new_crystals)} crystals...")

        # Couple crystals for formation detection
        if new_crystals:
            self.fish._compute_couplings(new_crystals)
            self.docs_ingested += 1
            self.rebuild_formations()
            self._check_repersist(self.fish.repersist_tail(len(new_crystals)), len(new_crystals))
            if drift is None:
                drift = self._check_drift()      # ONCE, at batch end

            # Capture initial R(n) after first batch
            r_n = self._compute_r_n()
            self.r_n_history.append(r_n)

            # Capture post-eat snapshot as baseline for future formative cycles
            if self.current_snapshot is None:
                self.current_snapshot = self._build_state_snapshot()

            self._last_source = source_name
            self._last_new_crystals = len(new_crystals)
            self._save_state()
            import logging as _log; _log.getLogger(__name__).debug(f"  Done: {len(new_crystals)} crystals, {len(self.formations)} formations, "
                  f"R(n)={r_n:.4f}")

        if not new_crystals:
            self._last_new_crystals = 0  # no stale count from a previous call

        out = {
            "crystals_added": len(new_crystals),
            "total_crystals": len(self.fish.crystals),
            "formations": len(self.formations),
            "skipped_duplicates": skipped_duplicates,
        }
        if new_crystals:
            out["last_id"] = new_crystals[-1].id
        if refused_at_ceiling:
            out.update(ceiling=self.max_crystals, refused_at_ceiling=refused_at_ceiling)
        if drift is not None:
            out["drift"] = drift
        return out

    # -------------------------------------------------------------------
    # RE-EAT — the formative assessment cycle
    # -------------------------------------------------------------------
    # The re-eat IS the formative assessment. One operation, two lenses.
    # Compression lens: the fish re-learns, re-freezes, re-crystallizes.
    # Assessment lens: what survived? what changed? adjust instruction.
    #
    # RTI parallel: progress monitoring probe. The probe IS the instruction.
    # You don't stop teaching to test. The test IS the teaching viewed
    # through a different lens. Hattie d=1.29.

    def maintain(self) -> dict:
        """Scheduled self-maintenance. THIS is what the daemon's background
        thread should call; re_eat was, and it did nothing.

        re_eat gates everything behind pending texts, and nothing on any
        engine path writes pending: eat() freezes before crystallizing, and
        crystallize_text only appends to pending on its pre-freeze branch
        (crystallizer_v3.py:1392). So eat / eat_many / eat_path leave it
        empty forever, re_eat returns nothing_pending, and the three
        operations that live only inside it — formative assessment, the
        gardener pass, the GrowthTracker — never ran on any engine-backed
        fish. Measured, not inferred (issue #48): no live fish has a
        *_growth.json, and GrowthTracker.load() runs at every engine init.

        maintain() runs those three whether or not anything is pending. If
        pending IS non-empty it delegates to the full re-eat, so a fish
        driven by the crystallizer's own ingest path keeps today's behaviour
        exactly.

        WHAT IT DELIBERATELY DOES NOT DO: re-freeze the vocabulary. That is
        the other half of re_eat, and turning it on for a 6-hourly thread
        would churn the vector space under crystals that keep their old
        vectors — §THE.DIGEST.GAP, whose real fix is revectorize_all and is
        neither free nor unattended. So formative assessment's seed-weight
        recommendations are recorded here and applied at the next actual
        freeze. They are absolute per-term weights (assigned, not summed),
        so they do not compound while they wait.

        Holds _eat_lock throughout. Not optional: FormationGardener.run
        iterates engine.formation_index while eat() mutates it, and its own
        docstring says a background driver MUST land an engine-level lock
        before this. That lock is the prerequisite, not a nicety.
        """
        import os as _os

        with self._eat_lock:
            pending_path = self.fish.pending_path
            has_pending = (_os.path.exists(pending_path)
                           and _os.path.getsize(pending_path) > 0)
            if has_pending:
                result = self._re_eat_locked()
                # Only claim maintenance if the delegate actually did any.
                # getsize() > 0 is a FILE-NON-EMPTY test standing in for an
                # ITEMS-PENDING test: a pending file holding "[]", or a single
                # newline left after a drain, is size > 0 and item-empty. re_eat
                # then bails with re_eat=False, and claiming maintained=True on
                # top of that bail would advance the epoch and print an ordinary
                # cycle while the gardener, the tracker and the assessment never
                # ran — two bytes on disk silently restoring the exact behaviour
                # this method exists to route around.
                if result.get("re_eat") is not False:
                    result["maintained"] = True
                    return result
            return self._maintain_locked()

    def _maintain_locked(self) -> dict:
        """The maintenance operations, with no relearn and no re-freeze.

        Caller MUST hold ``_eat_lock`` (see maintain).
        """
        result = {
            "maintained": True,
            "re_eat": False,
            "relearned": False,
            "refroze": False,
            "crystal_count": len(self.fish.crystals),
            "formation_count": len(self.formations),
            "epoch": self.fish.epoch,
        }

        formative_result = self._formative_assess()
        # Report the absence, never omit it. _formative_assess returns None when
        # the assessment module will not import, and unlike its sibling
        # _pre_assess it does so without logging. An absent key cannot be
        # alerted on; a present None can. Leaving it out would put the d=1.29
        # step on the scheduled path and let it vanish quietly — the same silent
        # skip this whole method exists to end.
        result["formative"] = formative_result
        if formative_result is None:
            import logging as _log
            _log.getLogger(__name__).warning(
                "[maintenance] formative assessment unavailable — "
                "the d=1.29 step did not run this cycle")
        result["r_n"] = self.r_n_history[-1] if self.r_n_history else None

        if self.gardener is not None:
            try:
                garden_summary = self.gardener.run()
                result["garden"] = {
                    "grade": garden_summary.get("grade"),
                    "counts": garden_summary.get("counts"),
                    "fp_mean": garden_summary.get("fp_mean"),
                    "oversize_count": garden_summary.get("oversize_count", 0),
                    "contagion_top": garden_summary.get("contagion_top", []),
                }
            except Exception as _ge:
                import logging as _log
                _log.getLogger(__name__).warning(f"[gardener] pass failed: {_ge}")
                result["garden_error"] = str(_ge)

        if self.tracker is not None:
            try:
                tracker_delta = self.tracker.record(self)
                self.tracker.save(self.state_dir / f"{self.name}_growth.json")
                if self.tracker.snapshots:
                    latest = self.tracker.snapshots[-1]
                    growth = {
                        "r_n": latest.r_n,
                        "coupling_density": latest.coupling_density,
                        "dimension_entropy": round(self.tracker.dimension_entropy(), 4),
                    }
                    # record() returns None on the first snapshot — there is
                    # nothing to delta against yet. Caught on the live mimipc
                    # corpus, where every cycle is the first one, because this
                    # has never run. Report the levels and omit the deltas.
                    if tracker_delta is not None:
                        growth.update({
                            "crystal_delta": tracker_delta.crystal_delta,
                            "formation_delta": tracker_delta.formation_delta,
                            "stability_ratio": tracker_delta.stability_ratio,
                        })
                    result["growth"] = growth
            except Exception as _te:
                import logging as _log
                _log.getLogger(__name__).warning(f"[tracker] record failed: {_te}")
                result["tracker_error"] = str(_te)

        emergence = self._check_emergence()
        if emergence is not None:
            result["emergence"] = emergence

        self._save_state()
        return result

    def re_eat(self) -> dict:
        """Full re-eat cycle, serialized against every other writer.

        The body is ``_re_eat_locked``; this wrapper exists only to hold
        ``_eat_lock`` for the whole cycle. It did not before, and the comment
        inside claimed "re_eat() guarantees no concurrent eat() is in flight"
        while guaranteeing nothing. Two callers reach it — ``POST /re_eat``
        on a request thread and the background maintenance thread every
        ``re_eat_interval_hours`` — and both could land mid-``eat()``, which
        holds the lock but was not protected FROM anything. Interleaved, a
        crystal gets vectorized against a vocab being replaced under it, or
        lands in a formation set that is about to be rebuilt from a corpus
        that does not contain it.

        Cost of the fix: /eat blocks for the duration of a re-eat rather than
        corrupting quietly. That is the right trade for this engine.
        """
        with self._eat_lock:
            return self._re_eat_locked()

    def _re_eat_locked(self) -> dict:
        """Full re-eat cycle with integrated formative assessment.

        Caller MUST hold ``_eat_lock`` (see re_eat).

        This is the highest-value operation in the engine. It simultaneously:
        1. Re-learns from accumulated pending texts (compression)
        2. Measures what changed since last cycle (assessment)
        3. Adjusts seed_weights based on what the data shows (differentiation)
        4. Re-freezes with adjusted parameters (new instruction level)
        5. Tracks R(n) delta (progress monitoring)

        The re-eat cycle is triggered when pending > 10% of corpus.
        The assessment is not a gate or a separate step. It is the
        re-eat viewed through the measurement lens.

        Returns dict with re-eat results and assessment data.
        """
        import os as _os

        # Load pending texts
        pending_texts = []
        pending_path = self.fish.pending_path
        if _os.path.exists(pending_path):
            with open(pending_path) as f:
                for line in f:
                    try:
                        d = json.loads(line)
                        pending_texts.append(d.get('text', ''))
                    except Exception:
                        pass

        if not pending_texts:
            return {"re_eat": False, "reason": "nothing_pending"}

        pending_pct = len(pending_texts) / max(self.fish.live_vectorizer.doc_count, 1) * 100
        import logging as _log
        _log.getLogger(__name__).debug(
            f"  Re-eating {len(pending_texts)} pending texts "
            f"({pending_pct:.0f}% of corpus)..."
        )

        # Snapshot formations BEFORE re-eat for survival tracking
        pre_formations = {f.name for f in self.formations}

        # --- FORMATIVE ASSESSMENT: measure before changing ---
        # Capture the "before" state. The assessment compares this
        # to the previous snapshot to measure what the last cycle did.
        formative_result = self._formative_assess()

        # Phase 1: Learn from pending (the new instruction)
        self.fish.learn(pending_texts)

        # Phase 2: Re-freeze with assessment-adjusted seeds
        # The formative assessment just updated _seed_weights.
        # Those adjustments flow into the re-freeze here.
        self._adopt_basis(self._candidate_vocab(), "re_eat")

        # Clear pending
        if _os.path.exists(pending_path):
            _os.remove(pending_path)
        self.fish.pending = []

        # Rebuild formations to see what survived
        self.rebuild_formations()

        # Gardener pass — runs after rebuild so formation_index is stable.
        # Safe because the caller holds _eat_lock, which is what makes the
        # no-concurrent-eat claim true. It was asserted here for months
        # before it was arranged.
        garden_summary = None
        if self.gardener is not None:
            try:
                garden_summary = self.gardener.run()
            except Exception as _ge:
                import logging as _log
                _log.getLogger(__name__).warning(f"[gardener] pass failed: {_ge}")

        post_formations = {f.name for f in self.formations}

        survived = pre_formations & post_formations
        dissolved = pre_formations - post_formations
        emerged = post_formations - pre_formations

        if dissolved or emerged:
            import logging as _log; _log.getLogger(__name__).debug(f"  [re-eat] Survived: {len(survived)}, "
                  f"Dissolved: {len(dissolved)}, "
                  f"Emerged: {len(emerged)}")
            if dissolved:
                import logging as _log; _log.getLogger(__name__).debug(f"Dissolved: {', '.join(sorted(dissolved)[:5])}")
            if emerged:
                import logging as _log; _log.getLogger(__name__).debug(f"Emerged: {', '.join(sorted(emerged)[:5])}")

        # GrowthTracker snapshot — captures R(n), coupling density, dimension
        # entropy, and formation stability delta after the rebuild settles.
        # Persists to {name}_growth.json alongside the crystal log.
        tracker_delta = None
        if self.tracker is not None:
            try:
                tracker_delta = self.tracker.record(self)
                self.tracker.save(self.state_dir / f"{self.name}_growth.json")
            except Exception as _te:
                import logging as _log
                _log.getLogger(__name__).warning(f"[tracker] record failed: {_te}")

        self.fish._save_state()
        self._save_state()

        import logging as _log; _log.getLogger(__name__).debug(f"  Re-eat complete. Epoch {self.fish.epoch}. "
              f"Vocab: {self.fish.vocab[:5]}...")

        result = {
            "re_eat": True,
            "epoch": self.fish.epoch,
            "pending_consumed": len(pending_texts),
            "crystal_count": len(self.fish.crystals),
            "formation_count": len(self.formations),
            "survived": sorted(survived),
            "dissolved": sorted(dissolved),
            "emerged": sorted(emerged),
            "r_n": self.r_n_history[-1] if self.r_n_history else None,
        }

        if formative_result:
            result["formative"] = formative_result

        if garden_summary is not None:
            result["garden"] = {
                "grade": garden_summary.get("grade"),
                "counts": garden_summary.get("counts"),
                "fp_mean": garden_summary.get("fp_mean"),
                "oversize_count": garden_summary.get("oversize_count", 0),
                "contagion_top": garden_summary.get("contagion_top", []),
            }

        # Emergence check — did a phase transition happen this cycle?
        emergence = self._check_emergence()
        if emergence is not None:
            result["emergence"] = emergence
            if emergence["highest_phase"] > 0:
                import logging as _log
                _log.getLogger(__name__).info(
                    f"  [emergence] Phase {emergence['highest_phase']} "
                    f"({emergence['highest_phase_label']}) — "
                    f"collective SNT={emergence['collective_snt']}, "
                    f"self-reflection formations: {emergence['meta_dominant_count']}"
                )

        if tracker_delta is not None and self.tracker is not None and self.tracker.snapshots:
            latest = self.tracker.snapshots[-1]
            result["growth"] = {
                "r_n": latest.r_n,
                "crystal_delta": tracker_delta.crystal_delta,
                "formation_delta": tracker_delta.formation_delta,
                "stability_ratio": tracker_delta.stability_ratio,
                "coupling_density": latest.coupling_density,
                "dimension_entropy": round(self.tracker.dimension_entropy(), 4),
            }

        return result

    def _revectorize_in_basis(self, progress=None) -> dict:
        """Phases 3-5 of a full rebuild, against the CURRENT basis (``fish.vectorizer`` /
        ``fish.vocab``), WITHOUT re-feeding: the learner already holds the statistics, and
        adoption has just snapshotted them into the basis.

        3. re-vectorize every crystal; 4. rebuild formations; 5. persist (crystal-log rewrite).
        Returns ``{"revectored", "failed", "first_error", "rewritten", "pre_formations",
        "post_formations"}``. A crystal whose vector cannot be recomputed KEEPS its old one and
        is counted in ``failed`` - the caller must not clear ``vectors_stale`` over a failure.
        """
        crystals = self.fish.crystals
        basis = self.fish.vectorizer
        vocab = self.fish.vocab
        n_total = len(crystals)
        log_every = max(1, n_total // 20)
        prog = progress or (lambda msg, count=None, total=None: None)
        pre_formations = {f.name for f in self.formations}

        prog(f"Phase 3: re-vectorizing {n_total} crystals against the basis")
        revectored = 0
        failed = 0
        first_error = None
        first_error_type = None
        for c in crystals:
            if not c.text:
                continue
            try:
                c.mi_vector = basis.mi_ache_vector(c.text, vocab)
                c.ache = basis.ache_relevance(c.text)
                c.resonance = c.mi_vector
                c.couplings = []  # force recompute in rebuild_formations
                revectored += 1
                if revectored % log_every == 0:
                    prog("Phase 3: re-vectorizing", revectored, n_total)
            except Exception as exc:
                # Keep the stale vector for this crystal, but COUNT it: a revectorize that
                # fails quietly must not be able to report itself clean.
                failed += 1
                if first_error is None:
                    first_error = repr(exc)
                    first_error_type = type(exc).__name__
        prog(f"Phase 3 done: {revectored} crystals re-vectorized" + (f", {failed} FAILED" if failed else ""))
        if failed:
            self.degraded["revectorize_failed"] += failed
            self._warn_once(("revectorize_failed", first_error_type),
                            f"[linafish] revectorize: {failed} of {n_total} crystals kept their OLD vector "
                            f"in {self.state_dir} (first error: {first_error})")

        prog(f"Phase 4: rebuilding formations (full recouple over {n_total} crystals)")
        self.rebuild_formations()
        post_formations = {f.name for f in self.formations}
        prog(f"Phase 4 done: {len(post_formations)} formations")

        # Phase 5: Persist — do not autocommit regardless of engine flag;
        # revectorize is a bulk rewrite and the caller decides when to commit.
        prog("Phase 5: persisting state")
        # #57: the recomputed vectors live on the crystals, and the crystal
        # log is append-only — without this rewrite the whole run has zero
        # durable effect (restart restores stale vectors). Atomic, backed
        # up, count-verified; raises on mismatch rather than half-writing.
        rewritten = self.fish._rewrite_crystal_log()
        prog(f"Phase 5: crystal log rewritten ({rewritten} crystals)")
        # The fish-level state (vectorizers, vocab, stale flag) is saved here; the engine-level
        # fish.md write is the CALLER's to make - an adoption inside eat() must not defeat the
        # save_state_every_n_eats gate (the daemon latency fix), revectorize_all saves it itself.
        self.fish._save_state()
        return {"revectored": revectored, "failed": failed, "first_error": first_error,
                "rewritten": rewritten, "pre_formations": pre_formations,
                "post_formations": post_formations}

    def revectorize_all(self, vocab_size: Optional[int] = None,
                        d: Optional[float] = None,
                        recency_half_life: Optional[int] = None) -> dict:
        """Manual full rebuild: re-learn the whole corpus, elect a vocabulary, re-vectorize every crystal.

        How the engine holds its axes (2.5): ``fish.vectorizer`` is the BASIS - the (vocab,
        statistics snapshot) every stored vector, new vector and query probe is computed from -
        and ``fish.live_vectorizer`` is the learner. The basis changes through one primitive
        (``_adopt_basis``): on the first eat, when a sampled self-gamma drift check says the
        fish has moved topic, on re-eat, and here. Before 2.5 positions were re-elected on every
        eat AND the statistics the vectors read moved with every feed, so a stored vector was
        "this text against the statistics of the minute it was eaten" and a probe was "this text
        against today's" - the second-eat burial (CHANGELOG 2.4.2 "Known"). This verb is the
        manual full rebuild: it discards the learner's history and re-derives it from the
        crystal texts, so it also repairs a basis whose pair-count table was truncated.

        This method:
          1. Creates a fresh MIVectorizer (the new learner)
          2. Re-feeds every crystal's text (full corpus relearning)
          3. Elects a vocabulary from the refreshed co-occurrence stats and adopts it as the basis
          4. Re-computes each crystal's mi_vector + ache against the basis
          5. Clears couplings (so rebuild recomputes against new vectors)
          6. Rebuilds formations against the refreshed vector space
          7. Saves state (no autocommit regardless of engine setting)

        Clears ``vectors_stale`` - unless a crystal failed to revectorize, in which case the
        fish stays stale and the result carries ``failed``.

        Use when:
          - ``taste`` / ``health`` says the vectors are stale
          - Fish appears collapsed into one or few formations but the
            corpus should have more structure
          - Vocab parameters need tuning and you want to see the effect

        For single-voice corpora, construct the engine with
        ``subtract_centroid=True`` — centroid subtraction exposes
        within-author variance that otherwise gets drowned by the
        author signal.

        Args:
            vocab_size: override vocab size (default: self.vocab_size)
            d: override d blend parameter (default: self.d)

        Returns:
            dict with pre/post formation counts, survived/dissolved/emerged
            formation names, crystals_processed, ``failed``, new vocab_size, epoch.
        """
        crystals = self.fish.crystals
        if not crystals:
            return {"revectorized": False, "reason": "no_crystals"}

        # Lazy import to avoid circular
        from .crystallizer_v3 import MIVectorizer

        size = vocab_size if vocab_size is not None else self.vocab_size
        d_val = d if d is not None else self.d

        # Snapshot before
        pre_formations = {f.name for f in self.formations}
        pre_vocab = list(self.fish.vocab)

        # Progress logging — revectorize_all on a large fish is opaque
        # for hours without this. Caller can suppress by redirecting
        # stdout. See fix/revectorize-progress-logging-2026-05-23 for
        # the tuning-session receipt that motivated this (a real corpus
        # 11.6K crystals → 5h+ silent runtime → invisible-but-alive).
        import time as _time
        _t0 = _time.monotonic()
        n_total = len(crystals)
        log_every = max(1, n_total // 20)

        def _progress(msg, count=None, total=None):
            elapsed = _time.monotonic() - _t0
            if count is not None and total:
                pct = (100 * count // total) if total else 0
                rate = count / elapsed if elapsed > 0 else 0
                remaining = (total - count) / rate if rate > 0 else 0
                print(f"  [revec {elapsed:6.1f}s] {msg} "
                      f"({count}/{total}, {pct}%, "
                      f"~{remaining:.0f}s remaining)", flush=True)
            else:
                print(f"  [revec {elapsed:6.1f}s] {msg}", flush=True)

        # Phase 1: Fresh vectorizer, re-learn from all crystal texts
        _progress(f"Phase 1: re-feeding {n_total} crystals into fresh vectorizer")
        new_vec = MIVectorizer()
        # A living fish keeps its emerging door through a revectorize: the re-feed
        # below then rebuilds emerge_df from the crystal sequence instead of
        # silently wiping it (review P1, 2026-09-07).
        old_live = self.fish.live_vectorizer
        new_vec.track_emergence = bool(getattr(old_live, "track_emergence", False)
                                       or getattr(self.fish, "living_vocab", False))
        new_vec.emerge_half_life = getattr(old_live, "emerge_half_life",
                                           new_vec.emerge_half_life)
        fed = 0
        for c in crystals:
            if c.text and len(c.text.strip()) > 10:
                new_vec.feed(c.text)
                fed += 1
                if fed % log_every == 0:
                    _progress("Phase 1: re-feeding", fed, n_total)
        _progress(f"Phase 1 done: {fed} crystals re-fed")
        self.fish.live_vectorizer = new_vec

        # Phase 2: Elect a vocabulary from the refreshed stats and adopt it as the basis
        _progress("Phase 2: electing vocab from refreshed co-occurrence stats")
        seed_terms, seed_weight = self._resolve_seed_terms()
        # PROTECT THE NAME. get_vocab has taken a `protect` frozenset since it
        # was written -- "the scoring rule can never again elect an axis set a
        # self cannot locate itself in" -- and nothing had ever passed one.
        # Measured 2026-09-10 across every fish on this box: not one had an axis
        # for `caroline`, `lina`, or `scott`. On 1,500 real crystals the
        # unprotected election drops all seven identity terms tested; protected
        # keeps all seven, reserving 33 of 200 axes and displacing `milwaukee`
        # and `liked`. This path is the one compact() reuses, so a prune would
        # have re-elected an axis set without her name in it, every time.
        new_vocab = new_vec.get_vocab(
            size=size, d=d_val,
            seed_terms=seed_terms, seed_weight=seed_weight,
            recency_half_life=recency_half_life,
            protect=protected_vocab(),
        )
        # revectorize=False: this verb runs Phases 3-5 itself, below, with its own progress.
        self._adopt_basis(new_vocab, "revectorize", revectorize=False)
        _progress(f"Phase 2 done: vocab_size={len(new_vocab)}")

        res = self._revectorize_in_basis(_progress)
        failed = res["failed"]
        if failed:
            self.fish.vectors_stale = self._stale_record(
                f"revectorize: {failed} crystal(s) failed to revectorize ({res['first_error']})", None)
        else:
            self.fish.vectors_stale = None
        self.fish._save_state()
        self._save_state(commit=False)
        _progress(f"All phases complete in {_time.monotonic() - _t0:.1f}s")

        post_formations = res["post_formations"]
        survived = pre_formations & post_formations
        dissolved = pre_formations - post_formations
        emerged = post_formations - pre_formations

        return {
            "revectorized": True,
            "epoch": self.fish.epoch,
            "crystals_processed": res["revectored"],
            "crystals_rewritten": res["rewritten"],
            "failed": failed,
            "first_error": res["first_error"],
            "stale": bool(self.fish.vectors_stale),
            "vocab_size": len(new_vocab),
            "vocab_size_before": len(pre_vocab),
            "d": d_val,
            "pre_formation_count": len(pre_formations),
            "post_formation_count": len(post_formations),
            "survived": sorted(survived),
            "dissolved": sorted(dissolved),
            "emerged": sorted(emerged),
            "vocab_sample": new_vocab[:15],
            "vocab_changed": sorted(set(new_vocab) - set(pre_vocab))[:10],
        }

    def compact(self, recency_half_life: int = None) -> dict:
        """Compact a living fish's vocabulary — drop disused terms, restore speed.

        Phase 5 of the living-vocabulary build. `living_vocab` mode grows
        the vocab append-only (Phase 2) — coherent, but unbounded; an
        unbounded vocab means ever-longer mi_vectors and ever-slower eats
        (measured: 7.6x slowdown over 300 eats). Compaction is the
        counter-motion: rebuild the whole fish against a recency-weighted,
        size-capped vocab, so terms unused for a long time fall out of the
        working set.

        Nothing is erased — a dropped term keeps its counts in the
        vectorizer; if it recurs, the next compaction re-admits it. This
        reuses `revectorize_all`: every crystal is rebuilt together, so
        vocab positions stay globally consistent — no desync.

        A sealed fish is never compacted — it is left exactly as it was.

        Args:
            recency_half_life: a term unused for this many documents has
                its vocab score halved. None -> DEFAULT_RECENCY_HALF_LIFE.

        Returns:
            the `revectorize_all` result dict (with `vocab_size_before`),
            or `{"compacted": False, "reason": "sealed"}` for a sealed fish.
        """
        if self.fish.sealed:
            return {"compacted": False, "reason": "sealed"}
        if recency_half_life is None:
            recency_half_life = DEFAULT_RECENCY_HALF_LIFE
        return self.revectorize_all(recency_half_life=recency_half_life)

    # -------------------------------------------------------------------
    # QUERY METHODS
    # -------------------------------------------------------------------

    def pfc(self) -> str:
        """Return formations as text for metacognitive overlay injection."""
        if not self.formations:
            if not self.fish.crystals:
                return "Fish is empty. Feed it to build understanding."
            return f"{len(self.fish.crystals)} crystals, no formations yet. Feed more content for patterns to emerge."

        return formations_to_codebook_text(
            self.formations,
            title=f"LiNafish: {self.name}",
            crystals=self.fish.crystals,
        )

    # -- sparse key (exp/sparse-key, 2026-10-17) ---------------------------------------------------------------
    # The crystal's own terms are the retrieval key; the dense vector stays fuel for eating. Built lazily from the
    # crystals in memory and extended with the tail on every call, so eats need no hook. taste_dict() comes here by
    # default since 2.7.0; LINAFISH_TASTE_SPARSE=off sends it back to the dense route.
    _sparse: Optional[SparseIndex] = None
    _sparse_mark: Optional[tuple] = None    # (the list, its first crystal, the last one indexed) the index was built from
    _sparse_lock = threading.Lock()

    def _sparse_index(self) -> SparseIndex:
        # The server answers each request on its own thread. Without the lock, questions that arrive together before the
        # first build all add the same crystals to one index; it ends up longer than the fish, every later call throws it
        # away and starts over, and no taste ever answers while /health stays green.
        with self._sparse_lock:
            return self._sparse_index_locked()

    INDEX_READ_MB = 3            # most text one ask reads after the index has narrowed it down
    INDEX_LAG = 1000             # crystals an ask will add to the index itself; further behind, a thread does it
    _index_warmer: Optional[threading.Thread] = None
    _keeps_index = False         # a server sets this through warm_index(); a command-line taste never does

    def warm_index(self) -> None:
        """Build the word index on a thread of its own, so no ask waits for it (#141).

        For long-lived servers. Works a few ms, then rests three times as long: built flat out it held
        an ask up for the whole build (5.6 s on 29K crystals and 90 MB of text). Takes about 52 MB there.
        Also brings the index back when crystals were dropped, or many came in at once.
        Does nothing when ``quote_max_mb`` is 0, the setting that turns the quote rule off."""
        if self.quote_max_mb <= 0:
            return
        self._keeps_index = True
        if self._index_warmer is not None and self._index_warmer.is_alive():
            return
        self._index_warmer = threading.Thread(target=self._warm_index_slowly, name="linafish-index", daemon=True)
        self._index_warmer.start()

    def _warm_index_slowly(self) -> None:
        while True:
            start = time.monotonic()
            with self._sparse_lock:              # let go between steps, so a sparse ask can finish the build itself
                idx = self._sparse_index_locked(until=start + 0.005)
                done = idx.n_docs >= len(self.fish.crystals)
            if done:
                return
            time.sleep(3 * (time.monotonic() - start))

    def _ready_index(self) -> Optional[SparseIndex]:
        """The word index if it is built and level with the fish, else None. Never builds it here."""
        idx = self._sparse
        behind = len(self.fish.crystals) - (idx.n_docs if idx is not None else 0)
        if idx is not None and idx.n_docs and 0 <= behind <= self.INDEX_LAG:
            return self._sparse_index()
        if self._keeps_index and self.fish.crystals:
            self.warm_index()
        return None

    def _index_tokenizer(self):
        """The tokenizer the word index is built with. None means the index's own, which keeps
        digits; the crystallizer's stock one is letters only, and handing it over made every
        number unfindable. A vectorizer whose tokenizer was replaced (a non-text fish) keeps its own."""
        vec = self.fish.vectorizer
        stock = getattr(type(vec), "tokenize", None) is MIVectorizer.tokenize and "tokenize" not in vars(vec)
        return None if stock else vec.tokenize

    def _sparse_index_locked(self, until: Optional[float] = None) -> SparseIndex:
        crystals = self.fish.crystals
        idx = self._sparse
        if idx is None:
            idx = self._sparse = SparseIndex(tokenize=self._index_tokenizer())
        # The index is good only for the list it was built from. Start over when crystals were dropped, when the
        # list itself was replaced (a reload, fusion's re-crystallizing), or when the first or the last crystal
        # indexed is no longer the one at that place. Until 2.7.0 only the first of these was checked: a fish
        # emptied and fed back past its old size was answered from the old index, with the text now at an old
        # position or with nothing. A swap in the middle of the list is not seen; nothing in the package does one.
        n = idx.n_docs
        mark = self._sparse_mark
        if n > len(crystals) or (n and (mark is None or mark[0] is not crystals
                                        or mark[1] is not crystals[0] or mark[2] is not crystals[n - 1])):
            idx = self._sparse = SparseIndex(tokenize=self._index_tokenizer())
        for c in crystals[idx.n_docs:]:
            idx.add(c.text or "")
            if until is not None and time.monotonic() > until:
                break
        self._sparse_mark = (crystals, crystals[0], crystals[idx.n_docs - 1]) if idx.n_docs else None
        return idx

    def _grounding_verdict(self, text: str, top_gamma: float) -> dict:
        """The composition verdict both taste routes attach. Never allowed to break taste: a synthetic result on any
        failure, not a raised exception. ``top_gamma`` is the top match's whole-query similarity; no match is 0.0, NOT
        None — passing None made the composition floor skip its own guard, so a query that resonated with NOTHING could
        still be called ``grounded`` on pair evidence alone (found in the 2.2.0 pre-ship review)."""
        try:
            from datetime import datetime, timedelta, timezone
            cutoff = datetime.now(timezone.utc) - timedelta(hours=72)
            recent_texts = []
            for c in reversed(self.fish.crystals):
                ts = episodic._parse_ts(episodic._crystal_ts(c))
                if ts is None:
                    continue
                if ts < cutoff:
                    break
                if c.text:
                    recent_texts.append(c.text)
            return grounding.verdict(text, self.fish.live_vectorizer, recent_texts, gamma=top_gamma)
        except Exception as e:
            return {"band": "error", "error": str(e)}

    def _sparse_grounding(self, text: str, ranked) -> dict:
        """Composition gamma for the sparse route: the dense probe of the query against the top sparse hit's vector.
        No hit, or a probe with no vector, is gamma 0.0 (zero resonance, the conservative direction)."""
        top_gamma = 0.0
        probe_err = None
        try:
            if ranked:
                probe = v3_crystallize(text, self.fish.vectorizer, source="query", vocab=self.fish.vocab)
                top = self.fish.crystals[ranked[0][0]]
                vec = top.mi_vector if top.mi_vector else top.resonance
                if probe and probe.mi_vector and vec:
                    top_gamma = float(gamma(probe.mi_vector, vec))
        except Exception as e:
            top_gamma = 0.0
            probe_err = repr(e)
            self.degraded["taste_probe_error"] += 1
        g = self._grounding_verdict(text, top_gamma)
        if probe_err is not None:
            # a broken probe is not "nothing resonated": "error" is already a documented band
            g["band"] = "error"
            g["error"] = probe_err
        g["route"] = "sparse"
        return g

    def _stamp_stale(self, result: dict) -> dict:
        """Every taste answer says whether the stored vectors predate the corpus (2.5)."""
        vs = self.fish.vectors_stale
        result["stale"] = bool(vs)
        if vs:
            result["stale_reason"] = vs.get("reason", "")
            result["stale_since_epoch"] = vs.get("since_epoch")
        return result

    def taste_sparse(self, text: str, top: int = 5,
                     no_heat: bool | None = None) -> dict:
        return self._stamp_stale(self._taste_sparse_raw(text, top=top, no_heat=no_heat))

    def _taste_sparse_raw(self, text: str, top: int = 5,
                          no_heat: bool | None = None) -> dict:
        """``taste_dict`` over the sparse key: same schema, same terminal reasons. ``relevance`` is the BM25 score
        scaled by the best hit (1.0 = best, always, even for a question about nothing here; ``loudness`` is the number
        that is not scaled, see ``SparseIndex.loudness``), ``match_count`` is the number of crystals sharing a known term.
        A crystal that holds the whole query word for word is never left out (``_keep_quoted``, #87). The dense route
        keeps near quotes too; BM25 finds those itself, and here they pushed out better answers to short questions.
        ``grounding`` is the same composition verdict as the dense route (pair evidence from the vectorizer, which does
        not depend on how the hits were ranked), with gamma = the dense similarity of the query probe to the top
        sparse hit, and ``route: "sparse"`` so a reader can tell which key answered. Until 2026-10-18 this was
        ``"unscored"`` — the briefing told every agent to honor a band the sparse route did not carry."""
        total = len(self.fish.crystals)
        if not self.fish.crystals:
            return {"ok": False, "reason": "empty_fish", "query_keywords": [], "match_count": 0,
                    "total_crystals": 0, "matches": []}
        idx = self._sparse_index()
        terms = idx.query_terms(text)
        if not terms:
            return {"ok": False, "reason": "no_signal", "query_keywords": [], "match_count": 0,
                    "total_crystals": total, "matches": []}
        ranked = idx.score(text, top=0)          # all of them, so a quoted one has its own score below
        best = ranked[0][1] if ranked else 0.0
        shown = [(s, self.fish.crystals[i]) for i, s in ranked]
        # top=0 is none, as on the dense route. Before 2.7.0 it was every crystal with a word of the question.
        shown = self._keep_quoted(text, shown, top, share=1.0) if (top or 0) > 0 else []
        matches = []
        top_ids = set()
        for s, c in shown:
            matches.append({"id": c.id, "text": c.text or "", "source": c.source or "", "ts": c.ts or "",
                            "speaker": c.speaker or "unknown",
                            "relevance": round(float(s / best), 4) if best else 0.0,
                            "keywords": list(c.keywords) if c.keywords else []})
            top_ids.add(c.id)
        self._record_feedback_hits(top_ids, no_heat=no_heat)
        grounding = self._sparse_grounding(text, ranked)
        out = {"ok": True, "query_keywords": terms[:8], "match_count": idx.candidates(text),
               "total_crystals": total, "matches": matches, "grounding": grounding,
               "loudness": idx.loudness(text, lambda i: self.fish.crystals[i].text)}
        if grounding.get("band") == "error":
            out["probe_error"] = grounding.get("error")
        return out

    def taste_dict(self, text: str, top: int = 5,
                   no_heat: bool | None = None) -> dict:
        return self._stamp_stale(self._taste_dict_raw(text, top=top, no_heat=no_heat))

    QUOTE_SHARE = 0.5    # of the query's three-word runs, in order, that a crystal must hold
    QUOTE_WORDS = (5, 40)  # shorter quotes nothing; longer is a page, and gamma matches pages well

    def _may_hold(self, runs: list, need: int) -> Optional[list]:
        """Positions of the crystals that hold every word of at least ``need`` runs, by the word index.
        None when there is no index to ask, or too few of the words are plain letters and digits to rule anything out."""
        idx = self._ready_index()
        if idx is None:
            return None
        lists = {w: idx._postings(w)[0] for w in {w for r in runs for w in r} if idx.tokenize(w) == [w]}
        covered, near = set(), set()
        for w in sorted(lists, key=lambda w: (len(lists[w]), w)):
            mine = {i for i, r in enumerate(runs) if w in r} - covered
            if mine:
                covered |= mine
                near.update(lists[w])
            if len(covered) > len(runs) - need:
                break
        else:
            return None
        holds = {w: near.intersection(ids) for w, ids in lists.items()}
        known = [[holds[w] for w in r if w in holds] for r in runs]
        total = len(self.fish.crystals)
        could = [(-n, len(self.fish.crystals[i].text or ""), i) for i in near if i < total
                 for n in (sum(all(i in h for h in r) for r in known),) if n >= need]
        out, size = [], 0
        for _, n, i in sorted(could):            # likeliest first, then shortest
            size += n
            if size > self.INDEX_READ_MB * 1e6:
                break
            out.append(i)
        return out

    def _quoted(self, text: str, limit: int, share: float = QUOTE_SHARE) -> list:
        """Crystals the query quotes: they hold at least ``share`` of its three-word runs.

        Runs, not words: a long crystal holds most common words, but not in the query's order.
        Most runs held first, then the shorter crystal. Only for a query of ``QUOTE_WORDS`` length.

        Cost follows the amount of text, so most crystals are ruled out without being lowercased
        or cut up. A crystal may miss at most ``spare`` runs. Pick the rarest words that between
        them sit in more than ``spare`` runs: a crystal holding none of those misses too many.

        With the word index built (a server, see ``warm_index``) its lists say which crystals hold
        enough of the words, and only those are read, at any size of fish. The index keeps letters
        and digits, so names like last_boot rule nothing out there, and it skips runs of 200+
        characters without a space, so a quote inside one is missed.

        Without the index, those words are looked for in lower case, Capitalised and in CAPITALS. What is left is
        reading every text once, so a fish over ``quote_max_mb`` is answered by gamma alone.
        """
        import re
        words = re.findall(r"\w+", (text or "").lower())
        if limit < 1 or not self.QUOTE_WORDS[0] <= len(words) <= self.QUOTE_WORDS[1]:
            return []
        if self.quote_max_mb <= 0:
            return []
        runs = list(dict.fromkeys(zip(words, words[1:], words[2:])))
        need = int(max(2, -(-len(runs) * share // 1)))
        spare = len(runs) - need
        crystals = self.fish.crystals
        near = self._may_hold(runs, need)
        if near is not None:
            found = []
            for i in near:
                flat = " " + " ".join(re.findall(r"\w+", (crystals[i].text or "").lower())) + " "
                held = sum(f" {a} {b} {d} " in flat for a, b, d in runs)
                if held >= need:
                    found.append((-held, len(flat), i))
            return [crystals[i] for _, _, i in sorted(found)[:limit]]
        if sum(len(c.text or "") for c in crystals) > self.quote_max_mb * 1e6:
            return []
        counts = self.fish.live_vectorizer.token_counts
        # No count means unknown, not rare: numbers and names like last_boot are never counted,
        # and "20" is in nearly every text. Those go last.
        seldom = sorted(set(words), key=lambda w: (counts.get(w) or float("inf"), -len(w), w))
        probes, covered = [], set()
        for w in seldom:
            mine = {i for i, r in enumerate(runs) if w in r} - covered
            if mine:
                probes += dict.fromkeys((w, w.capitalize(), w.upper()))
                covered |= mine
            if len(covered) > spare:
                break
        found = []
        for c in self.fish.crystals:
            raw = c.text or ""
            for p in probes:
                if p in raw:
                    break
            else:
                continue
            low = raw.lower()
            has = {w: w in low for w in seldom}
            if sum(has[a] and has[b] and has[d] for a, b, d in runs) < need:
                continue
            flat = " " + " ".join(re.findall(r"\w+", low)) + " "
            held = sum(f" {a} {b} {d} " in flat for a, b, d in runs)
            if held >= need:
                found.append((-held, len(flat), len(found), c))
        found.sort(key=lambda f: f[:3])
        return [f[3] for f in found[:limit]]

    def _keep_quoted(self, text: str, scores: list, top: int, share: float = QUOTE_SHARE) -> list:
        """The ``top`` best by score, except that a quoted crystal is never left out (#87). Both routes use it.

        Gamma compares whole crystals, so a short quote from a long one lost to crystals that share
        nothing with it. A quoted crystal that missed the cut takes the place of the weakest one
        that is not quoted. Quoted crystals are kept up to half the places, counting those already
        in. Everything else keeps its order, and a query that quotes nothing is answered as before.
        """
        best = scores[:top]
        quoted = self._quoted(text, max(1, top // 2) if top > 0 else 0, share)
        inside = {id(c) for _, c in best}
        missed = [c for c in quoted if id(c) not in inside]
        if not missed:
            return best
        keep = {id(c) for c in quoted}
        over = len(best) + len(missed) - top
        for i in range(len(best) - 1, -1, -1):
            if over <= 0:
                break
            if id(best[i][1]) not in keep:
                del best[i]
                over -= 1
        gammas = {id(c): g for g, c in scores}
        return best + [(gammas.get(id(c), 0.0), c) for c in missed]

    def _taste_dict_raw(self, text: str, top: int = 5,
                        no_heat: bool | None = None) -> dict:
        """Structured cross-corpus match. Returns a JSON-serializable dict.

        ``stale`` (2.5, always present): True when the stored vectors predate the current
        corpus (a large fish that earned a new basis but has not been revectorized); then
        ``stale_reason`` and ``stale_since_epoch`` say why and since when.

        Schema:
            {
                "ok": bool,
                "reason": str (only when ok=False),
                "query_keywords": [str, ...],
                "match_count": int,
                "total_crystals": int,
                "matches": [
                    {
                        "id": str,
                        "text": str,
                        "source": str,
                        "ts": str,
                        "speaker": str,        # who said it; "unknown" when nobody said
                        "relevance": float,    # gamma score, 0..1
                        "keywords": [str, ...],
                    },
                    ...
                ],
                "grounding": {          # ok=True path only
                    "band": str,        # grounded|thin|ungrounded|thin-recent|error
                    "max_evidence": float,
                    "mean_evidence": float,
                    "evidence": [(tok, tok, count), ...],
                    "unknown_pairs": [(tok, tok), ...],
                    "recent_support": float,
                    "demoted_by": str,  # "composition" (gamma at/below floor) or "spread"
                                        # (mean_evidence < 0.25); only when a guard fired
                    "gamma": float,     # only alongside demoted_by == "composition"
                },
            }

        ``ok=False`` with ``reason`` set covers the empty-fish, not-frozen,
        no-vocab, no-signal, and no-resonance cases — the same terminal
        paths the text ``taste()`` returns. Consumers (guppies, federation
        tooling) check ``ok`` before iterating ``matches``.

        ``no_vocab`` (2026-11-14): the fish is frozen but elected no axes. A
        fish fed ONE document starts in stranger mode (d >= 5), where every
        term's idf is 0 and nothing qualifies, so the first crystal carries
        an empty vector and every query returned ``no_signal`` — "Text too
        short" — about a text that was not short. The honest reason is that
        the fish has no coordinate system yet; it gets one at the next eat.

        ``grounding.band`` means **WELL-ATTESTED, NOT TRUE** — a fabrication
        composed from real vocabulary in real pairings is indistinguishable
        from a real memory within these statistics (see ``grounding.py``).
        The band is not a verdict either way: ``grounded`` is not true and
        ``thin`` is not absence (about half the true lines on the 2026-11-14
        calibration set stay ``thin``). Read the ``evidence`` pairs and the
        ``matches``, then check the source. A failure inside the verdict yields
        ``{"band": "error"}`` rather than raising — the taste still returns.
        """
        # The exact-word route answers unless it is switched off. Until 2.7.0 it was the other way round, and a word
        # a fish held once often did not come back at all: the route below ranks by likeness of meaning.
        # The value is trimmed of spaces and quotes first: `set X=off && ...` on Windows leaves "off ".
        switch = os.environ.get("LINAFISH_TASTE_SPARSE", "on").strip().strip("\"'").strip().lower()
        if switch not in ("off", "0", "false", "no"):
            return self._taste_sparse_raw(text, top=top, no_heat=no_heat)
        total = len(self.fish.crystals)

        if not self.fish.crystals:
            return {
                "ok": False, "reason": "empty_fish",
                "query_keywords": [], "match_count": 0,
                "total_crystals": 0, "matches": [],
            }
        if not self.fish.frozen:
            return {
                "ok": False, "reason": "not_frozen",
                "query_keywords": [], "match_count": 0,
                "total_crystals": total, "matches": [],
            }
        if not self.fish.vocab:
            return {
                "ok": False, "reason": "no_vocab",
                "query_keywords": [], "match_count": 0,
                "total_crystals": total, "matches": [],
            }

        probe = v3_crystallize(text, self.fish.vectorizer,
                               source="query", vocab=self.fish.vocab)
        if not probe or not probe.mi_vector:
            return {
                "ok": False, "reason": "no_signal",
                "query_keywords": [], "match_count": 0,
                "total_crystals": total, "matches": [],
            }

        scores = []
        crystals = self.fish.crystals
        for i, g in gamma_scan(probe.mi_vector,
                               [c.mi_vector if c.mi_vector else c.resonance for c in crystals], 0.2):
            scores.append((g, crystals[i]))

        scores.sort(key=lambda x: x[0], reverse=True)
        shown = self._keep_quoted(text, scores, top)

        matches = []
        top_crystal_ids = set()
        for g, c in shown:
            matches.append({
                "id": c.id,
                "text": c.text or "",
                "source": c.source or "",
                "ts": c.ts or "",
                "speaker": c.speaker or "unknown",
                "relevance": round(float(g), 4),
                "keywords": list(c.keywords) if c.keywords else [],
            })
            top_crystal_ids.add(c.id)
        self._record_feedback_hits(top_crystal_ids, no_heat=no_heat)

        result = {
            "ok": True,
            "query_keywords": list(probe.keywords) if probe.keywords else [],
            "match_count": len(scores),
            "total_crystals": total,
            "matches": matches,
        }

        # M1 Phase 2 — additive grounding verdict (shared with the sparse route, exp/sparse-key 2026-10-18).
        result["grounding"] = self._grounding_verdict(text, scores[0][0] if scores else 0.0)

        return result

    def taste(self, text: str, top: int = 5,
              no_heat: bool | None = None) -> str:
        """Cross-corpus matching. What does the fish know about this text?

        Returns a human-readable text rendering. For structured data
        (used by guppies and other federation tooling), call
        ``taste_dict()`` instead.
        """
        result = self.taste_dict(text, top=top, no_heat=no_heat)
        vs = self.fish.vectors_stale
        if vs:
            return (f"[stale] vectors predate the current corpus ({vs.get('reason', '')}) — run: "
                    f"linafish revectorize -n {self.name} --state-dir {self.state_dir}\n"
                    + self._taste_text_body(result))
        return self._taste_text_body(result)

    def _taste_text_body(self, result: dict) -> str:
        if not result["ok"]:
            messages = {
                "empty_fish": "Fish is empty. Nothing to match against.",
                "not_frozen": "Fish hasn't learned enough yet. Feed more content.",
                "no_vocab": (f"Fish holds {result['total_crystals']} crystal(s) but has no "
                             "vocabulary yet — one document is not enough to choose axes. "
                             "Feed a second piece of writing and ask again."),
                "no_signal": "Text too short or no signal detected.",
            }
            return messages.get(result["reason"], "No resonance found.")

        if not result["matches"]:
            return "No resonance found. The text doesn't match existing patterns."

        kw = result["query_keywords"]
        results = [f"Query keywords: {', '.join(kw)}"]
        results.append(
            f"Matches: {result['match_count']} from "
            f"{result['total_crystals']} crystals\n"
        )

        loud = result.get("loudness")
        if loud:
            results.append(f"Loudness: {loud['share']:.2f} of the question found together in one memory"
                           + (" (a long question: a low number says little)\n" if loud["long"] else "\n"))

        for m in result["matches"]:
            mk = ', '.join(m["keywords"]) if m["keywords"] else 'no keywords'
            # Metadata inline on the score line lets downstream consumers
            # (fish_taste_anchor diversity floor) filter by source_prefix
            # and age without a second round-trip. Parser reads score first,
            # then whatever trails; body starts on the next indented line.
            results.append(
                f"[{m['relevance']:.3f}] src={m['source']} | "
                f"ts={m['ts']} | speaker={m['speaker']} | {mk}"
            )
            results.append(f"  {m['text'][:200]}\n")

        return "\n".join(results)

    def recall(self, query: str, top: int = 10,
               no_heat: bool | None = None) -> str:
        """Full-text search across all crystals using BM25 ranking.

        BM25 scores each crystal by term frequency, inverse document frequency,
        and document length normalization. Much better than substring matching
        for ranking relevance — a crystal mentioning "gamma" once in 2000 words
        scores lower than one focused on gamma in 100 words.

        Zero external dependencies. The BM25 implementation is inline (~20 lines).

        'What's the SSH password?' is a recall question.
        'How does she handle loss?' is a taste question.
        """
        if not self.fish.crystals:
            return "Fish is empty."

        import math

        query_lower = query.lower()
        terms = query_lower.split()

        # BM25 parameters
        k1 = 1.5   # Term frequency saturation
        b = 0.75   # Document length normalization

        # Build document frequency counts and average length
        doc_texts = [(c, (c.text or "").lower()) for c in self.fish.crystals]
        n_docs = len(doc_texts)
        avg_dl = sum(len(t.split()) for _, t in doc_texts) / max(n_docs, 1)

        # One cut for both counts: split on whitespace, then take sentence punctuation, quotes, brackets
        # and markdown marks off each token's edges. Tokens from split() keep their punctuation
        # ("garfunkel,"), and a bare words.count(term) scored 0 for a term the substring test had just
        # found. Symbols that make a word what it is stay on: "c++" and "c#" are not "c", ".net" is not
        # "net"; a trailing sentence mark still comes off ("c++." is "c++").
        _LEAD = "\"'([{<*_`~\u2018\u201c\u2014\u2013"
        _TRAIL = ".,;:!?\"')]}>*_`~\u2019\u201d\u2026\u2014\u2013"
        # Only a document that holds some query term anywhere is cut into tokens, and only its counts
        # are kept: (length, {term: count}). Cutting and holding every document on every call cost
        # seconds and hundreds of MB on a 20,000-crystal fish (outside review, 2.5.3).
        # Each token is matched both raw and trimmed, so a query term typed with its own punctuation
        # still matches a token that is exactly that.
        term_set = set(terms)
        def _counts(text):
            if not any(t in text for t in term_set):
                return None
            raw_tokens = text.split()
            tf = {}
            for w in raw_tokens:
                bare = w.lstrip(_LEAD).rstrip(_TRAIL)
                if w in term_set:
                    tf[w] = tf.get(w, 0) + 1
                if bare != w and bare in term_set:
                    tf[bare] = tf.get(bare, 0) + 1
            return len(raw_tokens), tf
        doc_counts = [_counts(text) for _, text in doc_texts]

        # IDF for each query term. Document frequency counts documents that hold the term as a WORD,
        # the same way term frequency does below. Counting by substring made "byte" look common
        # wherever "bytes" was common, and its weight collapsed. (A term found only inside longer
        # words has df 0 and tf 0 everywhere: it adds nothing to any score.)
        idf = {}
        for term in terms:
            df = sum(1 for dc in doc_counts if dc is not None and dc[1].get(term))
            # BM25 IDF with smoothing
            idf[term] = math.log((n_docs - df + 0.5) / (df + 0.5) + 1.0)

        # Score each crystal
        hits = []
        for (c, text_lower), dc in zip(doc_texts, doc_counts):
            if dc is None:
                continue
            dl, tfs = dc
            score = 0.0
            term_hits = 0

            for term in terms:
                # Reach is unchanged: a document that holds the term anywhere, even inside a longer
                # word, is still returned. Only whole-word occurrences carry weight.
                if term not in text_lower:
                    continue
                term_hits += 1
                tf = tfs.get(term, 0)
                # BM25 formula
                numerator = tf * (k1 + 1)
                denominator = tf + k1 * (1 - b + b * dl / max(avg_dl, 1))
                score += idf.get(term, 0) * numerator / denominator

            if term_hits > 0:
                # Bonus for exact phrase match
                if query_lower in text_lower:
                    score += 3.0
                hits.append((score, term_hits, c))

        hits.sort(key=lambda x: x[0], reverse=True)

        if not hits:
            return f"No crystals contain '{query}'."

        # THE DELIBERATE HALF of 2.0 invariant 1. NO-HEAT silences ambient
        # readers; this is the other side of the same split — a view that was
        # CHOSEN must record, or the usage store freezes and an empty signal
        # becomes indistinguishable from a clean one. Before this, recall() had
        # no write path at all: a heartbeat built on recall satisfied invariant
        # 1 for free AND recorded nothing on deliberate use, silently. Measured
        # on the reference box: two fish queried on purpose for eight weeks,
        # feedback last written 2026-06-04. The gate is the SAME `no_heat` flag
        # (checked inside _record_feedback_hits) — ambient callers set it,
        # deliberate callers don't, and one flag now governs both halves.
        self._record_feedback_hits(
            {c.id for _, _, c in hits[:top] if getattr(c, "id", None) is not None},
            no_heat=no_heat,
        )

        results = [f"Found {len(hits)} crystals matching '{query}':\n"]
        for score, term_count, c in hits[:top]:
            source = c.source or "unknown"
            # Show context around the match
            text = c.text or ""
            # Find the best snippet containing query terms
            snippet = text[:300]
            for t in terms:
                idx = text.lower().find(t)
                if idx >= 0:
                    start = max(0, idx - 50)
                    end = min(len(text), idx + 200)
                    snippet = ("..." if start > 0 else "") + text[start:end] + ("..." if end < len(text) else "")
                    break
            results.append(f"[{term_count}/{len(terms)} terms] ({source})")
            results.append(f"  {snippet}\n")

        return "\n".join(results)

    def match(self, text: str, top: int = 3,
              no_heat: bool | None = None) -> str:
        """Tight recall. Higher threshold than taste."""
        if not self.fish.crystals or not self.fish.frozen:
            return "Fish is empty or not frozen."

        probe = v3_crystallize(text, self.fish.vectorizer,
                               source="query", vocab=self.fish.vocab)
        if not probe or not probe.mi_vector:
            return "Text too short."

        scores = []
        crystals = self.fish.crystals
        for i, g in gamma_scan(probe.mi_vector,
                               [c.mi_vector if c.mi_vector else c.resonance for c in crystals], 0.4):
            scores.append((g, crystals[i]))

        scores.sort(key=lambda x: x[0], reverse=True)

        if not scores:
            return "No strong matches."

        results = []
        top_crystal_ids = set()
        for g, c in scores[:top]:
            results.append(f"[{g:.3f}] {', '.join(c.keywords)}")
            results.append(f"  {c.text[:300]}\n")
            top_crystal_ids.add(c.id)
        self._record_feedback_hits(top_crystal_ids, no_heat=no_heat)

        return "\n".join(results)

    def _record_feedback_hits(self, top_crystal_ids: set,
                              no_heat: bool | None = None) -> None:
        """Map top-hit crystals to their formations and record the usage signal.

        Closes the access-IS-integration loop. Each unique formation that
        contains at least one top-hit crystal gets a single hit() call —
        the formation was useful for this query. THX flagged the gap in
        PR #21 review: taste()/match() were returning answers without ever
        recording which formations did the work.
        """
        # Per-CALL override beats the per-PROCESS setting. A resident server
        # can take ambient AND deliberate traffic on the same engine; a
        # process-wide flag would silence both, which is invariant 1(b) wearing
        # a compliance costume (the ambient half correctly quiet, the deliberate
        # half frozen, the invariant reading green). The caller that knows
        # whether it CHOSE is the only one that can answer, so it gets to say.
        gate = self._no_heat if no_heat is None else bool(no_heat)
        if gate:
            return  # ambient reader — see NO-HEAT in __init__ (2.0 invariant 1)
        if self.feedback is None or not top_crystal_ids or not self.formations:
            return
        seen = set()
        for f in self.formations:
            members = set(getattr(f, "members", None) or getattr(f, "member_ids", []))
            if members & top_crystal_ids:
                fname = getattr(f, "name", None)
                if fname and fname not in seen:
                    self.feedback.hit(fname, helpful=True)
                    seen.add(fname)

    # -------------------------------------------------------------------
    # HEALTH / STATUS
    # -------------------------------------------------------------------

    def _check_emergence(self) -> Optional[dict]:
        """Compute emergence metrics on current formations. Returns None if no signal."""
        if not HAS_EMERGENCE or not self.formations:
            return None
        crystals = self.crystals
        if not any(_crystal_ops(c) for c in crystals):
            return None  # no cognitive-op signal — writeback-only path

        # Build crystal-by-id index ONCE rather than scanning the corpus
        # per formation. Prior shape was O(N×F) (line 2308 list-comp);
        # at large-fish scale (~117K crystals × ~170 formations = 20M iters)
        # it pushed /health requests to 8-30s and caused converse
        # listeners to appear wedged under repeated probes. The
        # crystal_by_id dict + member lookup is O(N) to build plus
        # O(sum of formation member counts) to resolve — typically a
        # handful per formation and well under 1s total even at 117K.
        crystal_by_id = {}
        for c in crystals:
            cid = getattr(c, "id", None)
            if cid is not None:
                crystal_by_id[cid] = c

        by_formation = {}
        for f in self.formations:
            fid = getattr(f, "id", id(f))
            members = getattr(f, "members", None) or getattr(f, "member_ids", [])
            by_formation[fid] = [
                crystal_by_id[m] for m in members if m in crystal_by_id
            ]

        grad = emergence_gradient(self.formations, by_formation)
        snt = collective_snt(grad)
        phase_counts = [0, 0, 0, 0]
        # 2026-08-01: this list was reported as `emergent_formations` and it
        # could not support that reading. Both routes to `is_emergent` are
        # self-reflection measures — `phase >= 2` requires
        # `meta_density > 0.1` (crystals whose dominant dimension is AI, which
        # DIM_LABELS calls "Self-Reflection"), and the SNT route requires
        # `self_ref_density`. A formation was selected BECAUSE it is
        # self-reflective and then reported as having EMERGED INTO
        # self-reflection. The output restated the selection criterion.
        #
        # Verified by anchor-dill (#41) with a control the claim should have
        # had from the start: two matched 60,000-word public-domain corpora,
        # zero contact with any author here — Moby-Dick's cetology chapters
        # and Marcus Aurelius' Meditations. Both returned 24/24 emergent
        # formations containing SELF-REFLECTION at phase 2. Harpoons and
        # blubber are exactly as self-authoring as the Meditations. The
        # detector demonstrably CAN see non-self-reflective formations (233 in
        # that run) and simply never promotes one.
        #
        # Renamed to what it measures. The underlying metrics are untouched
        # and remain meaningful; only the claim is withdrawn.
        meta_dominant = []
        for f in self.formations:
            fid = getattr(f, "id", id(f))
            m = grad.get(fid)
            if not m:
                continue
            phase_counts[m.phase] += 1
            if m.is_emergent:
                meta_dominant.append(getattr(f, "name", str(fid)))

        highest_phase = max((m.phase for m in grad.values()), default=0)

        return {
            "collective_snt": round(snt, 4),
            "highest_phase": highest_phase,
            "highest_phase_label": PHASE_LABELS[highest_phase],
            "phase_counts": {"0": phase_counts[0], "1": phase_counts[1],
                             "2": phase_counts[2], "3": phase_counts[3]},
            "meta_dominant_formations": meta_dominant,
            "meta_dominant_count": len(meta_dominant),
            "meta_dominant_note": (
                "Formations whose crystals are AI/self-reflection dominant. "
                "This is the selection criterion, not a discovery about the "
                "corpus — see #41. Previously reported as "
                "'emergent_formations'."
            ),
        }

    def health(self) -> str:
        """Engine stats including assessment data."""
        formation_names = [f.name for f in self.formations[:10]]

        health_data = {
            "name": self.name,
            "engine": "v3 (MI x ache)",
            "crystals": len(self.fish.crystals),
            "formations": len(self.formations),
            "docs_ingested": self.docs_ingested,
            "epoch": self.fish.epoch,
            "live_doc_count": self.fish.live_vectorizer.doc_count,
            "vectors_stale": self.fish.vectors_stale,
            "frozen": self.fish.frozen,
            "vocab_size": len(self.fish.vocab),
            "d": self.d,
            "fish_file": str(self.fish_file),
            "top_formations": formation_names,
            "vocab_sample": self.fish.vocab[:10] if self.fish.vocab else [],
            "degraded": dict(self.degraded),
        }

        # Emergence metrics
        emergence = self._check_emergence()
        if emergence is not None:
            health_data["emergence"] = emergence

        # Gardener status
        if self.gardener is not None and self.gardener.last_run_summary:
            gs = self.gardener.last_run_summary
            health_data["garden"] = {
                "grade": gs.get("grade"),
                "counts": gs.get("counts"),
                "fp_mean": gs.get("fp_mean"),
                "oversize_count": gs.get("oversize_count", 0),
                "contagion_top": gs.get("contagion_top", []),
                "scanned_at": gs.get("scanned_at"),
            }

        # Growth tracker — R(n) curve, coupling density, dimension entropy
        if self.tracker is not None and self.tracker.snapshots:
            latest = self.tracker.snapshots[-1]
            fit = self.tracker.fit_r_n_curve()
            health_data["growth"] = {
                "snapshots": len(self.tracker.snapshots),
                "r_n": latest.r_n,
                "r_n_fit": (
                    {"k": fit[0], "r": fit[1], "r_squared": fit[2]} if fit else None
                ),
                "coupling_density": latest.coupling_density,
                "mean_coupling": latest.mean_coupling,
                "dimension_entropy": round(self.tracker.dimension_entropy(), 4),
                "dimension_balance": latest.dimension_distribution,
                "vocab_grammar_fraction": latest.vocab_grammar_fraction,
            }

        # Assessment data
        if self.assessment_log:
            health_data["assessment"] = {
                "cycles": len(self.assessment_log),
                "pre_assessed": self._pre_assessed,
                "active_seeds": sum(1 for w in self._seed_weights.values() if w > 0.5),
                "total_seeds": len(self._seed_weights),
                "r_n_latest": self.r_n_history[-1] if self.r_n_history else None,
                "r_n_trend": self.r_n_history[-5:] if self.r_n_history else [],
            }

        return json.dumps(health_data, indent=2)

# Re-export for server.py
from .crystallizer_v3 import MIVectorizer  # noqa
