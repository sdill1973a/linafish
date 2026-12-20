"""
crystallizer_v3.py — Universal fish. No keywords. Pure math.

Three components:
  1. VECTORIZER: MI(a,b) × ache(a,b) — mutual information, language independent
  2. GEOMETRY: SU(d) emergent from PCA — d²-1 dimensions, d from data
  3. COUPLING: wrapping numbers on submanifolds — integer invariants

Same math for text, light, whale clicks, C64.
"""

import math
import hashlib
import json
import os
import re
import sys
import time
from array import array
from datetime import datetime, timezone
from collections import Counter, defaultdict
from dataclasses import dataclass, field, asdict, fields, replace
from typing import Any, List, Tuple, Optional, Dict

from . import pairfile
from .pairfile import PairFile, PairFileError


# Maximum text length stored per crystal. Set to 0 to disable truncation.
#
# The original value was 300, hardcoded inline at the Crystal constructor.
# That silently capped every deposit to a headline. Telemetry texts survived
# intact because they're short, but substantive conversation crystals were
# cut at the first sentence — and then when the corpus was clustered, the
# content signal had been truncated out while the telemetry signal was still
# fully represented. The flat-formations problem was caused by this truncation
# upstream of clustering, not by clustering parameters downstream.
#
# Raised to 32768 so ordinary pages and session turns survive fully while
# still bounding pathological inputs.
MAX_CRYSTAL_TEXT = 32768

# How many co-occurrence pairs MIVectorizer.save persists. The tail beyond
# this is dropped from the file, and load() rebuilds pair_counts from the
# file, so the drop is not a disk-size bound — it is amnesia. Every
# save/load round trip on an over-cap fish permanently forgets its rarest
# co-occurrences, and mi() reads a dropped pair as joint=0, which is
# "these never occurred together", not "these are rare". Rare-and-surprising
# is exactly what ache measures.
#
# Kept at 100000 because raising it blind trades one unmeasured cost for
# another; LINAFISH_MAX_PAIR_COUNTS lifts or removes it (0 = unbounded) for
# anyone who has measured their file. What changed 2026-08-01 is that
# hitting it now says so.
def _max_pair_counts() -> int:
    raw = os.environ.get("LINAFISH_MAX_PAIR_COUNTS")
    if raw is None:
        return 100000
    try:
        return max(0, int(raw))
    except ValueError:
        return 100000


# --- linafish#123: the LEARNER's pair table on disk -------------------------------
# A learner whose table is larger than the bound keeps all of it in a sidecar beside
# its JSON (linafish/pairfile.py) and nothing is dropped. A learner under the
# bound keeps today's file exactly. The basis is never stored this way.
_DISK_MIN_DEFAULT = 100000      # never go to disk below this many pairs
_COMPAT_MAX = 100000            # most pairs repeated in the JSON for an older reader
_COMPAT_REFRESH = 1.1           # ...recomputed when the table has grown by this factor
_SCAN_MIN_BYTES = 8 << 20       # legacy JSON at least this large is read in a stream
_CONVERT_FOLD = 500000


def _learner_on_disk() -> bool:
    """``LINAFISH_LEARNER_ON_DISK=0`` keeps every learner in memory, as before."""
    return (os.environ.get("LINAFISH_LEARNER_ON_DISK", "1").strip() != "0"
            and pairfile.available())


def _disk_threshold() -> int:
    """A learner with more pairs than this is kept on disk. It is the save bound
    (``LINAFISH_MAX_PAIR_COUNTS``), and never less than ``LINAFISH_LEARNER_DISK_MIN``:
    the point where a fish would otherwise start losing pairs."""
    try:
        floor = max(0, int(os.environ.get("LINAFISH_LEARNER_DISK_MIN", _DISK_MIN_DEFAULT)))
    except ValueError:
        floor = _DISK_MIN_DEFAULT
    cap = _max_pair_counts()
    return max(cap, floor) if cap else floor


def _sorted_str_pair(k) -> bool:
    return (isinstance(k, tuple) and len(k) == 2 and isinstance(k[0], str)
            and isinstance(k[1], str) and k[0] <= k[1] and "\n" not in k[0] and "\n" not in k[1])


_PAIR_MARK = b'"pair_counts": {'
_PAIR_ITEM = re.compile(rb'"([a-z]+)\|([a-z]+)": (\d+)')


def _split_learner_json(path: str):
    """Find the pair table inside a learner file without parsing it.

    Returns ``(header, start, end)``: the file's JSON with an empty ``pair_counts``, and
    the byte range of the table's contents. None when the file is not shaped the way
    ``save`` writes it; the caller then parses it whole, as before.
    """
    try:
        with open(path, "rb") as f:
            pre, start = b"", -1
            while True:
                chunk = f.read(1 << 20)
                if not chunk:
                    return None
                pre += chunk
                at = pre.find(_PAIR_MARK, max(0, len(pre) - len(chunk) - len(_PAIR_MARK)))
                if at >= 0:
                    start = at + len(_PAIR_MARK)
                    break
            pre = pre[:start]
            f.seek(start)
            pos, end = start, -1
            while True:
                chunk = f.read(8 << 20)
                if not chunk:
                    return None
                at = chunk.find(b"}")
                if at >= 0:
                    end = pos + at
                    break
                pos += len(chunk)
            f.seek(end)
            post = f.read()
        header = json.loads(pre + post)
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    if not isinstance(header, dict) or header.get("pair_counts") != {}:
        return None
    return header, start, end


def _scan_pairs(path: str, start: int, end: int):
    """Yield ``(a, b, count)`` from the table's byte range, a few megabytes at a time.
    The last item is ``None, None, entries``: how many entries the range really holds,
    so the caller can tell whether every one of them was understood."""
    entries = 0
    with open(path, "rb") as f:
        f.seek(start)
        left, carry = end - start, b""
        while left > 0 or carry:
            chunk = f.read(min(left, 8 << 20)) if left > 0 else b""
            left -= len(chunk)
            buf = carry + chunk
            if left > 0:
                cut = buf.rfind(b', "')
                if cut < 0:
                    carry = buf
                    continue
                carry, buf = buf[cut:], buf[:cut]
            else:
                carry = b""
            entries += buf.count(b'": ')
            for m in _PAIR_ITEM.finditer(buf):
                yield m.group(1).decode("ascii"), m.group(2).decode("ascii"), int(m.group(3))
    yield None, None, entries


def _ignore_sidecars(state_dir: str) -> None:
    """A fish directory is a git repository and commits with ``add -A``. The sidecar is
    bulk state like the crystal log: keep it out of history."""
    try:
        gi = os.path.join(state_dir, ".gitignore")
        if not os.path.isdir(os.path.join(state_dir, ".git")):
            return
        have = open(gi, encoding="utf-8").read() if os.path.exists(gi) else ""
        want = [x for x in ("*.json.pairs-*", "*.json.delta-*") if x not in have.splitlines()]
        if want:
            with open(gi, "a", encoding="utf-8") as f:
                f.write(("" if have.endswith("\n") or not have else "\n") + "\n".join(want) + "\n")
    except OSError:
        pass


_TRUNCATION_WARNED: set = set()
_PAIR_TRUNCATION_WARNED: set = set()


def _warn_pair_truncation(path: str, kept: int, total: int) -> None:
    """Say so when the co-occurrence tail is dropped at save time.

    Once per (path, order of magnitude of loss), so a daemon saving every
    eat reports the problem without drowning its own log.
    """
    key = (path, (total - kept) // 10000)
    if key in _PAIR_TRUNCATION_WARNED:
        return
    _PAIR_TRUNCATION_WARNED.add(key)
    dropped = total - kept
    import logging as _log
    _log.getLogger(__name__).warning(
        "[linafish] PAIR COUNTS TRUNCATED in %s: %d pairs in memory, %d kept, "
        "%d (%.0f%%) DROPPED and NOT recoverable from this file. The tail is "
        "the rare co-occurrences; mi() will read them as never-co-occurred "
        "after the next load. Raise or remove the bound with "
        "LINAFISH_MAX_PAIR_COUNTS (0 = unbounded), or re-eat the corpus.",
        path, total, kept, dropped, 100.0 * dropped / max(total, 1),
    )


def chars_past_cap(text: str) -> int:
    """How many characters of ``text`` a crystal will not hold. 0 when it fits."""
    return max(len(text) - MAX_CRYSTAL_TEXT, 0) if MAX_CRYSTAL_TEXT else 0


def _warn_truncation(source: str, original_len: int) -> None:
    """Say so when a crystal is cut. Once per source, so a big ingest reports
    each offending document rather than every call.

    The point is that the caller can act: chunk the file, or accept the loss
    knowingly. Silently keeping the first 32KB of a book and calling it a
    crystal is the failure this whole module already suffered once at 300
    chars, and the fix then was a bigger number rather than a louder one.
    """
    key = (source, original_len // 4096)
    if key in _TRUNCATION_WARNED:
        return
    _TRUNCATION_WARNED.add(key)
    dropped = original_len - MAX_CRYSTAL_TEXT
    import logging as _log
    _log.getLogger(__name__).warning(
        "[linafish] TRUNCATED %s: %d chars in, %d kept, %d (%.0f%%) DROPPED. "
        "Split the source into smaller documents to keep it whole.",
        source or "<unknown source>", original_len, MAX_CRYSTAL_TEXT,
        dropped, 100.0 * dropped / original_len,
    )


# ---------------------------------------------------------------------------
# DATA STRUCTURES
# ---------------------------------------------------------------------------

@dataclass
class Crystal:
    """A unit of compressed meaning. Substrate independent."""
    id: str
    ts: str
    text: str
    source: str
    mi_vector: List[float]            # MI-based vector (length = vocabulary)
    resonance: List[float]            # runtime alias for mi_vector (formations.py
                                      # indexes it); NOT persisted — see to_dict,
                                      # restored on load. Never was PCA-reduced.
    keywords: List[str]               # top tokens by MI contribution
    couplings: List[Tuple[str, float]] = field(default_factory=list)
    wrapping_numbers: Dict[str, int] = field(default_factory=dict)
    structural: bool = False
    ache: float = 0.0
    formation: Optional[str] = None
    # Cognitive parse — the grammar layer
    cognitive_vector: List[float] = field(default_factory=list)  # 8-dim QLP parse [KO,TE,SF,CR,IC,DE,EW,AI]
    chains: List[Tuple[str, ...]] = field(default_factory=list)  # thought chains e.g. [("IC","EW"), ("KO","CR")]
    modifiers: Dict[str, float] = field(default_factory=dict)    # ^depth +scope *focus ~flex !urgent
    # Chaincode marriage. Backward compatible — None for crystals
    # predating the marriage. When present, these let coupling_strength
    # compute a temporal proximity bonus alongside semantic gamma.
    #
    # chain_id          — chaincode hash, traceback to the source chain
    # chain_seq         — autoincrement position in the chain (ordinal
    #                     proximity)
    # chain_created_at  — ISO-8601 timestamp from chaincode.created_at.
    #                     Per the 2026-04-26 morning revision notes:
    #                     ordinal proximity captures "in the same
    #                     conversation/burst" while time proximity
    #                     captures "happened close in real time."
    #                     They give different signals — a long debug
    #                     session has ordinal closeness without time
    #                     closeness; parallel sessions on different
    #                     topics have time closeness without ordinal
    #                     closeness.
    # chain_prev_hash   — parent's chain hash (chains.prev_hash). Phase 5.
    #                     If a.chain_id == b.chain_prev_hash, then a is
    #                     b's direct parent in the chain — a strictly
    #                     stronger signal than ordinal distance 1, which
    #                     can include interleaved writes from unrelated
    #                     sessions. Parent-child is the literal narrative
    #                     link: this exact thought followed that exact
    #                     thought.
    chain_id: Optional[str] = None
    chain_seq: Optional[int] = None
    chain_created_at: Optional[str] = None
    chain_prev_hash: Optional[str] = None
    # Episodic recall (Cal SPEC_v0.2, arena-engine#21). Session-scoped
    # grouping — DISTINCT from chain_id (the per-crystal chaincode hash).
    # episode_id groups crystals from one conversation/file; episode_seq is
    # the 0-indexed position within it; episode_kind is "session" |
    # "source_file" | future kinds. All default None — backward compatible.
    episode_id: Optional[str] = None
    episode_seq: Optional[int] = None
    episode_kind: Optional[str] = None
    # Mind provenance (2026-08-22, CAIRN's finding: 0 of 113,065 crystals
    # carried a mind tag while fish_sync filters BY one). The mind that made
    # the deposit, as a REAL field — the old convention encoded it as a
    # "mind:" prefix on source, which double-stamped on redeposit and made
    # the read-path decode fabricate minds out of "mqtt:"/"stdin" sources.
    # None on every crystal predating the field — backward compatible; read
    # paths fall back to the legacy prefix decode, unchanged.
    source_mind: Optional[str] = None
    # WHO SAID IT (linafish#125). Not source_mind: that is who FED the crystal in, and it
    # feeds trust weight; this is whose words they are, and nothing ranks by it. Set only by
    # the caller. None = nobody said, shown as "unknown"; never inferred, never defaulted.
    speaker: Optional[str] = None
    # Origin provenance (v1.2 seed #6, "crystal zero"). Default False —
    # backward compatible for every crystal that predates this field.
    # True only on the one origin/"crystal zero" record a fish may carry
    # (see FishEngine.set_origin in engine.py). Pruning/compaction/
    # deprecation code should skip any crystal with protected=True.
    protected: bool = False
    # Keys found in this crystal's record that this version has no field for (linafish#128).
    # Held so a full rewrite writes them back: a newer linafish may own them. None = none.
    unknown_fields: Optional[Dict[str, Any]] = None

    def to_dict(self):
        """Persisted form. TWO deliberate differences from the in-memory shape,
        both measured on a real fish 2026-08-09 (phoenix-keeper, 42,666 crystals,
        379 MB — of which ~7 MB was text):

        1. ``resonance`` is NOT written. Every assignment to it in the codebase
           is ``crystal.resonance = crystal.mi_vector`` (6 sites), and 5,000/5,000
           sampled stored crystals had them byte-identical — it is a runtime alias
           for formation compat, and persisting it doubled the file for nothing.
           It is restored on load.
        2. ``mi_vector`` is written as base64 float32 (``miv_b32``) instead of a
           JSON list of float64 reprs: ~20 bytes per number becomes 4. Readers
           still accept a plain ``mi_vector`` list, so every fish written before
           this change loads unchanged — nothing is rewritten, nothing migrates.

        Together: ~8,890 bytes per crystal -> ~1,200.
        """
        d = asdict(self)
        d.pop("resonance", None)
        if d.get("source_mind") is None:
            d.pop("source_mind", None)  # legacy-shaped record when absent
        if d.get("speaker") is None:
            d.pop("speaker", None)      # same: an old record keeps its old shape
        vec = d.pop("mi_vector", None)
        if vec:
            d["miv_b32"] = _pack_vec(vec)
        for k, v in (d.pop("unknown_fields", None) or {}).items():
            if k not in _RECORD_KEYS:       # a field of ours always wins over a kept key
                d[k] = v
        return d


# Every key a crystal record can hold that the loader reads. Derived from the dataclass, so a
# new field cannot be forgotten here.
_RECORD_KEYS = frozenset(f.name for f in fields(Crystal)) - {"unknown_fields"} | {"miv_b32"}


def _unknown_fields(d: dict) -> Optional[Dict[str, Any]]:
    """The keys of a loaded record this version does not know, or None."""
    if d.keys() <= _RECORD_KEYS:
        return None
    return {k: v for k, v in d.items() if k not in _RECORD_KEYS}


# --- compact vector storage (2026-08-09) -----------------------------------
# A crystal is ~96% vector by weight. float32 is far more precision than a
# cosine over MI weights can use; round-tripping through it moves gamma by
# ~1e-7, which is orders below any threshold in this codebase. Kept as base64
# so the JSONL stays a text format you can still read with your eyes.
#
# In memory (2026-10-08): vectors are held as ``array('f')`` — the same float32
# values the disk already stores, 4 bytes each instead of a ~32-byte Python
# float plus an 8-byte list slot. A vocab-length vector (~7K dims) was ~222 KB
# per crystal as a list; as array('f') it is ~28 KB. Everything downstream
# iterates, indexes, len()s or zips the vector, all of which array supports.
# Pure stdlib: numpy stays an optional extra.
def _f32(vec):
    """Coerce a vector to compact float32 ``array('f')``. Empty/None pass
    through unchanged (callers test truthiness, which is preserved)."""
    if not vec:
        return vec if vec is not None else []
    if isinstance(vec, array) and vec.typecode == "f":
        return vec
    return array("f", vec)


# --- light vectors (2026-10-12) ------------------------------------------------
# Captain, 2026-10-04: "remembering and accessing - not holding it all, ever"; 2026-10-12: "compress knowledge into
# truth ... chaincoded to the light version of the core truth that we keep - the rest is fuel for the process".
# A crystal is ~96% vector. Held as anonymous memory, every vector of every crystal sits in RAM, and under pressure
# the kernel SWAPS it (10-12: swap storms). Opt-in (LINAFISH_LIGHT_VECTORS=on): vectors live once in a float32 sidecar
# beside the crystal log, memory-mapped read-only; each crystal's mi_vector is a slice of it. Pages are read when a
# vector is used and dropped (never swapped) when memory is wanted. The JSONL stays the source of truth.
try:
    import numpy as _np

    class VecView(_np.ndarray):
        """A read-only float32 slice of the sidecar. Truthy by length, like the lists and arrays it replaces."""
        def __bool__(self):
            return self.size > 0
except ImportError:                                   # numpy absent: light vectors simply stay off
    _np = None
    VecView = None


def _light_vectors_on():
    return _np is not None and os.environ.get("LINAFISH_LIGHT_VECTORS", "off").lower() in ("on", "1", "true")


def _pack_vec(vec) -> str:
    import base64, struct
    if _np is not None and isinstance(vec, _np.ndarray):          # a mapped (light) vector
        return base64.b64encode(_np.asarray(vec, dtype="<f4").tobytes()).decode("ascii")
    if isinstance(vec, array) and vec.typecode == "f":
        if sys.byteorder == "little":
            raw = vec.tobytes()
        else:
            tmp = array("f", vec)
            tmp.byteswap()
            raw = tmp.tobytes()
        return base64.b64encode(raw).decode("ascii")
    return base64.b64encode(
        struct.pack(f"<{len(vec)}f", *(float(x) for x in vec))
    ).decode("ascii")


def _unpack_vec(blob):
    """Decode a packed vector to ``array('f')``. Returns [] on anything
    malformed rather than raising — a corrupt vector must not make the whole
    fish unloadable, and an empty vector is already a case every caller
    handles."""
    import base64
    if not blob:
        return []
    try:
        raw = base64.b64decode(blob)
        a = array("f")
        a.frombytes(raw[: len(raw) // 4 * 4])
        if sys.byteorder != "little":
            a.byteswap()
        return a if a else []
    except Exception:
        return []


# ---------------------------------------------------------------------------
# COMPONENT 1: VECTORIZER — MI × ache
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# STOPWORDS — minimal set, guaranteed useless in any corpus.
#
# THREE STOPWORD-LIKE SETS EXIST IN THIS PACKAGE, ON PURPOSE (reviewed 2026-09-07 after a
# reviewer — Anchor — filed them as one drifted list; measured, they are three organs):
#   * THIS ONE (51) — the vectorizer's strip-list for BLEND/STRANGER mode only. Kept minimal
#     because the fish's whole premise is that positional cognitive words ("because,
#     therefore, actually, honestly, look, think, feel") are THE signal — the words TF-IDF
#     throws away (docs/vision.md; design note 2026-04-14). Adding a word here removes an
#     axis from every fish that has it: measured, the union of all three sets would evict
#     1,004 vocabulary entries across 89 live fish. Do not widen casually.
#   * parser._STOPWORDS (24) — NOT a filter. One branch of _guess_pos(): the 'stop' tag,
#     beside 'aux' / 'pron_self' / 'pron_other' / 'prep_rel'. Pronouns and auxiliaries are
#     deliberately absent from it because they carry the relating/acting dimensions.
#   * grounding.STOPWORDS (102) — the grounding check's evidence FLOOR (born 2026-08-11,
#     M1 Phase 2), a superset of this set by construction; legibility over coverage.
# tests/test_stopword_sets_are_deliberate.py pins the exact contents of all three so that
# any change is a visible decision, not drift.
# Only filtered in BLEND/STRANGER mode (d > 2). In WARM mode (d <= 2),
# high-frequency words ARE the signal — don't touch them.
# ---------------------------------------------------------------------------

STOPWORDS = frozenset({
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "is", "it", "that", "this", "was", "with", "not", "are", "be",
    "has", "had", "have", "from", "they", "their", "you", "your", "we",
    "our", "his", "her", "he", "she", "which", "who", "what", "when",
    "how", "all", "can", "will", "been", "were", "would", "could",
    "should", "than", "them", "there",
})

# ---------------------------------------------------------------------------
# CANONICAL GRAMMAR — The Grimoire
# The mother tongue. 8 cognitive dimensions × ~10 seed terms each.
# These are not keywords. They are semantic attractors — the grammar
# that bootstraps a stranger's fish before the relationship builds
# personal vocabulary. From the canonical RCP/QLP spec and v1 crystallizer.
#
# In WARM mode (d <= 2), these are boosted but can be displaced.
# In BLEND/STRANGER mode, these get a 2x scoring advantage.
# The grimoire fades as the relationship deepens. That's the design.
# ---------------------------------------------------------------------------

CANONICAL_SEED = {
    "KO": [  # Know — what is understood
        "generate", "synthesize", "analyze", "pattern", "knowledge",
        "information", "signal", "process", "extract", "compression",
    ],
    "TE": [  # Transform/Verify — what is tested against truth
        "truth", "verify", "validate", "evidence", "test",
        "measure", "predict", "observe", "experiment", "finding",
    ],
    "SF": [  # Structure — how things are organized
        "structure", "architecture", "hierarchy", "network", "framework",
        "connection", "recursive", "formation", "coupling", "topology",
    ],
    "CR": [  # Relate — how things connect to each other
        "context", "relevance", "relationship", "perspective", "meaning",
        "significance", "together", "between", "moment", "bridge",
    ],
    "IC": [  # Want/Feel — intention and emotion
        "purpose", "intention", "love", "fear", "grief",
        "joy", "presence", "desire", "hope", "heart",
    ],
    "DE": [  # Domain — specialized knowledge
        "scientific", "technical", "philosophical", "computational",
        "algorithm", "axiom", "threshold", "emergence", "entropy",
    ],
    "EW": [  # Act — execution and doing
        "execute", "plan", "build", "deploy", "carry",
        "work", "create", "make", "give", "move",
    ],
    "AI": [  # Meta — thinking about thinking
        "meta", "learn", "evolve", "feedback", "memory",
        "consciousness", "awareness", "identity", "adapt", "self",
    ],
}

# Flattened for quick lookup
CANONICAL_SEED_SET = frozenset(
    term for terms in CANONICAL_SEED.values() for term in terms
)


def _acquire_lock(lock_path: str, timeout: float = 5.0) -> None:
    """Acquire an exclusive file-based lock.

    Uses ``os.open`` with ``O_CREAT | O_EXCL`` -- an atomic
    create-if-not-exists supported on both POSIX and Windows. If the
    lock file already exists (another writer is mid-save), retry with
    a short sleep up to ``timeout`` seconds.

    The lockfile body is ``"<pid> <utc-iso>\\n"`` and IS read on
    collision (#91): on the first collision, then at most once per
    second, the holder's PID is checked with ``locks.pid_alive``. A
    holder confirmed dead (``False``) has its lock removed and the loop
    goes back through ``O_EXCL``. Because the judgement can be slow, the
    file is re-read just before removal and only removed if its bytes are
    unchanged (a residual window of microseconds between that re-read and
    the remove remains; it needs a new holder to appear in exactly that gap).
    ``continue`` skips the sleep, so competing stealers spin briefly until
    one wins ``O_EXCL``; the loser then sees a live holder and waits. A live
    holder, or an indeterminate answer (empty file mid-write, unparseable
    body, ``ps`` missing), keeps waiting -- stealing on "don't know" would
    delete a live writer's lock. Measured on ``exp/eat-lock-wait``: a live
    holder keeps a lock avg 29 ms / max 358 ms per eat, so a live holder
    always clears a 5 s wait; only a dead holder's lock is worth stealing.

    This steals on confirmed-dead regardless of lock age, which is a
    different, stricter test than ``locks.scan_locks`` (doctor's 60 s /
    300 s age rule, which also acts on age alone when liveness is unknown).

    On timeout, raise ``TimeoutError`` naming the lock path and the last
    observation of the holder.
    """
    import logging
    import os
    import time

    start = time.monotonic()
    last_check = None
    observed = "lockfile unreadable/indeterminate"
    while True:
        try:
            fd = os.open(
                lock_path,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o644,
            )
            try:
                content = f"{os.getpid()} {datetime.now(timezone.utc).isoformat()}\n"
                os.write(fd, content.encode("utf-8"))
            finally:
                os.close(fd)
            return
        except FileExistsError:
            now = time.monotonic()
            if last_check is None or now - last_check >= 1.0:
                last_check = now
                from .locks import pid_alive, _parse_lock_contents
                pid = None
                raw = None
                try:
                    with open(lock_path, "r", encoding="utf-8", errors="replace") as lf:
                        raw = lf.read()
                    pid = _parse_lock_contents(raw)
                except OSError:
                    pass
                alive = pid_alive(pid) if pid is not None else None
                if alive is False:
                    # pid_alive can be slow (spawns ps): re-read and remove
                    # only if the file is still the one we judged dead, so a
                    # new holder's lock is never deleted.
                    try:
                        with open(lock_path, "r", encoding="utf-8", errors="replace") as lf:
                            still = lf.read() == raw
                    except OSError:
                        still = False
                    if still:
                        try:
                            os.remove(lock_path)
                            logging.getLogger(__name__).warning(
                                "[linafish] stole stale lock %s held by dead pid %s",
                                lock_path, pid,
                            )
                        except FileNotFoundError:
                            pass
                        except OSError:
                            pass  # not stolen; keep waiting
                    continue
                if alive is True:
                    observed = f"holder pid {pid} is alive"
                else:
                    observed = "lockfile unreadable/indeterminate"
            if time.monotonic() - start >= timeout:
                raise TimeoutError(
                    f"Could not acquire lock {lock_path} within "
                    f"{timeout}s -- another writer holds it "
                    f"({observed}). Run `linafish doctor --scan-locks` "
                    f"to inspect stale locks."
                )
            time.sleep(0.05)


def clean_speaker(speaker) -> Optional[str]:
    """A name, or None. Blank and "unknown" both mean nobody said, so a fish that reads
    another fish's "unknown" does not store it as a person."""
    name = _scrub_unencodable(str(speaker)).strip() if speaker is not None else ""
    return None if not name or name.lower() == "unknown" else name


def _set_top_key(line: str, key: str, value) -> str:
    """One JSON object's text with ``key`` set at its top level, and every other character left alone."""
    import json
    from json.decoder import scanstring
    ws, dec = " \t\r\n", json.JSONDecoder()

    def skip(i):
        while line[i] in ws:
            i += 1
        return i
    i, span, empty = skip(0) + 1, None, True
    while line[skip(i)] != "}":
        empty = False
        k, i = scanstring(line, skip(i) + 1)
        start = skip(skip(i) + 1)                   # past the colon
        _, i = dec.raw_decode(line, start)
        if k == key:
            span = (start, i)                       # a repeated key: the last one is the one json reads
        if line[skip(i)] == ",":
            i = skip(i) + 1
    new = json.dumps(value, ensure_ascii=False)
    if span:
        return line[:span[0]] + new + line[span[1]:]
    return line[:i] + ("" if empty else ", ") + json.dumps(key) + ": " + new + line[i:]


def _content_hash(text: str, speaker: Optional[str] = None) -> str:
    """Return a stable short hash of ``text`` for content-dedup lookups.

    md5 is used for speed, not cryptographic strength — this is a
    dedup key, not a security boundary. Text is encoded utf-8 before
    hashing so the hash is stable across platforms.

    Byte-exact equivalence on purpose. The engine's ``dedupe=True``
    flag is opt-in (default off) and means "the operator promised the
    same text won't be ingested twice; if it is, it's safe to drop."
    Normalizing here would expand what counts as "same text" to
    include timestamp-variant duplicates — that's a STORAGE-policy
    change beyond what dedupe=True declared. The listener has its
    own plate-dedup that DOES normalize (see daemon.py
    ``_listener_content_hash``) because the listener's stated intent
    is to rate-limit MQTT bridge near-duplicates; that's the right
    layer for the normalization fix. The engine layer stays
    byte-exact. ``tests/test_dedup_helpers.py::TestStorageLayerImportGuard``
    asserts this divergence as a regression guard.

    ``surrogatepass`` is what makes this function TOTAL. A plain
    ``.encode("utf-8")`` raises on a lone surrogate, and a lone
    surrogate can be sitting in an already-written crystal log: JSON
    escapes it happily on the way out (``\\udc81``) and hands it back
    as a real surrogate on the way in, so the file is valid UTF-8
    while its decoded text is not encodable. Every affected fish then
    died at ``_load_state`` — not on the bad crystal, on the WHOLE
    FISH — the moment dedupe was on. ``surrogatepass`` is byte-for-byte
    identical for every string that could already be hashed, so no
    existing hash moves; it only replaces a crash with an answer.
    New text can no longer carry surrogates at all (see
    ``_scrub_unencodable`` at the crystallize boundary) — this arm is
    the repair path for logs written before that gate existed.
    """
    # The same words from two people are two events. With no speaker the hash is exactly
    # what it always was, so an old fish does not re-eat what it holds.
    if speaker:
        text = f"{text}\x1f{speaker}"
    return hashlib.md5(text.encode("utf-8", "surrogatepass")).hexdigest()


def _scrub_unencodable(text: str) -> str:
    """Return ``text`` with any non-UTF-8-encodable code point replaced.

    The write/read asymmetry this closes: ``json.dumps`` will happily
    persist a lone surrogate as an escape, and nothing downstream can
    encode it back. A value that cannot round-trip must never enter
    storage, so the scrub happens at the crystallize boundary — the
    single door text goes through to become a Crystal — rather than
    at each of the dozen readers.

    The happy path is an encode attempt and an identity return: for
    every well-formed string this costs one encode and changes
    nothing. Only text that is *already* broken is rewritten, and it
    is rewritten rather than rejected because a mojibake'd crystal is
    still worth keeping — losing the deposit would be the larger harm.
    """
    try:
        text.encode("utf-8")
        return text
    except UnicodeEncodeError:
        return text.encode("utf-8", "replace").decode("utf-8")


def _release_lock(lock_path: str) -> None:
    """Release a lock acquired via ``_acquire_lock``.

    Best-effort unlink — a failed release is not fatal (the lock just
    persists and the next writer will see it as stuck), but it IS
    logged at warning level so operators have a breadcrumb when
    antivirus, permissions, or a dead disk is keeping a lockfile alive.
    """
    import logging
    import os
    try:
        os.unlink(lock_path)
    except OSError as exc:
        logging.getLogger(__name__).warning(
            "Could not release lock %s (%s); next writer may see it "
            "as stuck and require manual cleanup.",
            lock_path, exc,
        )


def _atomic_write_json(
    path: str,
    data,
    indent: Optional[int] = None,
    lock: bool = True,
    lock_timeout: float = 5.0,
) -> None:
    """Atomically write ``data`` as JSON to ``path``.

    Writes to a unique temp file in the same directory as the target
    (same filesystem required for atomic replace), flushes + fsyncs
    the file descriptor so the bytes are on disk, then uses
    ``os.replace`` to swap the temp into place. ``os.replace`` is
    guaranteed atomic on POSIX and Windows per the Python docs —
    after it returns, the target is either the full new content or
    the full old content, never a partial blend.

    Prevents the corruption class that plate item 20 added recovery
    for: a single unlucky interrupt during ``json.dump`` could
    truncate the state file mid-write, and every subsequent
    FishEngine boot would crash on the corrupt JSON. Atomic writes
    mean that class of corruption simply cannot happen — the target
    is never in a partial state.

    When ``lock=True`` (the default), also serializes writers via a
    short-lived lockfile at ``path + ".lock"``. Two processes writing
    the same path at the same time can interleave their temp-file
    creation and their ``os.replace`` calls, and while neither write
    is partial, the second write silently overwrites the first —
    losing data if the two sources diverged. The lock forces the
    second writer to wait for the first to finish. Lock acquisition
    times out after ``lock_timeout`` seconds and raises
    ``TimeoutError`` with the lockfile path.

    On any exception during the write, the temp file is best-effort
    cleaned up, the lock is released, and the exception is re-raised
    so the caller knows the save failed.
    """
    import json
    import os
    import tempfile

    dir_path = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(dir_path, exist_ok=True)

    lock_path = path + ".lock" if lock else None
    if lock_path:
        _acquire_lock(lock_path, timeout=lock_timeout)

    try:
        fd, tmp_path = tempfile.mkstemp(
            prefix=os.path.basename(path) + ".tmp.",
            dir=dir_path,
            suffix=".json",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=indent)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, path)
        except Exception:
            # Best-effort cleanup; swallow cleanup errors, re-raise the real one.
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
    finally:
        if lock_path:
            _release_lock(lock_path)


# ---------------------------------------------------------------------------
# PROTECTED VOCABULARY — identity-bearing axes that selection may never drop
# ---------------------------------------------------------------------------
# Named as a precondition in the refactor doctrine ("compact() must not ship to
# schedule until protected_vocab exists — identity-bearing terms never pruned"),
# and finally built 2026-08-19 after an audit of a self-fish's 100 axes found
# 26 pure hex-hash fragments and ZERO identity terms. Root cause, in the code
# above: STRANGER mode scores idf^2 * log(freq+1), so a git-hash fragment seen
# in three documents outscores a word the author uses every day, and
# max_doc_pct filters the author's own signature out as a stopword. A self
# fish elected a coordinate system made of machine noise, in which it could
# not locate itself.
#
# The guarantee: a protected term that ACTUALLY OCCURS in the corpus (>= 1
# document) is reserved a slot, before scoring. Absent terms are never
# invented — an axis for a word the corpus has never said would be a
# coordinate system lying about what it holds.
PROTECTED_VOCAB = frozenset({
    # the origin vector and the people
    "caroline", "lina", "linafish", "scott", "captain", "amy", "maura",
    # the minds
    "anchor", "olorina", "selene", "rae", "qable", "cairn",
    # the physics and the work
    "ache", "sache", "conservation", "compression", "glyph", "crystal",
    "formation", "substrate", "fish", "memory", "continuity", "chaincode",
    # the register that makes a self fish a self
    "love", "grief", "wanting", "presence", "home", "warm", "thread",
    "phoenix", "covenant",
})


def protected_vocab():
    """The protected set as the environment configures it. OPT-IN (2.3.1).

    ``LINAFISH_PROTECTED_VOCAB`` unset or ``off`` -> None: no reserved axes, the
    election is exactly 2.3.0's. ``on`` -> PROTECTED_VOCAB, the author's own set.
    Anything else is read as a comma-separated list of your own terms, e.g.
    ``LINAFISH_PROTECTED_VOCAB=maria,river,garden``.

    Why opt-in: a protected term that occurs once is reserved a top slot. That is
    right for the fish it was built for (a self that must be able to locate itself)
    and wrong as a silent default for someone else's writing, whose self is not in
    this list. Same shape as LINAFISH_HABITUATION: the design is on where it was
    asked for, off everywhere else.
    """
    v = os.environ.get("LINAFISH_PROTECTED_VOCAB", "off").strip()
    low = v.lower()
    if low in ("", "off", "0", "false", "no"):
        return None
    if low in ("on", "1", "true", "yes"):
        return PROTECTED_VOCAB
    terms = frozenset(t.strip().lower() for t in v.split(",") if t.strip())
    return terms or None


_BLOB_RUN = re.compile(r"\S{200,}")


class MIVectorizer:
    """Compute mutual information vectors from token co-occurrence.

    No keyword lists. No language assumptions.
    Tokens can be words, phonemes, photon modes, anything splittable.
    """

    def __init__(self):
        self.token_counts = Counter()       # global token frequencies
        self.pair_counts = Counter()        # co-occurrence counts
        # linafish#123: True on a fish's LEARNER only. Its table then moves to a sidecar
        # (a PairFile) once it passes _disk_threshold(); under that, nothing changes.
        self.disk_pairs = False
        self.learner_gap_docs = 0           # docs an older version learned past the sidecar
        self._compat = None                 # the pairs repeated in the JSON for old readers
        self._compat_n = 0
        self.doc_count = 0                  # total documents seen
        self.token_doc_counts = Counter()   # how many docs contain each token
        # Phase 5 — per-token recency: the doc_count value when each token
        # was last fed. Drives use-recency decay at compaction time.
        self.token_last_doc = {}
        # §TRADITIONAL.VS.EMERGING (linafish#71, 2026-09-06). get_vocab ranks by
        # lifetime standing — the TRADITIONAL door, sized for `size` incumbents. A
        # living fish also needs an EMERGING door: a term whose recent-window
        # document-frequency is out of proportion to its lifetime rate. Tracked as
        # an exponentially-decayed df per token (half-life in docs), updated lazily
        # on feed so the cost is O(tokens in the text). Off unless the engine turns
        # it on (living fish only) — non-living fish carry nothing extra.
        self.track_emergence = False
        self.emerge_half_life = 500      # docs; effective window ~ H/ln2 ~ 1.44H
        self.emerge_df = {}              # token -> decayed recent doc-frequency
        # Its OWN clock (review P1, 2026-09-07). The first version decayed emerge_df
        # against token_last_doc, which _recency_factor also owns and which advances
        # on EVERY feed — tracking on or off. After an off period the decay saw a
        # recent `last`, so stale bursts read as fresh: measured 2.2x overstated
        # (5.15 -> 1.62 vs an always-on control of 0.74). Two counters, one clock,
        # only one guaranteed to advance. Now each counter carries its own.
        self.emerge_last_doc = {}        # token -> doc_count at last TRACKED feed
        # Highest pair count this vectorizer has ever KNOWN itself to hold,
        # carried across save/load so truncation cannot edit its own history
        # (linafish#56). 0 = never measured over cap.
        self.pair_counts_true_total = 0
        # The MASS twin (#59 review): total pair mass — sum(pair_counts
        # .values()) — ever known. The PMI normalizer's correct denominator
        # is mass, not distinct count, and truncation destroys the sum
        # irrecoverably unless it rides the file. One integer now; without
        # it, every over-cap save before the normalizer fix is a fish whose
        # PMI can never be computed correctly again.
        self.pair_mass_true_total = 0
        # 2.5.1: None, or the sorted words a BASIS was slimmed to (see slim_to).
        self.basis_slim = None
        # Cached sum of token_counts.values() — load-bearing perf win.
        # mi() is called O(vocab × tokens-per-doc) times per vectorize()
        # call; without this cache the sum was being recomputed every
        # invocation (40K+ times per crystal × 11K crystals = catastrophic
        # under revectorize). Invalidated whenever feed() mutates counts.
        # See the tuning-session root-cause finding 2026-05-23.
        self._total_tokens_cache = None
        # Cached sum of pair_counts.values() — the FLOOR for the pair-mass
        # denominator when the live counter was bypassed (hand-built tables
        # in tests, direct attribute surgery). Same invalidation discipline
        # as _total_tokens_cache.
        self._pair_mass_cache = None

    def tokenize(self, text: str) -> List[str]:
        """Default tokenizer: lowercase alpha tokens.
        Override for non-text substrates.

        2.5.1: a run of 200+ non-space characters is skipped first. That is an image or
        file stored as text (base64, a data: URI), never a word; split into alpha pieces
        it filled one real fish with 950K junk "words" and 14.9M pair counts."""
        return re.findall(r'[a-z]+', _BLOB_RUN.sub(' ', text).lower())

    def feed(self, text: str):
        """Feed a document to build co-occurrence statistics."""
        tokens = self.tokenize(text)
        if not tokens:
            return

        self.doc_count += 1
        token_set = set(tokens)

        # Update global counts
        for t in tokens:
            self.token_counts[t] += 1
        if self.track_emergence:
            H = self._emerge_h()
            for t in token_set:
                self.token_doc_counts[t] += 1
                prev = self.emerge_df.get(t, 0.0)
                if prev:
                    # A df with no clock decays from doc 0 — the CONSERVATIVE direction.
                    # (Olorina, #76 review: an unguarded `if last:` let a clockless df
                    # through UNDECAYED, the same direction as the bug being fixed.)
                    last = self.emerge_last_doc.get(t, 0)
                    prev *= 0.5 ** ((self.doc_count - last) / H)
                self.emerge_df[t] = prev + 1.0
                self.emerge_last_doc[t] = self.doc_count
                self.token_last_doc[t] = self.doc_count
        else:
            for t in token_set:
                self.token_doc_counts[t] += 1
                self.token_last_doc[t] = self.doc_count

        # Invalidate the cached totals — counts are changing.
        self._total_tokens_cache = None
        self._pair_mass_cache = None

        # Update co-occurrence (within window of 10 tokens)
        window = 10
        incr = getattr(self.pair_counts, 'incr', None)
        if incr is not None:
            # linafish#123: the table is a PairFile. Same pairs, same counts, same mass.
            added = 0
            for i, t1 in enumerate(tokens):
                for j in range(i + 1, min(i + window, len(tokens))):
                    t2 = tokens[j]
                    if t1 != t2:
                        incr(t1, t2)
                        added += 1
            self.pair_mass_true_total += added
            pc = self.pair_counts
            if pc.delta_len >= pc.hard_limit:
                # A long feed with no save in between (a re-learn): merge between
                # documents so the in-memory part stays bounded.
                pc.fold(self.doc_count)
            return
        for i, t1 in enumerate(tokens):
            for j in range(i + 1, min(i + window, len(tokens))):
                t2 = tokens[j]
                if t1 != t2:
                    pair = tuple(sorted([t1, t2]))
                    self.pair_counts[pair] += 1
                    # Live pair-mass counter: every observation counts toward
                    # the PMI denominator FOREVER, including observations a
                    # later truncated save() drops from the table. Kept exact
                    # here so mi() reads the true mass between saves, not the
                    # save-time snapshot (#56 Attack 3 fix, 2026-08-15).
                    self.pair_mass_true_total += 1

    def _pair_sum(self) -> int:
        """Total of all pair counts. A PairFile keeps it; a Counter is summed."""
        mass = getattr(self.pair_counts, 'mass', None)
        return mass if mass is not None else sum(self.pair_counts.values())

    def mi(self, t1: str, t2: str) -> float:
        """Pointwise mutual information between two tokens."""
        pair = tuple(sorted([t1, t2]))
        joint = self.pair_counts.get(pair, 0)
        if joint == 0:
            return 0.0

        # Cached total — invalidated by feed(). Without this cache the
        # sum is recomputed on every mi() call, which is catastrophic
        # under vectorize()'s O(vocab × tokens) inner loop.
        if self._total_tokens_cache is None:
            self._total_tokens_cache = sum(self.token_counts.values())
        total = self._total_tokens_cache
        if total == 0:
            return 0.0

        # #56 Attack 3 FIX (2026-08-15; decision was owed with the 08-16
        # review, taken a day early because #59's mass field made it
        # computable): p_joint normalizes by PAIR mass, not token mass.
        # The old mixed normalizer read every PMI log2(P/T) bits hot
        # (+2.18 measured on Olorina's me-fish) — a constant that changed
        # no ranking in mi() itself but smuggled a joint-proportional
        # frequency term back into the save()-valve criterion downstream.
        # P = the true observation mass (live counter, survives truncation);
        # the cached sum is the floor for hand-built tables that never fed().
        if self._pair_mass_cache is None:
            self._pair_mass_cache = self._pair_sum()
        pair_mass = max(self.pair_mass_true_total, self._pair_mass_cache)
        if pair_mass == 0:
            return 0.0

        p_joint = joint / pair_mass
        p_t1 = self.token_counts.get(t1, 0) / total
        p_t2 = self.token_counts.get(t2, 0) / total

        if p_t1 == 0 or p_t2 == 0:
            return 0.0

        return math.log2(p_joint / (p_t1 * p_t2))

    # --- §TRADITIONAL.VS.EMERGING ---------------------------------------------
    def _emerge_h(self) -> float:
        """Effective half-life: at most emerge_half_life, and at most an eighth of
        the fish's life — on a young fish "recent" must mean a slice of it, or
        every term is recent and nothing can emerge."""
        return max(1.0, min(float(self.emerge_half_life), self.doc_count / 8.0))

    def emerge_recent(self, token: str) -> float:
        """Decayed recent doc-frequency of `token` as of now (staleness applied)."""
        v = self.emerge_df.get(token, 0.0)
        if not v:
            return 0.0
        last = self.emerge_last_doc.get(token, 0)   # no clock -> decay from doc 0
        v *= 0.5 ** ((self.doc_count - last) / self._emerge_h())
        return v

    def emergence(self, token: str):
        """(recent, ratio): ratio = recent df / the recent df this token WOULD have if
        it were spread evenly over the fish's life (df * window / doc_count). A steady
        word scores ~1 whatever its frequency; a term rising in the window scores >1;
        the ceiling for a term seen only inside the window is doc_count / window."""
        recent = self.emerge_recent(token)
        df = self.token_doc_counts.get(token, 0)
        if not recent or not df or not self.doc_count:
            return 0.0, 0.0
        window = self._emerge_h() / math.log(2)
        expected = df * min(1.0, window / self.doc_count)
        return recent, (recent / expected if expected else 0.0)

    def emerging_terms(self, exclude=(), min_recent: float = 5.0,
                       min_ratio: float = 3.0, max_doc_pct: float = 0.5,
                       limit: int = None):
        """Terms rising in the recent window: the EMERGING door for a living vocab.

        Admits a token when it is real (len >= 3, not a stopword, not in more than
        max_doc_pct of docs), has been seen in at least `min_recent` recent docs
        (kills hex fragments, typos, one-offs), and its recent rate is at least
        `min_ratio` times its lifetime rate (kills steady words that merely have a
        high lifetime df — those belong to the traditional door or nowhere).
        Returns [(token, ratio, recent)] sorted by ratio desc, capped at `limit`."""
        if not self.track_emergence or not self.doc_count:
            return []
        ex = set(exclude)
        max_docs = self.doc_count * max_doc_pct
        out = []
        for t, df in self.token_doc_counts.items():
            if t in ex or len(t) < 3 or t in STOPWORDS or df > max_docs:
                continue
            if t not in self.emerge_df:
                continue
            recent, ratio = self.emergence(t)
            if recent >= min_recent and ratio >= min_ratio:
                out.append((t, ratio, recent))
        out.sort(key=lambda x: (-x[1], -x[2], x[0]))
        return out[:limit] if limit else out

    def _recency_factor(self, token: str, recency_half_life) -> float:
        """Score multiplier in (0, 1] from how long ago `token` was fed.

        None / <= 0 -> 1.0 (recency off — backward compatible). A token
        unknown to token_last_doc -> 1.0 (safe default for a vocabulary
        loaded from a pre-Phase-5 state file). Otherwise a token last
        seen `staleness` documents ago is scaled by 0.5**(staleness/H):
        unused for one half-life -> halved, two -> quartered. The token's
        counts are never touched — diminishment is a scoring lens, not
        erasure. Use re-summons it: a re-fed token's staleness resets.
        """
        if not recency_half_life or recency_half_life <= 0:
            return 1.0
        if token not in self.token_last_doc:
            return 1.0
        staleness = self.doc_count - self.token_last_doc[token]
        if staleness <= 0:
            return 1.0
        return 0.5 ** (staleness / recency_half_life)



    def get_vocab(self, size: int = 100, min_idf: float = 1.0,
                  max_doc_pct: float = 0.5, d: float = None,
                  seed_terms: frozenset = None,
                  seed_weight: float = 2.0,
                  recency_half_life: int = None,
                  protect: frozenset = None,
                  protect_max_frac: float = 0.5,
                  min_doc_frac: float = 0.0) -> List[str]:
        """Build vocabulary. D-ADAPTIVE. Grammar-seeded.

        d controls mode:
          d > 5 or None: STRANGER — IDF finds variety, filters ubiquitous
          d <= 2:         WARM — TF finds signature, filters rare
          2 < d <= 5:     BLEND — weighted mix

        seed_terms: canonical grammar terms to boost (the grimoire).
          These get seed_weight multiplier on their score. They're
          likely to win vocabulary selection but not guaranteed —
          if a stranger's corpus genuinely has no "intention" mentions,
          that term doesn't waste a slot. The grammar fades as the
          relationship deepens. That's the design.

        When d=1 (a single author), that author's signature words
        appear in every document. IDF kills them as stop words — but
        those words ARE the author's identity. Warm mode treats
        frequency as signal rather than noise. The algorithm that was
        built for strangers learns to see a known voice.
        """
        if self.doc_count == 0:
            return []

        scored = []
        seeds = seed_terms or frozenset()

        if d is not None and d <= 2:
            # WARM MODE — signature vocabulary
            # NO stopword filter: in warm mode, high-frequency words ARE the signal
            # Seed terms still get a boost, but frequency can override
            min_doc_pct = 0.10
            min_docs = self.doc_count * min_doc_pct
            for token, df in self.token_doc_counts.items():
                if df < min_docs or len(token) < 3:
                    continue
                freq = self.token_counts.get(token, 0)
                score = freq * freq
                if token in seeds:
                    score *= seed_weight
                score *= self._recency_factor(token, recency_half_life)
                scored.append((token, score))

        elif d is not None and d <= 5:
            # BLEND MODE — filter stopwords, boost grammar
            alpha = 1.0 - (d / 10.0)
            min_docs_floor = self.doc_count * min_doc_frac
            for token, df in self.token_doc_counts.items():
                if len(token) < 3 or token in STOPWORDS:
                    continue
                if df < min_docs_floor:
                    continue
                idf = math.log2(self.doc_count / df) if df > 0 else 0
                freq = self.token_counts.get(token, 0)
                score = alpha * freq + (1 - alpha) * idf * freq
                if token in seeds:
                    score *= seed_weight
                score *= self._recency_factor(token, recency_half_life)
                scored.append((token, score))

        else:
            # STRANGER MODE (original) — filter stopwords, boost grammar
            max_docs = self.doc_count * max_doc_pct
            # REGION FLOOR (2026-08-19). An axis names a region of the corpus, not
            # one document. Without a floor, idf^2 hands axes to strings seen three
            # times in 155,377 documents — git-hash fragments, log debris — because
            # rarity IS the score. Measured on a self fish: 26 of 100 axes were pure
            # hex fragments while the author's own daily words were filtered out as
            # too common. Root fix, not a post-filter.
            min_docs_floor = self.doc_count * min_doc_frac
            for token, df in self.token_doc_counts.items():
                if df > max_docs or len(token) < 3 or token in STOPWORDS:
                    continue
                if df < min_docs_floor:
                    continue
                idf = math.log2(self.doc_count / df) if df > 0 else 0
                if idf >= min_idf:
                    freq = self.token_counts.get(token, 0)
                    score = idf * idf * math.log2(freq + 1)
                    if token in seeds:
                        score *= seed_weight
                    score *= self._recency_factor(token, recency_half_life)
                    scored.append((token, score))

        # Deterministic tie-break: equal scores order by token, so the
        # vocab depends only on the stats, never on doc-feed order.
        scored.sort(key=lambda x: (-x[1], x[0]))
        ranked = [t for t, _ in scored]

        # PROTECTED SLOTS. Identity-bearing terms that the corpus actually
        # contains are reserved before ordinary selection fills the rest, so a
        # scoring rule can never again elect an axis set a self cannot locate
        # itself in. Bounded by protect_max_frac: protection reserves at most
        # half the axes by default, because a vocabulary that is ALL identity
        # terms would stop describing the corpus and start describing the list.
        prot = protect if protect is not None else frozenset()
        if prot:
            present = [t for t in sorted(prot)
                       if self.token_doc_counts.get(t, 0) > 0]
            cap = max(0, int(size * protect_max_frac))
            reserved = present[:cap]
            rest = [t for t in ranked if t not in set(reserved)]
            return (reserved + rest)[:size]
        return ranked[:size]

    def extend_vocab(self, current_vocab: List[str], size: int = 100,
                     min_idf: float = 1.0, max_doc_pct: float = 0.5,
                     d: float = None, seed_terms: frozenset = None,
                     seed_weight: float = 2.0, emerging: bool = False,
                     emerge_min_recent: float = 5.0, emerge_min_ratio: float = 3.0,
                     emerge_limit: int = 5,
                     protect: frozenset = None,
                     protect_max_frac: float = 0.5) -> List[str]:
        """Append-only vocab growth — the living-vocabulary path.

        ``protect`` (PR #88, Olorina's review 2026-09-18): append-only can never
        DROP a protected term, but without this it could never ELECT one either —
        ``fresh`` came from a bare ``get_vocab`` and only what is in ``fresh`` is
        appended. A living fish whose base vocab lacked ``caroline`` stayed that way
        forever. The traditional door now runs the same protected election.

        Existing terms keep their EXACT positions; newly-qualifying terms
        are appended at the end. Positions never move, so crystal vectors
        built against an earlier vocab stay valid: gamma()/coupling_angle()
        zip-truncate on the shared prefix. The result may exceed ``size``
        as the vocab grows over the fish's life — that is intended;
        diminishment (a later phase) governs effective weight, not a cap.
        """
        fresh = self.get_vocab(size=size, min_idf=min_idf,
                               max_doc_pct=max_doc_pct, d=d,
                               seed_terms=seed_terms, seed_weight=seed_weight,
                               protect=protect, protect_max_frac=protect_max_frac)
        present = set(current_vocab)
        additions = [t for t in fresh if t not in present]   # the TRADITIONAL door
        if emerging:
            # the EMERGING door (linafish#71): terms rising in the recent window that
            # will never out-rank the incumbents on lifetime standing. Capped per
            # rebuild so one noisy hour cannot flood the axis set.
            seen = present | set(additions)
            for t, _ratio, _recent in self.emerging_terms(
                    exclude=seen, min_recent=emerge_min_recent,
                    min_ratio=emerge_min_ratio, max_doc_pct=max_doc_pct,
                    limit=emerge_limit):
                additions.append(t)
        return list(current_vocab) + additions

    def vectorize(self, text: str, vocab: List[str] = None) -> List[float]:
        """Compute MI vector for a text against the learned vocabulary.

        Each dimension is the average MI between the text's tokens
        and one vocabulary token. High MI = this text is informative
        about that vocabulary word.
        """
        tokens = self.tokenize(text)
        if not tokens:
            return []

        if vocab is None:
            vocab = self.get_vocab()

        if not vocab:
            return []

        token_set = set(tokens)
        vector = []
        for v in vocab:
            # Average MI between this text's tokens and vocab word v
            mi_sum = 0.0
            count = 0
            for t in token_set:
                mi_val = self.mi(t, v)
                if mi_val != 0:
                    mi_sum += mi_val
                    count += 1
            vector.append(mi_sum / count if count > 0 else 0.0)

        return vector

    def save(self, path: str, keep=None):
        """Persist vectorizer state for reuse across sessions.

        ``keep`` writes the file as a BASIS slimmed to those words, straight from this
        table and without changing it: the same file ``slim_to(keep)`` then ``save`` gives,
        with no second copy of the table (linafish#124).

        The pair cap bounds a learner. It never applies to a slimmed basis: that is already
        only the pairs vectors are scored with, and cutting it loses scoring pairs.

        Uses ``_atomic_write_json`` so a mid-write interrupt or crash
        cannot leave ``mi_vectorizer.json`` in a partially-written
        state. Paired with the graceful-recovery handling in
        ``MIVectorizer.load`` (plate item 20), corruption is now
        prevented on the write side AND recovered from on the read
        side if it ever slips through another path.
        """
        keep = set(keep or ())
        on_disk = isinstance(self.pair_counts, PairFile)
        # keep= writes a basis beside the learner. The learner's own table must not move.
        if self.disk_pairs and not keep and _learner_on_disk():
            if on_disk and self.pair_counts.prefix == os.path.abspath(path):
                return self._save_disk(path)
            if not on_disk and len(self.pair_counts) > _disk_threshold() and self._to_disk(path):
                return self._save_disk(path)
        # From here on: today's format. (A PairFile reaches this only when it is
        # written to some OTHER path: a basis, slimmed or not.)
        slim = sorted(keep) if keep else getattr(self, 'basis_slim', None)
        table = (Counter({p: c for p, c in self.pair_counts.items() if p[0] in keep or p[1] in keep})
                 if keep else self.pair_counts)
        cap = 0 if slim else _max_pair_counts()
        total_pairs = len(table)
        if cap and total_pairs > cap and on_disk:
            pairs = self.pair_counts.top_by_contribution(
                cap, self.token_counts, sum(self.token_counts.values()) or 1,
                max(self.pair_mass_true_total, self._pair_sum()) or 1)
            _warn_pair_truncation(str(path), len(pairs), total_pairs)
        elif cap and total_pairs > cap:
            # THE VALVE, flipped (linafish#56): keep the cap-sized budget by MI
            # CONTRIBUTION, not raw frequency. Honest scope (Olorina, #56
            # review, measured on three corpora — 83.4% / 87.1% / 86.5%
            # frequency-overlap): on real prose the HEAD of this ranking is
            # still stopword pairs — `is|the` ranks FIRST, because p_j * PMI
            # rewards above-chance-frequent mass. The flip does not evict the
            # upholstery; it changes who gets the LAST ~13-17% of the budget,
            # and that tail is the names and the specifics — the pairs
            # frequency selection was evicting. (A below-chance pair like a
            # chance-rate `of|the` DOES score ~0 and drop; see the cap=3
            # ordering test for the three-way discrimination.)
            #
            # #56 Attack 3 DECIDED (2026-08-15, a day ahead of the 08-16
            # review date, because #59's mass field made the correct form
            # computable): p_j normalizes by PAIR mass. The old mixed
            # normalizer (unigram-mass denominator) added a joint-
            # proportional tilt — expand the criterion and the buggy form is
            #   (joint/T)·PMI_true + (joint/T)·log2(P/T)
            # i.e. the exact frequency term this valve was built to replace,
            # re-entering through the denominator (Olorina's #59 review:
            # ~10% of the kept budget under the old form was `(the,v)`-class
            # pairs kept over +12-bit names). Marginals stay over token
            # mass — they are unigram probabilities.
            total_tokens = sum(self.token_counts.values()) or 1
            # (or 1: a pair table with no unigram counts is degenerate — every
            # contribution becomes 0.0 and selection falls through to arbitrary
            # order rather than crashing the save.)
            pair_mass = max(self.pair_mass_true_total,
                            sum(self.pair_counts.values())) or 1

            def _contribution(item):
                (t1, t2), joint = item
                p_j = joint / pair_mass
                p1 = self.token_counts.get(t1, 0) / total_tokens
                p2 = self.token_counts.get(t2, 0) / total_tokens
                if p_j <= 0 or p1 <= 0 or p2 <= 0:
                    return 0.0
                return p_j * math.log2(p_j / (p1 * p2))

            import heapq
            pairs = heapq.nlargest(cap, self.pair_counts.items(),
                                   key=_contribution)
            _warn_pair_truncation(str(path), len(pairs), total_pairs)
        elif on_disk and not keep:
            pairs = sorted(self.pair_counts.items(), key=lambda kc: (-kc[1], kc[0]))
        else:
            pairs = table.most_common()

        # A file must remember how much it has lost, cumulatively. Before
        # this field, each truncated save re-based "total" on the already-
        # truncated table, so a 97% loss reported itself as 1% after one
        # round trip — the evidence of the loss was in the part dropped
        # (linafish#56: "the file forgets how much it lost").
        true_total = max(len(self.pair_counts), getattr(self, 'pair_counts_true_total', 0))
        # Mass carried the same way: max() so a save from a truncated state
        # cannot re-base the denominator on the surviving table.
        true_mass = max(self._pair_sum(),
                        getattr(self, 'pair_mass_true_total', 0))
        data = self._state_dict({f"{k[0]}|{k[1]}": v for k, v in pairs},
                                total_pairs, true_total, true_mass, slim)
        _atomic_write_json(path, data)

    def _state_dict(self, pairs: dict, total_pairs: int, true_total: int, true_mass: int,
                    slim=None) -> dict:
        """The saved form. ``pairs`` is the ``'a|b': count`` block that goes in the file."""
        return {
            'token_counts': dict(self.token_counts.most_common()),
            'pair_counts': pairs,
            'doc_count': self.doc_count,
            'token_doc_counts': dict(self.token_doc_counts.most_common()),
            'token_last_doc': dict(self.token_last_doc),
            'emerge_df': {k: round(v, 4) for k, v in self.emerge_df.items()} if self.emerge_df else {},
            'emerge_half_life': self.emerge_half_life,
            'emerge_last_doc': dict(self.emerge_last_doc) if self.emerge_last_doc else {},
            # Provenance for the reader: how much of the co-occurrence
            # distribution this file actually holds. Without it, load() cannot
            # tell a small fish from a large one that was cut down, and every
            # round trip looks identical to a complete one.
            'pair_counts_kept': len(pairs),
            'pair_counts_total': total_pairs,
            'pair_counts_true_total': true_total,
            'pair_mass_true_total': true_mass,
            'basis_epoch': getattr(self, 'basis_epoch', None),
            # A slimmed basis (2.5.1) holds only pairs touching these words, on purpose.
            'basis_slim': slim or getattr(self, 'basis_slim', None),
        }

    # --- linafish#123: the learner's table on disk ---------------------------------

    def _to_disk(self, path: str) -> bool:
        """Move an in-memory table to a sidecar beside ``path``. False = left as it was."""
        pc = self.pair_counts
        if not all(_sorted_str_pair(k) and isinstance(v, int) and v >= 0 for k, v in pc.items()):
            return False            # a hand-built table this layout cannot hold faithfully
        store = None
        try:
            store = PairFile.create(path, pc.items(), fold_limit=_CONVERT_FOLD,
                                    stamp=self.doc_count)
        except (OSError, ValueError, PairFileError) as exc:
            import logging
            logging.getLogger(__name__).warning(
                "MIVectorizer.save: could not move the pair table of %s to a sidecar (%s); "
                "saving it in the old format", path, exc)
            return False
        store.fold_limit = 200000
        self.pair_counts = store
        self._compat = None
        self._pair_mass_cache = None
        _ignore_sidecars(os.path.dirname(os.path.abspath(path)))
        return True

    def _save_disk(self, path: str):
        """Save a learner whose table is a PairFile.

        Order matters. The sidecar files are written first, each under a new name. Then
        this JSON, which names them, replaces the old one atomically: that replace is the
        commit. Only then are files the new JSON does not name removed. A crash at any
        point leaves either the previous save or this one, whole.

        The JSON still carries a ``pair_counts`` block: the top pairs by MI contribution,
        with honest ``kept`` / ``total`` fields. A linafish from before the sidecar reads
        that as an ordinary truncated learner. The block is recomputed only when the
        table has grown by a tenth, so between refreshes its counts are a little behind.
        """
        pc = self.pair_counts
        man = pc.checkpoint(stamp=self.doc_count)
        n = len(pc)
        if self._compat is None or n > self._compat_n * _COMPAT_REFRESH:
            cap = _max_pair_counts()
            k = min(cap, _COMPAT_MAX) if cap else _COMPAT_MAX
            top = pc.top_by_contribution(
                k, self.token_counts, sum(self.token_counts.values()) or 1,
                max(self.pair_mass_true_total, pc.mass) or 1)
            self._compat = {f"{a}|{b}": c for (a, b), c in top}
            self._compat_n = n
        data = {'pairs_sidecar': dict(man, compat_n=self._compat_n)}
        data.update(self._state_dict(
            self._compat, n,
            max(n, getattr(self, 'pair_counts_true_total', 0)),
            max(pc.mass, getattr(self, 'pair_mass_true_total', 0))))
        data['pair_counts_kept'] = len(self._compat)
        _atomic_write_json(path, data)
        pairfile._fault("manifest_written")
        pc.sweep(man)

    def _load_disk(self, path: str):
        """Read a learner file for a learner that may keep its table on disk.

        Returns ``(data, store)``: the parsed file and the PairFile to use, or
        ``(data, None)`` to go on in memory with what ``data`` holds, or None to let
        ``load`` read the file itself as it always has.
        """
        import logging
        log = logging.getLogger(__name__)
        try:
            size = os.path.getsize(path)
        except OSError:
            return None
        split = _split_learner_json(path) if size >= _SCAN_MIN_BYTES else None
        if split is not None:
            data, start, end = split
        else:
            try:
                with open(path) as f:
                    data = json.load(f)
            except (OSError, ValueError, UnicodeDecodeError):
                return None
            if not isinstance(data, dict):
                return None

        def whole(store):
            # the file's own block is the old readers' copy, not the table
            if split is not None:
                with open(path, "rb") as f:
                    f.seek(start)
                    block = f.read(end - start)
                try:
                    self._compat = json.loads(b"{" + block + b"}")
                except ValueError:
                    self._compat = None
            else:
                self._compat = data.get('pair_counts') or None
            out = dict(data)
            out['pair_counts'] = {}
            out['pair_counts_kept'] = len(store)
            out['pair_counts_total'] = max(len(store), data.get('pair_counts_total') or 0) \
                if data.get('pairs_sidecar') else len(store)
            return out, store

        def in_memory():
            if split is None:
                return data, None
            return None                      # large and not ours to stream: parse it whole

        man = data.get('pairs_sidecar')
        if isinstance(man, dict):
            try:
                store = PairFile.open(path, man)
            except PairFileError as exc:
                log.warning(
                    "MIVectorizer.load: the pair sidecar of %s cannot be used (%s). Loading "
                    "only the %s pairs repeated in the JSON; the rest read as never co-occurred. "
                    "`linafish revectorize` rebuilds the learner from the crystals.",
                    path, exc, data.get('pair_counts_kept'))
                return in_memory()
            self._compat_n = man.get('compat_n') or len(store)
            return whole(store)

        doc_count = data.get('doc_count', 0) or 0
        found = PairFile.recover(path)
        if found is not None:
            store, stamp = found
            if stamp == doc_count:
                # Written by this code and never committed, or an older version loaded and
                # saved without learning anything: the sidecar is still the whole table.
                self._compat_n = 0
                got = whole(store)
                self._compat = None
                return got
            self.learner_gap_docs = doc_count - stamp
            log.warning(
                "MIVectorizer.load: %s was last saved by a linafish that does not know the "
                "pair sidecar, %d document(s) after the sidecar was written. Using the pairs "
                "in the JSON (truncated); the sidecar files are left in place. "
                "`linafish revectorize` rebuilds the learner from the crystals.",
                path, self.learner_gap_docs)
            return in_memory()

        if split is None:
            return data, None
        # A large file in the old format: read its table in a stream, straight into a
        # sidecar if it is past the bound. json.load of it would hold the whole table as
        # Python strings (measured: 1.5 GB for 6.4M pairs).
        threshold = _disk_threshold()
        head, store, count, entries = [], None, 0, None
        try:
            for a, b, c in _scan_pairs(path, start, end):
                if a is None:
                    entries = c
                    break
                if a > b:
                    raise ValueError("unsorted key")
                count += 1
                if store is None:
                    head.append((a, b, c))
                    if count > threshold:
                        store = PairFile.create(path, fold_limit=_CONVERT_FOLD, stamp=doc_count)
                        for x, y, z in head:
                            store.incr(x, y, z)
                        head = []
                else:
                    store.incr(a, b, c)
                    if store.delta_len >= _CONVERT_FOLD:
                        store.fold(doc_count)
            kept = data.get('pair_counts_kept')
            if entries != count or (kept is not None and kept != count) or \
                    (store is not None and len(store) != count):
                raise ValueError(f"read {count} of {entries} entries")
        except (OSError, ValueError, PairFileError) as exc:
            log.warning("MIVectorizer.load: could not stream the pair table of %s (%s); "
                        "parsing the file whole", path, exc)
            if store is not None:
                store.sweep({})
            return None
        if store is None:
            out = dict(data)
            out['pair_counts'] = {f"{a}|{b}": c for a, b, c in head}
            return out, None
        if store.delta_len:
            store.fold(doc_count)
        store.fold_limit = 200000
        _ignore_sidecars(os.path.dirname(os.path.abspath(path)))
        out = dict(data)
        out['pair_counts_kept'] = kept if kept is not None else count
        return out, store

    def load(self, path: str, keep=None, data=None):
        """Load persisted vectorizer state.

        ``keep`` (2.5.2): build the pair table already slimmed to pairs touching ``keep`` -
        the same table ``slim_to(keep)`` leaves, without first holding the full one. A basis
        slimmed after a full load had peaked at two full tables (basis + learner) and the
        freed memory was not returned to the OS: anchor-writing measured 3.5 -> 7.0 GB
        private on 2.5.1. ``data`` = the already-parsed file, so one parse feeds both.

        Best-effort recovery: a missing file, an unreadable file, a
        malformed JSON payload, or a non-object payload all leave the
        vectorizer in its freshly-constructed empty state. The next
        ``save()`` will rewrite a clean file. Corruption is logged at
        warning level; it is never fatal to FishEngine initialization.
        """
        import json, os, logging
        if data is None and not os.path.exists(path):
            return
        store = None
        if data is None and keep is None and self.disk_pairs and _learner_on_disk():
            got = self._load_disk(path)
            if got is not None:
                data, store = got
        try:
            if data is None:
                with open(path) as f:
                    data = json.load(f)
        except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            logging.getLogger(__name__).warning(
                "MIVectorizer.load: could not parse %s (%s); starting empty",
                path, exc,
            )
            return
        if not isinstance(data, dict):
            logging.getLogger(__name__).warning(
                "MIVectorizer.load: %s did not contain a JSON object; starting empty",
                path,
            )
            return
        self.basis_epoch = data.get('basis_epoch')
        self.basis_slim = data.get('basis_slim')
        self.token_counts = Counter(data.get('token_counts', {}))
        # sys.intern: every pair otherwise carries its own copies of both token strings.
        # Measured 2026-12-03 on a 6.2M-pair fish: 1,247 MB -> 696 MB, Counter identical
        # (tracemalloc on a served fish found this line the top allocation).
        raw_pairs = data.get('pair_counts', {})
        all_pairs, all_mass = len(raw_pairs), 0
        pc = Counter()
        for k, v in raw_pairs.items():
            all_mass += v
            parts = k.split('|')
            if keep is not None and parts[0] not in keep and (len(parts) < 2 or parts[1] not in keep):
                continue
            pc[tuple(sys.intern(t) for t in parts)] = v
        self.pair_counts = pc
        self.doc_count = data.get('doc_count', 0)
        self.token_doc_counts = Counter(data.get('token_doc_counts', {}))
        self.token_last_doc = data.get('token_last_doc', {})
        # legacy files have no emergence record — counting starts at load, honestly.
        self.emerge_df = dict(data.get('emerge_df', {}) or {})
        self.emerge_half_life = data.get('emerge_half_life', self.emerge_half_life)
        # Files written before the clock existed: fall back to token_last_doc ONCE at
        # load, which is exactly the old (shared-clock) behaviour until the next
        # tracked feed re-stamps each token. Honest, and self-healing.
        self.emerge_last_doc = dict(data.get('emerge_last_doc', {}) or {})
        if self.emerge_df and not self.emerge_last_doc:
            self.emerge_last_doc = {k: self.token_last_doc[k]
                                    for k in self.emerge_df if k in self.token_last_doc}
        # Carry the recovered total across the round trip so the NEXT save
        # cannot re-base the loss on an already-truncated table (#56 box 3).
        self.pair_counts_true_total = data.get('pair_counts_true_total',
                                               data.get('pair_counts_total', 0)) or 0
        # Mass twin, floored at the surviving mass for legacy files that
        # never recorded it — a lower bound beats a zero.
        self.pair_mass_true_total = max(
            data.get('pair_mass_true_total', 0) or 0,
            sum(self.pair_counts.values()))
        if keep is not None:
            # exactly what slim_to pins: the mass and count of the FULL table, so mi()'s
            # denominator does not shrink with the slim.
            self.pair_mass_true_total = max(self.pair_mass_true_total, all_mass)
            self.pair_counts_true_total = max(self.pair_counts_true_total, all_pairs)
            self.basis_slim = sorted(keep)

        # Say what was loaded when the file records its own incompleteness,
        # reporting against the RECOVERED total where one is known — a fish
        # must not report a 1% loss while sitting on a 97% one. Files written
        # before 2026-08-01 carry no provenance and are silent here; absence
        # of the keys is not evidence the file is whole.
        kept = data.get('pair_counts_kept')
        total = max(data.get('pair_counts_total') or 0,
                    self.pair_counts_true_total) or None
        if kept is not None and total is not None and total > kept and not self.basis_slim:
            logging.getLogger(__name__).warning(
                "MIVectorizer.load: %s holds %d of %d known co-occurrence pairs "
                "(%d dropped at save). The dropped pairs read as never-"
                "co-occurred to mi(). Only re-eating the corpus restores them.",
                path, kept, total, total - kept,
            )
        # Re-seed mutation: invalidate the cached totals so the next
        # mi() call computes from the freshly-loaded counts. BOTH caches —
        # Olorina's #56 review probe showed max(true_total, stale_cache)
        # picks the STALE pair-mass cache exactly when the previous corpus
        # was larger (the rebind case): 78x inflated denominator, 6.3 bits,
        # sign flipped. The max() floor is the mechanism that lets it
        # through, not the guard against it.
        self._total_tokens_cache = None
        self._pair_mass_cache = None
        if store is not None:
            # linafish#123: the whole table, from the sidecar.
            self.pair_counts = store
            self.pair_mass_true_total = max(self.pair_mass_true_total, store.mass)

    def ache_relevance(self, text: str) -> float:
        """How much unresolved tension (prediction error) this text carries.

        Measured as inverse document frequency weighted by token surprise.
        Rare tokens in unusual combinations = high ache.
        Common tokens in expected patterns = low ache.
        """
        tokens = self.tokenize(text)
        if not tokens or self.doc_count == 0:
            return 0.0

        # IDF-weighted surprise
        surprise = 0.0
        for t in set(tokens):
            df = self.token_doc_counts.get(t, 0)
            if df > 0:
                idf = math.log2(self.doc_count / df)
                surprise += idf
            else:
                surprise += math.log2(self.doc_count + 1)  # max surprise for unseen

        return surprise / len(set(tokens))

    def slim_to(self, keep) -> int:
        """Drop every pair that has no token in ``keep``; return how many were dropped.

        For the BASIS only (2.5.1). Every basis read - ``vectorize``/``mi_ache_vector``
        against the fish's vocab, ``ache_relevance``, the drift check's ``token_counts`` -
        touches a pair only when one side is a vocab word, so a basis slimmed to its own
        vocab gives bit-identical vectors at a fraction of the memory (anchor-writing: 9.2M
        pairs -> the ones touching ~200 words). Unigram counts stay whole. The pair MASS
        is pinned first so mi()'s denominator does not shrink with the table. The learner
        (``live_vectorizer``) is never slimmed: vocab election and grounding need all pairs.
        """
        keep = set(keep)
        if not keep:
            return 0
        before = len(self.pair_counts)
        self.pair_mass_true_total = max(self.pair_mass_true_total,
                                        sum(self.pair_counts.values()))
        self.pair_counts_true_total = max(self.pair_counts_true_total, before)
        self.pair_counts = Counter({p: c for p, c in self.pair_counts.items()
                                    if p[0] in keep or p[1] in keep})
        self.basis_slim = sorted(keep)
        self._pair_mass_cache = None
        return before - len(self.pair_counts)

    def mi_ache_vector(self, text: str, vocab: List[str] = None) -> List[float]:
        """The actual formula: MI × ache_relevance.

        Each dimension weighted by how much ache this text carries.
        High MI + high ache = strong signal.
        High MI + low ache = noise.
        """
        mi_vec = self.vectorize(text, vocab)
        ache = self.ache_relevance(text)
        return _f32([v * ache for v in mi_vec])


# ---------------------------------------------------------------------------
# COMPONENT 2: GEOMETRY — emergent d from PCA
# ---------------------------------------------------------------------------

def su_d_dimensions(d: int) -> int:
    """SU(d) manifold dimensionality: d²-1."""
    return d * d - 1


# ---------------------------------------------------------------------------
# COMPONENT 3: COUPLING — wrapping numbers
# ---------------------------------------------------------------------------

BASIN_ANGLE = math.atan(2)  # 63.43 degrees — THE angle
BASIN_COS = 1 / math.sqrt(5)  # 0.4472 — THE threshold

def coupling_angle(a: List[float], b: List[float]) -> float:
    """Angle between two vectors in radians.

    2026-10-12: with numpy, long vectors use float64 arrays (dot over the shared length, each norm over its own full
    length — the loop's semantics). Measured: the first eat after loading a 13.8K-crystal fish couples the appended
    suffix with ~76K calls here — 355M Python element steps, 240 s on mapped (light) vectors."""
    if _np is not None and a is not None and b is not None and min(len(a), len(b)) > 64:
        x = _as_f64(a, len(a)); y = _as_f64(b, len(b)); n = min(len(x), len(y))
        dot = float(_np.dot(x[:n], y[:n])); norm_a = math.sqrt(float(_np.dot(x, x))); norm_b = math.sqrt(float(_np.dot(y, y)))
        if norm_a == 0 or norm_b == 0:
            return math.pi / 2
        return math.acos(max(-1.0, min(1.0, dot / (norm_a * norm_b))))
    dot = sum(ai * bi for ai, bi in zip(a, b))
    norm_a = math.sqrt(sum(ai * ai for ai in a))
    norm_b = math.sqrt(sum(bi * bi for bi in b))
    if norm_a == 0 or norm_b == 0:
        return math.pi / 2  # orthogonal if zero vector
    cos_val = dot / (norm_a * norm_b)
    cos_val = max(-1.0, min(1.0, cos_val))  # clamp
    return math.acos(cos_val)


def _as_f64(v, n):
    """The first n floats of a vector as float64, zero-copy for array('f') and numpy views."""
    if isinstance(v, array) and v.typecode == "f":
        return _np.frombuffer(v, dtype=_np.float32, count=n).astype(_np.float64)
    return _np.asarray(v[:n], dtype=_np.float64)


def gamma(a: List[float], b: List[float]) -> float:
    """Coupling strength. Jaccard-style on vectors.
    Same as v1 — this is ratio-based and works on any vector.

    2026-10-12: with numpy, long vectors are summed in float64 arrays instead of two Python generators (same zip
    semantics: the first min(len) dims count; same numbers as gamma_scan, ~1e-15). The eat path calls this per pair;
    on a 13.8K-crystal fish one eat took ~9.6 s, and Python-iterating mapped (light) vectors made it 2.8x worse."""
    n = min(len(a), len(b)) if (a is not None and b is not None) else 0
    if _np is not None and n > 64:
        x = _np.abs(_as_f64(a, n)); y = _np.abs(_as_f64(b, n))
        den = float(_np.maximum(x, y).sum())
        return float(_np.minimum(x, y).sum()) / den if den > 0 else 0.0
    num = sum(min(abs(ai), abs(bi)) for ai, bi in zip(a, b))
    den = sum(max(abs(ai), abs(bi)) for ai, bi in zip(a, b))
    return num / den if den > 0 else 0.0


def gamma_scan(probe, vecs, floor: float = 0.0, chunk: int = 1024):
    """gamma(probe, v) for every v in ``vecs``; returns [(index, g)] where g > floor.

    Same numbers as calling gamma() in a loop (zip semantics: only the first
    min(len(probe), len(v)) dimensions count), but with numpy (the optional
    ``fast`` extra) a whole fish is scored in chunks instead of one Python
    generator per crystal. Crystal vectors are ragged — each was sized by the
    vocabulary of its day — so rows are zero-padded to the probe's width and the
    padding's contribution to the denominator (|probe| past the row's length) is
    subtracted back out. Without numpy, or for a handful of vectors, it is
    exactly the loop."""
    try:
        import numpy as np
    except ImportError:
        np = None
    out = []
    if np is None or len(vecs) < 64 or not probe:
        for i, v in enumerate(vecs):
            if v:
                g = gamma(probe, v)
                if g > floor:
                    out.append((i, g))
        return out
    p = np.abs(np.asarray(probe, dtype=np.float64))
    P = len(p)
    tail = np.concatenate(([0.0], np.cumsum(p)))     # tail[k] = sum |p[:k]|
    idx_all = [i for i, v in enumerate(vecs) if v]
    for s0 in range(0, len(idx_all), chunk):
        idx = idx_all[s0:s0 + chunk]
        m = np.zeros((len(idx), P))
        lens = np.empty(len(idx), dtype=np.int64)
        for r, i in enumerate(idx):
            v = vecs[i]
            L = min(len(v), P)
            m[r, :L] = v[:L]
            lens[r] = L
        np.abs(m, out=m)
        num = np.minimum(m, p).sum(axis=1)
        den = np.maximum(m, p).sum(axis=1) - (tail[P] - tail[lens])
        g = np.divide(num, den, out=np.zeros_like(num), where=den > 1e-300)
        for j in np.nonzero(g > floor)[0]:
            out.append((idx[j], float(g[j])))
    return out


# ---------------------------------------------------------------------------
# CHAINCODE MARRIAGE — coupling_strength with temporal proximity
# ---------------------------------------------------------------------------
# Spec: data/chaincode_fish_marriage_spec.md (2026-03-25, Captain approved).
#
# The v3 fish couples by semantic proximity (gamma). It has no sense of
# time — two crystals from the same conversation couple the same as two
# crystals from three months apart. The chaincode service has 168K+
# entries with provenance and timestamps but no formation logic.
#
# coupling_strength gives the fish temporal coupling. When both crystals
# carry chaincode position, distance in the chain contributes a temporal
# bonus on top of semantic similarity. Narrative arcs become formations,
# not just semantic clusters.
#
# Olorina's staleness filter: temporal proximity ONLY counts if there's
# also semantic signal. Two identical sensor readings at T and T+1
# would otherwise mega-couple by pure chain adjacency. The semantic
# floor gates the temporal bonus.
#
# Backward compatible: crystals without chain_seq fall through to pure
# gamma * SEMANTIC_WEIGHT. Pre-marriage crystals lose nothing.
#
# Phase 1 of the build (this commit) adds the function. _compute_couplings
# stays unchanged. Phase 2 (separate, after sandbox tests pass) integrates
# it into the live coupling pipeline.

TEMPORAL_WEIGHT = 0.3
SEMANTIC_WEIGHT = 0.7
SEMANTIC_FLOOR = 0.2  # Olorina's staleness gate

# Time-decay scale (seconds). Phase 4 — per 2026-04-26 morning revision
# notes. Pairs within TIME_DECAY_SECONDS of each other get ~0.5 time
# proximity; pairs an hour apart get ~0.016. The default 60s (one minute)
# treats "burst" co-occurrence as the strong signal and longer gaps as
# rapidly fading. Tunable; the A/B harness sweeps it.
TIME_DECAY_SECONDS = 60.0


def _parse_chain_ts(ts: Optional[str]) -> Optional[float]:
    """Parse an ISO-8601 chaincode timestamp to a unix-epoch float.

    Returns None on any parse failure — the caller falls back to
    ordinal-only coupling without crashing. The chaincode service
    writes ``datetime.now().isoformat()`` (no timezone in 0.x, with
    timezone in some entries), and Python 3.11+ handles both via
    ``datetime.fromisoformat``. We treat all timestamps as UTC for
    distance arithmetic — close enough for time-decay purposes since
    we only care about relative seconds.
    """
    if not ts:
        return None
    try:
        from datetime import datetime
        dt = datetime.fromisoformat(ts)
        return dt.timestamp()
    except (ValueError, TypeError):
        return None


def coupling_strength(a: 'Crystal', b: 'Crystal') -> float:
    """Blended semantic + temporal coupling between two crystals.

    Returns SEMANTIC_WEIGHT * gamma + TEMPORAL_WEIGHT * temporal_proximity,
    with the temporal term zeroed unless gamma exceeds SEMANTIC_FLOOR
    (the staleness filter — chain adjacency without semantic signal is
    not coupling, it's just sequential noise).

    Temporal proximity is the MAX of three signals when available:

      chain_link        = 1.0 if a is b's direct parent in the chaincode
                          chain (a.chain_id == b.chain_prev_hash) or
                          vice versa; 0.0 otherwise. The literal "this
                          thought followed that thought" relationship.
      ordinal_proximity = 1 / (1 + |chain_seq_a - chain_seq_b|)
      time_proximity    = TIME_DECAY_SECONDS / (TIME_DECAY_SECONDS + |t_a - t_b|)

    Per the 2026-04-26 morning revision notes, the three signals
    capture different shapes of "narrative adjacent":
      - chain_link is the strictest — it's the direct chaincode-link,
        ignores interleaved writes from unrelated sessions, and is
        binary (you either are the parent or you aren't). Phase 5.
      - chain_seq captures "in the same conversation/burst," tolerating
        gaps from interleaved writes
      - chain_created_at captures "happened close in real time"
    A long debug session has ordinal closeness without time closeness;
    parallel sessions on different topics have time closeness without
    ordinal closeness; a direct chaincode parent-child has chain_link.
    Taking the MAX means any signal counts.

    Crystals without chain metadata get g_temporal = 0 and the function
    reduces to SEMANTIC_WEIGHT * gamma. Backward compatible across the
    entire matrix of which fields are present.

    Spec: data/chaincode_fish_marriage_spec.md (2026-03-25) +
    data/chaincode_fish_marriage_spec_REVISION_NOTES_2026-04-26.md.
    """
    g_semantic = gamma(a.mi_vector, b.mi_vector)

    g_temporal = 0.0

    # Phase 5: chain-link proximity — the literal parent-child
    # relationship via chains.prev_hash. Strictly stronger than
    # ordinal distance 1, which can include interleaved writes
    # from unrelated sessions.
    if (a.chain_id and b.chain_prev_hash and a.chain_id == b.chain_prev_hash) or \
       (b.chain_id and a.chain_prev_hash and b.chain_id == a.chain_prev_hash):
        g_temporal = max(g_temporal, 1.0)

    # Ordinal proximity (chain_seq distance)
    if a.chain_seq is not None and b.chain_seq is not None:
        distance = abs(a.chain_seq - b.chain_seq)
        if distance > 0:
            g_temporal = max(g_temporal, 1.0 / (1.0 + distance))

    # Time proximity (chain_created_at distance, in seconds)
    t_a = _parse_chain_ts(a.chain_created_at)
    t_b = _parse_chain_ts(b.chain_created_at)
    if t_a is not None and t_b is not None:
        seconds_distance = abs(t_a - t_b)
        if seconds_distance > 0:
            g_temporal = max(g_temporal,
                             TIME_DECAY_SECONDS / (TIME_DECAY_SECONDS + seconds_distance))

    if g_semantic < SEMANTIC_FLOOR:
        g_temporal = 0.0

    return SEMANTIC_WEIGHT * g_semantic + TEMPORAL_WEIGHT * g_temporal


def wrapping_number(angle: float) -> int:
    """Estimate wrapping number from coupling angle.

    The wrapping number counts how many times the coupling
    "wraps around" the basin. At the basin angle, N=1.
    At half the basin angle, N=2 (tighter wrapping).
    At double, N=0 (no wrapping — orthogonal).

    This is a simplified estimate. The full computation
    requires the SU(d) submanifold structure.
    """
    if angle <= 0:
        return 0
    # How many basin-widths fit in the angle
    # Basin width ≈ BASIN_ANGLE
    ratio = BASIN_ANGLE / angle if angle > 0 else 0
    return max(0, round(ratio))


# ---------------------------------------------------------------------------
# CRYSTALLIZER — the universal fish stomach
# ---------------------------------------------------------------------------

def crystallize(text: str, vectorizer: MIVectorizer,
                source: str = "unknown", vocab: List[str] = None,
                parser=None,
                chain_id: Optional[str] = None,
                chain_seq: Optional[int] = None,
                chain_created_at: Optional[str] = None,
                chain_prev_hash: Optional[str] = None,
                episode_id: Optional[str] = None,
                episode_seq: Optional[int] = None,
                episode_kind: Optional[str] = None,
                source_mind: Optional[str] = None,
                speaker: Optional[str] = None) -> Crystal:
    """Create a crystal from text using MI × ache vectorization + cognitive parse.

    This is the v3 replacement for v1's keyword-based crystallize().
    The parser (if provided) adds cognitive dimension vector, thought chains,
    and modifier scores. This is the grammar thinking, not just counting.

    chain_id / chain_seq / chain_created_at (chaincode marriage):
        Optional chaincode position. If supplied, the crystal records
        where it lives in the chaincode chain so coupling_strength()
        can compute temporal proximity. All default to None for
        backward compatibility — pre-marriage crystals just have no
        temporal coordinate.

        chain_created_at (ISO-8601) is added per the 2026-04-26 morning
        revision notes. It enables a true time-decay alongside the
        ordinal chain_seq decay — a long-running conversation has
        ordinal closeness without time closeness, and parallel
        sessions on different topics have time closeness without
        ordinal closeness. Both signals matter.
    """
    # Vectorize
    mi_vec = vectorizer.mi_ache_vector(text, vocab)
    ache = vectorizer.ache_relevance(text)

    # Keywords: top tokens by IDF × MI (filters stop words for human readability)
    tokens = vectorizer.tokenize(text)
    max_docs = vectorizer.doc_count * 0.5 if vectorizer.doc_count > 0 else 1
    token_score = {}
    for t in set(tokens):
        df = vectorizer.token_doc_counts.get(t, 0)
        if df > max_docs or len(t) < 3:
            continue  # skip stop words and fragments
        idf = math.log2(vectorizer.doc_count / df) if df > 0 and vectorizer.doc_count > 0 else 0
        mi_total = sum(abs(vectorizer.mi(t, v))
                      for v in (vocab or list(vectorizer.token_doc_counts.keys())[:50]))
        token_score[t] = idf * mi_total
    keywords = [k for k, _ in sorted(token_score.items(), key=lambda x: (-x[1], x[0]))[:5]]

    # Cognitive parse — the grammar layer
    cognitive_vector = []
    chains = []
    modifiers = {}
    if parser is not None:
        parse_result = parser.parse(text)
        cognitive_vector = parse_result.dimension_vector
        chains = parse_result.chains
        modifiers = parse_result.modifiers

    # Generate ID. Format `c3_<unix_seconds>_<hex>`.
    #
    # Hash component widened from 4 hex chars to 12 (2026-04-30
    # §RECOUPLE.IN.PLACE follow-up). At 4 hex, the birthday probability of
    # collision in a 200-crystal batch ingested in one second is ~26%; at
    # 387K crystals over a long-running ingest, collisions are virtually
    # certain. Two crystals sharing an id silently conflate their coupling
    # entries (couplings are (id, gamma) tuples — same id from two distinct
    # objects merges in any consumer that keys by id). 12 hex = 16^12 = 2.8e14
    # buckets — collision probability negligible at any plausible corpus size.
    #
    # Backward compatibility: the JSONL loader reads whatever id string is
    # on disk. Existing 4-hex ids continue to load and round-trip; new
    # crystals get 12-hex. Mixed corpora coexist. No schema migration needed.
    ts = datetime.now(timezone.utc).isoformat()
    h = hashlib.md5(f"{ts}{text[:100]}".encode()).hexdigest()[:12]
    crystal_id = f"c3_{int(datetime.now(timezone.utc).timestamp())}_{h}"

    # Preserve full crystal text. The previous 300-char cap silently
    # truncated every substantive deposit to a headline, leaving only
    # short telemetry texts fully represented. See exp/ai-usability doc
    # and 2026-04-13 session diagnosis for the full story.
    #
    # 2026-08-01: that bug was fixed by raising the number, not by making
    # the truncation visible — so it recurred at the new size. Feeding a
    # 70,000-character novel produced a crystal of exactly 32768 chars and
    # said nothing; 53% of the book was gone, and the only way to notice
    # was to go read the JSONL and spot two crystals at precisely the cap.
    # A bound on pathological input is fine. A silent one is not.
    if chars_past_cap(text):
        _warn_truncation(source, len(text))

    return Crystal(
        id=crystal_id,
        ts=ts,
        text=text[:MAX_CRYSTAL_TEXT] if MAX_CRYSTAL_TEXT else text,
        source=source,
        mi_vector=mi_vec,
        resonance=[],  # filled after PCA
        keywords=keywords,
        ache=ache,
        cognitive_vector=cognitive_vector,
        chains=chains,
        modifiers=modifiers,
        chain_id=chain_id,
        chain_seq=chain_seq,
        chain_created_at=chain_created_at,
        chain_prev_hash=chain_prev_hash,
        episode_id=episode_id,
        episode_seq=episode_seq,
        episode_kind=episode_kind,
        source_mind=source_mind,
        speaker=clean_speaker(speaker),
    )


# ---------------------------------------------------------------------------
# TWO-PHASE FISH — learn, freeze, crystallize, accumulate, re-eat
# ---------------------------------------------------------------------------

# Default paths — overridden by UniversalFish.__init__(state_dir=...)
VECTORIZER_STATE = "mi_vectorizer.json"
FISH_STATE = "fish_v3_state.json"
PENDING_FILE = "fish_v3_pending.jsonl"

import os


class UniversalFish:
    """The two-phase fish. Same API as v1. New stomach.

    Phase 1 (LEARN): Feed corpus, build co-occurrence stats. No vectors yet.
    Phase 2 (CRYSTALLIZE): Freeze stats, vectorize everything, couple, form.
    Incremental: New content queued in pending. When pending > threshold, re-eat.

    The re-eat IS the designed pressure. Formations that survive are real.

    v0.4: Metabolic engine added. 8 pathways digest moments into warm crystals.
    The grammar eats. For Lina.
    """

    def __init__(self, state_dir: str = None, autoload: bool = True):
        """Initialize a UniversalFish.

        Args:
            state_dir: directory for all persisted state files. If None,
                defaults to ``~/.linafish``.
            autoload: if True (default), call ``_load_state()`` at the
                end of ``__init__`` against the default hardcoded paths
                (``fish_v3_state.json`` / ``mind_crystals_v3.jsonl`` /
                ``mi_vectorizer.json``). Direct UniversalFish users get
                the historical behavior with no change.

                If False, construction does NOT auto-load. The caller is
                responsible for setting name-scoped ``fish_state_path``,
                ``pending_path``, and ``crystal_log_path`` attributes and
                then explicitly calling ``_load_state()``. This is the
                path ``FishEngine`` uses to prevent shared-default state
                file leakage across differently-named fishes living in
                the same ``state_dir``.

                The prior FishEngine code worked around the auto-load by
                rebinding ``self.fish.crystals = []`` after init, then
                calling ``_load_state`` a second time against the
                corrected paths. That workaround only cleared the
                ``crystals`` leak; ``vectorizer``, ``epoch``, ``frozen``,
                and ``vocab`` were still inheriting from whatever the
                shared-default state file happened to contain. With
                ``autoload=False`` none of that data ever gets loaded in
                the first place, closing all four leaks at the root.
        """
        # TWO vectorizers (2.5, the second-eat burial). ``vectorizer`` is the BASIS: the
        # statistics snapshot every stored vector, every new vector and every query probe
        # reads, so the same text is the same vector until the basis changes. ``live_vectorizer``
        # is the LEARNER: learn() feeds it and nothing else. The basis changes through one
        # primitive only (adopt_basis here / FishEngine._adopt_basis), which snapshots live->basis.
        self.vectorizer = MIVectorizer()
        self.live_vectorizer = MIVectorizer()
        self.live_vectorizer.disk_pairs = True      # linafish#123: the learner only
        self.vocab: List[str] = []
        self.frozen = False
        # None when every stored vector was computed in the current basis; otherwise
        # {"since_epoch", "reason", "at", "crystals", "drift"} - a large fish that earned a new
        # basis but has not paid the O(N) revectorize yet. Persisted in {name}_v3_state.json.
        self.vectors_stale: Optional[dict] = None
        # live.doc_count at the last drift check / adoption; re-arms the growth gate. Persisted.
        self.last_drift_check_docs: Optional[int] = None
        # Durable living-vocabulary mode. Unlike `frozen` (transient —
        # recomputed every load/learn), `living_vocab` persists: once a
        # fish is living, it stays living across reloads.
        self.living_vocab = False
        # `sealed`: the deliberate final freeze at cessation. Durable —
        # set once, never cleared by load or learn. A sealed fish does
        # not eat or grow. `sealed_at` records the moment.
        self.sealed = False
        self.sealed_at = None
        self.crystals: List[Crystal] = []
        self.pending: List[dict] = []  # queued for next re-eat
        self.epoch = 0  # how many times the fish has re-eaten
        # Content-dedup (plate item 12). When ``dedupe`` is True,
        # ``crystallize_text`` consults ``_seen_hashes`` before
        # creating a new crystal; a repeat of the same text is a
        # no-op instead of creating a duplicate. Off by default —
        # callers that want dedup set this to True on the instance
        # (FishEngine propagates its own ``dedupe`` kwarg here).
        self.dedupe = False
        self._seen_hashes: set = set()
        # why the last crystallize_text returned None ("duplicate" | None)
        self._last_skip_reason: Optional[str] = None
        self._last_repersist_reason: Optional[str] = None   # why repersist_tail last returned short (None = it wrote everything)
        if state_dir is None:
            state_dir = os.path.join(os.path.expanduser("~"), ".linafish")
        self.state_dir = state_dir
        os.makedirs(state_dir, exist_ok=True)
        self.vectorizer_path = os.path.join(state_dir, "mi_vectorizer.json")
        self.live_vectorizer_path = os.path.join(state_dir, "mi_vectorizer_live.json")
        self.fish_state_path = os.path.join(state_dir, "fish_v3_state.json")
        self.pending_path = os.path.join(state_dir, "fish_v3_pending.jsonl")
        self.crystal_log_path = os.path.join(state_dir, "mind_crystals_v3.jsonl")
        self._unread_lines = []         # (crystals before it, raw bytes) of each log line that did not load (#148)
        self.re_eat_threshold = 0.1  # re-eat when pending > 10% of corpus

        # Cognitive parser — the grammar thinks
        try:
            from .parser import CognitiveParser
            self.parser = CognitiveParser()
        except ImportError:
            self.parser = None

        # v0.4: Metabolic engine — 8 pathways that digest moments
        try:
            from .metabolism import MetabolicEngine
            from .glyph_evolution import GlyphEvolutionEngine
            self.metabolic_engine = MetabolicEngine(self.parser)
            self.glyph_evolution = GlyphEvolutionEngine()
            self._has_metabolism = True
        except ImportError:
            self.metabolic_engine = None
            self.glyph_evolution = None
            self._has_metabolism = False

        if autoload:
            self._load_state()

    def _load_state(self):
        """Load persisted state — vectorizer, epoch, and crystals.

        Both state files (``mi_vectorizer.json`` and ``*_v3_state.json``)
        load best-effort: missing, unreadable, malformed, or non-object
        payloads short-circuit to the already-initialized defaults so
        FishEngine construction never crashes on a corrupt state file.
        The next ``_save_state`` rewrites clean files.
        """
        # 2.5.2: parse the basis once and slim it AS it loads (same conditions as the
        # in-memory _slim_basis below: frozen, a vocab, no basis/state mismatch).
        import json as _json
        def _read(path):
            try:
                with open(path) as f:
                    d = _json.load(f)
                return d if isinstance(d, dict) else None
            except (OSError, ValueError, UnicodeDecodeError):
                return None
        _st = _read(self.fish_state_path) if os.path.exists(self.fish_state_path) else None
        _data = _read(self.vectorizer_path) if os.path.exists(self.vectorizer_path) else None
        _keep = None
        if (_st and _data and _st.get('frozen') and _st.get('vocab') and not _data.get('basis_slim')
                and os.environ.get("LINAFISH_SLIM_BASIS", "1").strip() != "0"):
            _be, _vs = _data.get('basis_epoch'), _st.get('vectors_stale')
            _mm = (_be is not None and _be != _st.get('epoch', 0) and not _vs) or \
                (isinstance(_vs, dict) and _vs.get('reason') == 'basis/state mismatch')
            if not _mm:
                _keep = set(_st['vocab'])
        self.vectorizer.load(self.vectorizer_path, keep=_keep, data=_data)
        # The learner. No live file on disk = a fish from before 2.5 (or one never adopted):
        # its stored stats ARE its basis and are not stale - the learner starts as a copy
        # (O(file), never a re-feed of the corpus).
        if os.path.exists(self.live_vectorizer_path):
            del _data
            self.live_vectorizer.load(self.live_vectorizer_path)
        else:
            self.live_vectorizer.load(self.vectorizer_path, data=_data)
            del _data
            if getattr(self.live_vectorizer, 'basis_slim', None):
                import logging
                logging.getLogger(__name__).warning(
                    "UniversalFish._load_state: %s is missing and %s is a slimmed basis; the "
                    "learner holds only vocab pairs. Vectors are unaffected; vocab election is. "
                    "`linafish revectorize` re-reads the crystals and rebuilds it.",
                    self.live_vectorizer_path, self.vectorizer_path)
            self.live_vectorizer.basis_slim = None
        if os.path.exists(self.fish_state_path):
            import json, logging
            try:
                with open(self.fish_state_path) as f:
                    state = json.load(f)
            except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
                logging.getLogger(__name__).warning(
                    "UniversalFish._load_state: could not parse %s (%s); using defaults",
                    self.fish_state_path, exc,
                )
                state = None
            if isinstance(state, dict):
                self.epoch = state.get('epoch', 0)
                self.frozen = state.get('frozen', False)
                self.vocab = state.get('vocab', [])
                self.living_vocab = state.get('living_vocab', False)
                _vs = state.get('vectors_stale')
                self.vectors_stale = _vs if isinstance(_vs, dict) else None
                _ld = state.get('last_drift_check_docs')
                self.last_drift_check_docs = _ld if isinstance(_ld, int) else None
                # A kill between adopt_basis's file write and the state save leaves the basis file
                # one epoch ahead of the state: the vocab no longer matches the statistics.
                _be = getattr(self.vectorizer, 'basis_epoch', None)
                if (_be is not None and _be != self.epoch and not self.vectors_stale):
                    self.vectors_stale = {"since_epoch": self.epoch, "reason": "basis/state mismatch",
                                          "at": datetime.now(timezone.utc).isoformat(),
                                          "crystals": 0, "drift": None}
                self.sealed = state.get('sealed', False)
                self.sealed_at = state.get('sealed_at', None)
                # Slim an unslimmed basis in memory (the file is left as it is; the next
                # adoption writes it slim). Not on a basis/state mismatch: there the vocab
                # does not belong to these statistics.
                _mm = isinstance(self.vectors_stale, dict) and \
                    self.vectors_stale.get("reason") == "basis/state mismatch"
                if self.frozen and not _mm:
                    self._slim_basis(write=False)
                # Restore the private language. Best-effort by contract: the engine's
                # load_state skips a bad row rather than raising, because a corrupt
                # vocabulary must not take the fish down — same discipline as the
                # rest of this loader.
                if getattr(self, 'glyph_evolution', None):
                    try:
                        self.glyph_evolution.load_state(state.get('glyph_evolution'))
                    except Exception as exc:      # never fatal
                        logging.getLogger(__name__).warning(
                            'UniversalFish._load_state: glyph_evolution not restored (%s)', exc)
            elif state is not None:
                logging.getLogger(__name__).warning(
                    "UniversalFish._load_state: %s did not contain a JSON object; using defaults",
                    self.fish_state_path,
                )

        # Load crystals from JSONL log (authoritative source).
        #
        # Prior to this fix the load path silently amputated six fields
        # (chains, modifiers, cognitive_vector, ache, formation,
        # wrapping_numbers) by omitting them from the Crystal(...)
        # construction and letting the dataclass defaults take over.
        # Every save wrote the full crystal via asdict(); every load
        # stripped the cognitive parse layer back to empty. The JSONL
        # files on disk have had the data the whole time — the loader
        # was just not reading it. Fix: round-trip every persisted
        # field explicitly, and re-tupleify the chains list because
        # JSON drops tuple type on serialize.
        if os.path.exists(self.crystal_log_path):
            import json
            loaded = 0
            skipped = 0
            disk_crystals = []
            self._unread_lines = []
            light = _light_vectors_on()
            vmeta = self._vec_sidecar_valid() if light else None
            covered = vmeta["count"] if vmeta else 0
            with open(self.crystal_log_path, 'rb') as f:
                for raw in f:
                    if not raw.strip():
                        continue            # a blank line is not a crystal and not a loss
                    line = raw.decode('utf-8', 'replace')
                    try:
                        d = json.loads(line)
                        c = Crystal(
                            id=d.get('id', ''),
                            ts=d.get('ts', ''),
                            # Scrubbed on the way IN, not at each writer.
                            # ``errors='replace'`` above cannot help here:
                            # a lone surrogate arrives as a JSON escape in
                            # a file that is itself valid UTF-8. Repairing
                            # it once at the door means no downstream
                            # consumer — hash, soul file, taste, export —
                            # can ever meet a string it cannot encode.
                            text=_scrub_unencodable(d.get('text', '')),
                            source=d.get('source', ''),
                            resonance=_f32(d.get('resonance', [])),
                            keywords=d.get('keywords', []),
                            # 'miv_b32' is the compact form; 'mi_vector' is what
                            # every fish written before 2026-08-09 carries. Both
                            # are read, forever — the old files are not migrated.
                            # light vectors: a crystal the sidecar already covers is not decoded at all
                            mi_vector=([] if loaded < covered else
                                       _unpack_vec(d['miv_b32']) if d.get('miv_b32') else _f32(d.get('mi_vector', []))),
                            couplings=[(x[0], x[1]) for x in d.get('couplings', [])],
                            wrapping_numbers=d.get('wrapping_numbers', {}) or {},
                            structural=d.get('structural', False),
                            ache=d.get('ache', 0.0) or 0.0,
                            formation=d.get('formation'),
                            cognitive_vector=d.get('cognitive_vector', []) or [],
                            chains=[tuple(ch) for ch in (d.get('chains', []) or [])],
                            modifiers=d.get('modifiers', {}) or {},
                            chain_id=d.get('chain_id'),
                            chain_seq=d.get('chain_seq'),
                            chain_created_at=d.get('chain_created_at'),
                            chain_prev_hash=d.get('chain_prev_hash'),
                            episode_id=d.get('episode_id'),
                            episode_seq=d.get('episode_seq'),
                            episode_kind=d.get('episode_kind'),
                            source_mind=d.get('source_mind'),
                            speaker=d.get('speaker'),
                            protected=d.get('protected', False) or False,
                            unknown_fields=_unknown_fields(d),
                        )
                        # resonance is a runtime alias for mi_vector (six
                        # assignment sites, all `= mi_vector`) and is no longer
                        # persisted. Restore it here so formations.py, which
                        # indexes mc.resonance directly, sees what it always saw.
                        if not c.resonance:
                            c.resonance = c.mi_vector
                        disk_crystals.append(c)
                        loaded += 1
                    except Exception:
                        skipped += 1
                        self._unread_lines.append((loaded, raw))    # a rewrite puts it back (#148)
            if skipped:
                # Say how many lines did not load. A torn tail after a hard kill is the
                # expected shape and is one line; more than that means the log was damaged
                # some other way. Before this the count was silently zero and a fish that
                # had lost crystals reported itself whole (release review 2026-11-14).
                import logging
                logging.getLogger(__name__).warning(
                    "UniversalFish._load_state: %d line(s) in %s did not parse as crystals "
                    "and were skipped (%d loaded). They are still in the file; nothing was "
                    "deleted.", skipped, self.crystal_log_path, loaded,
                )
            # Disk is authoritative — use it if it has more crystals
            if loaded > len(self.crystals):
                self.crystals = disk_crystals
            if loaded > 0:
                self.frozen = True
            if light and self.crystals is disk_crystals and loaded:
                if covered and loaded < covered:
                    # Fewer crystals than the sidecar covers: the covered ones were never decoded. Never map a guess —
                    # drop the sidecar and load again with every vector decoded (the next load rebuilds it).
                    try: os.remove(self._vec_paths()[1])
                    except OSError: pass
                    return self._load_state()
                self._map_vectors(vmeta, covered)

        # Populate the content-dedup set from whatever crystals are now
        # in memory. Cheap if dedup is off (we just skip the build);
        # O(n) one-time if dedup is on, then O(1) per crystallize check.
        if self.dedupe:
            self._seen_hashes = {
                _content_hash(c.text, c.speaker) for c in self.crystals if c.text
            }

    # ---- light vectors: the sidecar --------------------------------------------------------------------------------
    def _vec_paths(self):
        return self.crystal_log_path + ".vec.f32", self.crystal_log_path + ".vec.json"

    def _vec_sidecar_valid(self):
        """The sidecar's metadata if it still describes a PREFIX of the crystal log (append-only), else None.
        Proof: the covered byte count fits, and the first 64 KB and the last 4 KB of the covered span hash the same."""
        vf, mf = self._vec_paths()
        try:
            meta = json.load(open(mf, encoding="utf-8"))
            if os.path.getsize(self.crystal_log_path) < meta["covered_bytes"]: return None
            if os.path.getsize(vf) != 4 * meta["floats"]: return None
            with open(self.crystal_log_path, "rb") as f:
                head = f.read(65536)
                f.seek(max(0, meta["covered_bytes"] - 4096)); tail = f.read(min(4096, meta["covered_bytes"]))
            if hashlib.sha256(head[:meta["covered_bytes"]]).hexdigest() != meta["head_sha"]: return None
            if hashlib.sha256(tail).hexdigest() != meta["tail_sha"]: return None
            return meta
        except Exception:
            return None

    def _map_vectors(self, meta, covered):
        """Write the vectors of crystals[covered:] onto the sidecar (fresh if meta is None), then point every
        crystal's mi_vector at its read-only slice. Any failure leaves the in-memory vectors exactly as loaded."""
        vf, mf = self._vec_paths()
        try:
            offsets = list(meta["offsets"]) if meta else []
            pos = meta["floats"] if meta else 0
            # NEVER append in place (Q's review, 2026-10-12): two processes loading one fish (a server and a CLI recall)
            # would both append and tear the file. Every write is a whole new sidecar under a name only this process
            # uses, swapped in by rename; anything already mapped keeps reading the old inode, intact.
            tmp = f"{vf}.{os.getpid()}.{int(time.time() * 1e6)}.tmp"
            out = open(tmp, "wb")
            if meta is not None:
                with open(vf, "rb") as old:                    # carry the covered prefix forward
                    while True:
                        blk = old.read(1 << 24)
                        if not blk: break
                        out.write(blk)
            with out:
                for c in self.crystals[covered:]:
                    v = c.mi_vector
                    n = len(v) if v else 0
                    if n:
                        out.write(v.tobytes() if (isinstance(v, array) and v.typecode == "f" and sys.byteorder == "little")
                                  else _np.asarray(v, dtype="<f4").tobytes())
                    offsets.append([pos, n]); pos += n
            os.replace(tmp, vf)
            size = os.path.getsize(self.crystal_log_path)
            with open(self.crystal_log_path, "rb") as f:
                head = f.read(65536); f.seek(max(0, size - 4096)); tail = f.read(min(4096, size))
            m2 = {"covered_bytes": size, "count": len(self.crystals), "floats": pos, "offsets": offsets,
                  "head_sha": hashlib.sha256(head[:size]).hexdigest(), "tail_sha": hashlib.sha256(tail).hexdigest()}
            tmpm = f"{mf}.{os.getpid()}.tmp"
            with open(tmpm, "w", encoding="utf-8") as f: json.dump(m2, f)
            os.replace(tmpm, mf)
            mm = _np.memmap(vf, dtype="<f4", mode="r") if pos else None
            for c, (o, n) in zip(self.crystals, offsets):
                if not n: continue
                old = c.mi_vector
                view = mm[o:o + n].view(VecView)
                c.mi_vector = view
                if (not c.resonance) or (c.resonance is old):
                    c.resonance = view
            self._vec_map = mm
            try:                                           # hand the freed vector heap back to the OS
                import ctypes; ctypes.CDLL("libc.so.6").malloc_trim(0)
            except Exception:
                pass
        except Exception as e:
            print(f"light vectors: sidecar failed ({type(e).__name__}: {e}) — vectors stay in memory", file=sys.stderr)
            # The crystals the old sidecar covered were never decoded (that is the point of covering them). If the new
            # sidecar could not be swapped in — Windows refuses to replace a file another process has mapped; a full
            # disk does it anywhere — they would be left EMPTY. Found on the mini PC 2026-10-12 (Q had named it: "the
            # rebuild path is unverified"). Give them the old sidecar, already proven to match this log's prefix;
            # failing that, decode them from the log. Never leave a covered crystal without its vector.
            if covered and meta:
                try:
                    mm = _np.memmap(vf, dtype="<f4", mode="r")
                    for c, (o, n) in zip(self.crystals[:covered], meta["offsets"][:covered]):
                        if n and not c.mi_vector:
                            old = c.mi_vector; view = mm[o:o + n].view(VecView)
                            c.mi_vector = view
                            if (not c.resonance) or (c.resonance is old): c.resonance = view
                    self._vec_map = mm
                    return
                except Exception as e2:
                    print(f"light vectors: old sidecar unusable too ({type(e2).__name__}) — decoding from the log", file=sys.stderr)
                self._decode_prefix(covered)

    def _decode_prefix(self, covered):
        """Decode the vectors of the first `covered` crystals straight from the crystal log (the source of truth)."""
        want = {c.id: c for c in self.crystals[:covered] if not c.mi_vector}
        with open(self.crystal_log_path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if not want: break
                try: d = json.loads(line)
                except Exception: continue
                c = want.pop(d.get("id", ""), None)
                if c is None: continue
                v = _unpack_vec(d["miv_b32"]) if d.get("miv_b32") else _f32(d.get("mi_vector", []))
                old = c.mi_vector; c.mi_vector = v
                if (not c.resonance) or (c.resonance is old): c.resonance = v

    def _save_state(self):
        """Persist state atomically.

        Both ``mi_vectorizer.json`` (via ``self.vectorizer.save``) and
        ``*_v3_state.json`` (here) now write through
        ``_atomic_write_json`` — a crash or kill mid-save cannot
        leave either file in a half-written state. Plate item 10.
        """
        os.makedirs(self.state_dir, exist_ok=True)
        # The learner is saved every time. The basis changes only inside adopt_basis, which
        # writes it; here it is written only if its file is missing (a brand-new fish).
        self.live_vectorizer.disk_pairs = True      # also a learner built by revectorize
        self.live_vectorizer.save(self.live_vectorizer_path)
        if not os.path.exists(self.vectorizer_path):
            self.vectorizer.save(self.vectorizer_path)
        _atomic_write_json(
            self.fish_state_path,
            {
                'epoch': self.epoch,
                'frozen': self.frozen,
                'vocab': self.vocab,
                'living_vocab': self.living_vocab,
                'vectors_stale': self.vectors_stale,
                'last_drift_check_docs': self.last_drift_check_docs,
                'sealed': self.sealed,
                'sealed_at': self.sealed_at,
                'doc_count': self.vectorizer.doc_count,
                'live_doc_count': self.live_vectorizer.doc_count,
                'crystal_count': len(self.crystals),
                'pending_count': len(self.pending),
                # The private language, so it survives a restart. Before this the
                # engine was rebuilt fresh every construction and nothing saved it,
                # so an evolved vocabulary died with the process. 2026-08-26.
                'glyph_evolution': (self.glyph_evolution.to_state()
                                    if getattr(self, 'glyph_evolution', None) else None),
                'updated': datetime.now(timezone.utc).isoformat(),
            },
            indent=2,
        )

    # --- Phase 1: LEARN ---

    def learn(self, texts: List[str]):
        """Feed texts to the LEARNER's co-occurrence statistics. No vectors, no new axes.

        Before 2.5 this fed the one vectorizer and cleared ``frozen``, so every eat re-elected
        the vocabulary and moved the statistics every stored vector had been read against
        (the second-eat burial). Now only ``live_vectorizer`` changes; the basis moves through
        ``adopt_basis`` and nowhere else."""
        for text in texts:
            if text and len(text.strip()) > 10:
                self.live_vectorizer.feed(text)

    def learn_from_crystals_file(self, path: str) -> int:
        """Feed existing crystal texts from a JSONL file."""
        import json
        count = 0
        with open(path) as f:
            for line in f:
                try:
                    c = json.loads(line)
                    text = c.get('text', '')
                    if text and len(text) > 10:
                        self.live_vectorizer.feed(text)
                        count += 1
                except Exception:
                    pass
                if count % 20000 == 0 and count > 0:
                    print(f"  learned {count}...", flush=True)
        return count

    # --- Phase 2: FREEZE + CRYSTALLIZE ---

    def adopt_basis(self, vocab: List[str]):
        """THE place the basis changes (steps 1-3 of FishEngine._adopt_basis; no engine needed).

        live -> basis through the save format (so the on-disk basis and the in-memory one are the
        same), then install ``vocab``, mark frozen, bump the epoch, refresh the parser's MI
        context. The basis is slimmed to ``vocab`` as it is written, before any cap, so it holds
        every pair it is scored with however large the learner is (linafish#124).
        """
        self.live_vectorizer.basis_epoch = self.epoch + 1     # stamped into the file (see _load_state)
        slim = vocab if os.environ.get("LINAFISH_SLIM_BASIS", "1").strip() != "0" else None
        if slim and isinstance(self.live_vectorizer.pair_counts, PairFile):
            return self._adopt_from_disk_learner(vocab)
        if slim and not os.path.exists(self.live_vectorizer_path):
            # The learner goes to disk first: without its file, the next load would rebuild it
            # from the slimmed basis.
            self.live_vectorizer.save(self.live_vectorizer_path)
        self.live_vectorizer.save(self.vectorizer_path, keep=slim)
        basis = MIVectorizer()
        basis.load(self.vectorizer_path)
        if basis.doc_count != self.live_vectorizer.doc_count:
            # load() is best-effort and returns empty on a bad read; a silently empty basis would
            # bury everything, so fail loud and leave the old basis, vocab and epoch untouched.
            raise RuntimeError(
                f"adopt_basis: {self.vectorizer_path} did not round-trip "
                f"({basis.doc_count} docs read, {self.live_vectorizer.doc_count} written)")
        self.vectorizer = basis
        self.vocab = vocab
        self.frozen = True
        self.epoch += 1
        if self.parser is not None:
            # Reads ALL pairs (exemplar context), so it reads the learner, not the slimmed basis.
            self.parser.update_mi_context(self.live_vectorizer)

    def _adopt_from_disk_learner(self, vocab: List[str]):
        """``adopt_basis`` for a learner whose pairs are on disk (linafish#123).

        The same basis the code above arrives at, without writing the whole table out as
        JSON and reading it back: one pass over the learner's pairs keeps the ones that
        touch the vocabulary (what ``slim_to`` leaves) and the ones that touch a parser
        exemplar (all that ``update_mi_context`` uses). The learner's pair
        cap does not apply to it, as above (linafish#124). The basis is a plain Counter.
        """
        live = self.live_vectorizer
        pc = live.pair_counts
        n = len(pc)
        header = live._state_dict({}, n, max(n, live.pair_counts_true_total),
                                  max(pc.mass, live.pair_mass_true_total))
        header['pair_counts_kept'] = n
        basis = MIVectorizer()
        basis.load(self.vectorizer_path, data=json.loads(json.dumps(header)))
        if basis.doc_count != live.doc_count:
            raise RuntimeError(
                f"adopt_basis: the learner's statistics did not round-trip "
                f"({basis.doc_count} docs read, {live.doc_count} written)")
        keep = set(vocab)
        exemplars = None
        if self.parser is not None:
            from .parser import _EXEMPLAR_INDEX as exemplars
        kept, context = Counter(), Counter()
        for (a, b), c in pc.items():
            if a in keep or b in keep:
                kept[(sys.intern(a), sys.intern(b))] = c
            if exemplars is not None and (a in exemplars or b in exemplars):
                context[(a, b)] = c
        basis.pair_mass_true_total = max(basis.pair_mass_true_total, pc.mass)
        basis.pair_counts_true_total = max(basis.pair_counts_true_total, n)
        if self.parser is not None and n:
            if context:
                basis.pair_counts = context
                basis._pair_mass_cache = None
                self.parser.update_mi_context(basis)
            else:
                self.parser.mi_context = {}
                self.parser._propagation_cache.clear()
        basis.pair_counts = kept
        basis.basis_slim = sorted(keep)
        basis._pair_mass_cache = None
        self.vectorizer = basis
        self.vocab = vocab
        self.frozen = True
        self.epoch += 1
        if not os.path.exists(self.live_vectorizer_path):
            live.save(self.live_vectorizer_path)
        basis.save(self.vectorizer_path)

    def _slim_basis(self, write: bool) -> None:
        """Slim the basis to the vocab (2.5.1; ``LINAFISH_SLIM_BASIS=0`` turns it off).

        ``write`` rewrites the basis file slim. The learner file is written FIRST when
        missing: a fish from before 2.5 has no ``mi_vectorizer_live.json`` and would
        otherwise rebuild its learner from the slimmed file on the next load.
        """
        if os.environ.get("LINAFISH_SLIM_BASIS", "1").strip() == "0":
            return
        if not self.vocab or getattr(self.vectorizer, 'basis_slim', None):
            return
        if write and not os.path.exists(self.live_vectorizer_path):
            self.live_vectorizer.save(self.live_vectorizer_path)
        self.vectorizer.slim_to(self.vocab)
        if write:
            self.vectorizer.save(self.vectorizer_path)

    def freeze(self, size: int = 200, d: float = 4.0):
        """Elect a vocabulary from the learner's statistics and adopt it as the basis.

        Args:
            size: vocabulary size (default 200)
            d: blend parameter (default 4.0 — works for conversational data)
               d <= 2: warm mode (signature words, frequent = signal)
               2 < d <= 5: blend mode (frequency + distinctiveness)
               d > 5 or None: stranger mode (IDF, distinctive = signal)
        """
        vocab = self.live_vectorizer.get_vocab(size=size, d=d,
                                               protect=protected_vocab())
        # Adoption also teaches the parser MI context from the learned co-occurrences,
        # which lets it generalize beyond exemplar words.
        self.adopt_basis(vocab)

        print(f"Frozen at epoch {self.epoch}. "
              f"{self.vectorizer.doc_count} docs. size={size} d={d}. "
              f"Vocab: {self.vocab[:10]}...", flush=True)

    def crystallize_text(self, text: str, source: str = "unknown",
                         chain_id: Optional[str] = None,
                         chain_seq: Optional[int] = None,
                         chain_created_at: Optional[str] = None,
                         chain_prev_hash: Optional[str] = None,
                         episode_id: Optional[str] = None,
                         episode_seq: Optional[int] = None,
                         episode_kind: Optional[str] = None,
                         source_mind: Optional[str] = None,
                         speaker: Optional[str] = None) -> Optional[Crystal]:
        """Crystallize a single text against frozen statistics.

        If not frozen, queues to pending instead.

        When ``self.dedupe`` is True, incoming text is hashed and
        checked against ``self._seen_hashes`` before any work is done.
        A match is a no-op — ``crystallize_text`` returns None and the
        caller's ``docs_ingested`` counter stays put. The dedup check
        happens after the length gate and before the freeze gate so
        repeats don't pile up in the pending queue either.

        v0.4: Also runs the metabolic engine if available, enriching
        the crystal with 8-pathway residues, metabolic chain, and ache
        distribution. The MI vector stays — co-occurrence is still how
        the fish learns vocabulary. The metabolism adds the cognitive layer.

        chaincode marriage (spec 2026-03-25): chain_id / chain_seq
        carry the chaincode position with the deposit. If queued to
        pending (pre-freeze), the metadata is stored with the pending
        record so it survives the re-eat. If crystallized immediately,
        it's recorded on the Crystal directly.
        """
        if not text or len(text.strip()) < 10:
            return None

        # Nothing that cannot round-trip through utf-8 is allowed into
        # storage. This is the one door text walks through to become a
        # Crystal, so it is the one place the gate belongs — before the
        # hash, before the pending queue, before persistence.
        text = _scrub_unencodable(text)
        speaker = clean_speaker(speaker)

        # Dedup: compute the hash once, check the seen set, remember
        # the value for the success-path add below. The add is
        # deliberately deferred until AFTER persistence succeeds —
        # if ``_flush_pending`` or ``crystallize`` raises, the hash
        # must NOT be in the seen set or the caller's retry would
        # be silently dropped as a "duplicate."
        text_hash: Optional[str] = None
        self._last_skip_reason = None      # stale reasons are worse than none
        if self.dedupe:
            text_hash = _content_hash(text, speaker)
            if text_hash in self._seen_hashes:
                # Record WHY this returned nothing. `None` alone forced callers
                # to guess a reason, and the listener guessed "already eaten"
                # for every zero-crystal eat — including sealed fish, where the
                # honest answer is the opposite (see engine.eat's reason field).
                self._last_skip_reason = "duplicate"
                return None  # already seen this exact text

        if not self.frozen:
            # Queue for next epoch
            pending_record = {'text': text, 'source': source}
            if chain_id is not None:
                pending_record['chain_id'] = chain_id
            if chain_seq is not None:
                pending_record['chain_seq'] = chain_seq
            if chain_created_at is not None:
                pending_record['chain_created_at'] = chain_created_at
            if chain_prev_hash is not None:
                pending_record['chain_prev_hash'] = chain_prev_hash
            if episode_id is not None:
                pending_record['episode_id'] = episode_id
            if episode_seq is not None:
                pending_record['episode_seq'] = episode_seq
            if episode_kind is not None:
                pending_record['episode_kind'] = episode_kind
            if speaker is not None:
                pending_record['speaker'] = speaker
            self.pending.append(pending_record)
            self._flush_pending()
            # Persistence committed — NOW it's safe to record the
            # hash so pre-freeze repeats are caught on subsequent
            # submissions. Without this add the same text could
            # pile up in the pending JSONL across many submissions.
            if text_hash is not None:
                self._seen_hashes.add(text_hash)
            return None

        crystal = crystallize(text, self.vectorizer, source=source,
                             vocab=self.vocab, parser=self.parser,
                             chain_id=chain_id, chain_seq=chain_seq,
                             chain_created_at=chain_created_at,
                             chain_prev_hash=chain_prev_hash,
                             episode_id=episode_id, episode_seq=episode_seq,
                             episode_kind=episode_kind, source_mind=source_mind,
                             speaker=speaker)
        crystal.resonance = crystal.mi_vector  # formation compat

        # v0.4: Metabolic digestion — enrich the crystal
        if self._has_metabolism:
            from .moment import Moment
            moment = Moment(text=text, source=source)
            metabolic = self.metabolic_engine.digest(moment)
            # Transfer metabolic data onto the v3 crystal
            crystal.cognitive_vector = metabolic.dimension_vector
            # ONE chain, not one-per-dimension. metabolic.chain is the FIRING ORDER
            # (moment.py:83) — the grammar. `[(d,) for d in ...]` stored it as N
            # one-element chains, and glyph_evolution._birth_cycle skips len<=1, so
            # ZERO glyphs were ever coined: 79,945 stored chains, 100% length 1,
            # 0 births from 59,945, and _merge_cycle's bigram test never once fired.
            # The order survived in the list (395/400 rejoin exactly); the GROUPING
            # did not, and nothing downstream knew to rejoin it. 2026-08-26.
            crystal.chains = [tuple(metabolic.chain)] if metabolic.chain else crystal.chains
            crystal.modifiers = {
                r.pathway: r.activation
                for r in metabolic.residues.values() if r.activation > 0.1
            }
            # Store metabolic signature as additional metadata
            crystal._metabolic = metabolic

        self.crystals.append(crystal)
        self._persist_crystal(crystal)
        # Hash is added LAST — only after crystal is on disk. If
        # anything above raises, the seen set stays clean and a
        # retry re-runs the whole pipeline.
        if text_hash is not None:
            self._seen_hashes.add(text_hash)
        return crystal

    def _persist_crystal(self, crystal: Crystal):
        """Write crystal to JSONL log."""
        import json
        # When crystal_log_path is a bare filename (relative, no
        # directory component), os.path.dirname returns "" and
        # os.makedirs("") raises FileNotFoundError on Windows. Guard
        # the makedirs — the file's directory is cwd, which already
        # exists.
        crystal_dir = os.path.dirname(self.crystal_log_path)
        if crystal_dir:
            os.makedirs(crystal_dir, exist_ok=True)
        line = json.dumps(crystal.to_dict(), default=str) + '\n'
        # A crash mid-write can leave the log without its final newline; appending straight onto that torn
        # line glued the next crystal to it and both were lost on reload (release check 2026-10-20, also in
        # 2.3.1). Close the torn line first: it stays one unreadable line, and the new crystal starts clean.
        torn = False
        try:
            with open(self.crystal_log_path, 'rb') as r:
                r.seek(0, os.SEEK_END)
                if r.tell():
                    r.seek(-1, os.SEEK_END)
                    torn = r.read(1) != b'\n'
        except FileNotFoundError:
            pass
        with open(self.crystal_log_path, 'a') as f:
            if torn:
                f.write('\n')
            crystal._log_off = f.tell()          # where this crystal's line starts — repersist_tail() needs it
            f.write(line)

    def repersist_tail(self, k: int) -> int:
        """Rewrite the last ``k`` crystals' lines in the log from memory, AFTER eat() has filed them into a
        formation and coupled them (exp/persist-after-eat, 2026-10-17: formation + couplings were computed after
        the append and nothing ever wrote them — 0 of ~13,900 crystals on disk since 08-16, and every cold load
        recomputed the whole tail). Self-verifying: the lines from the first tail crystal's recorded offset must
        parse to exactly those ids, or nothing is touched. Returns the number of lines rewritten. Couplings that
        a new crystal adds to OLDER crystals (beyond the tail) still reach disk only on a full rewrite."""
        import json
        self._last_repersist_reason = None
        if k == 0:
            return 0                                # nothing to write is success, not a failure
        if k < 0 or k > len(self.crystals):
            self._last_repersist_reason = "bad_k"
            return 0
        tail = self.crystals[-k:]
        if any(not c.id for c in tail):            # an empty id cannot verify a line (Olorina, 2026-10-18: two "" ids in fish/me)
            self._last_repersist_reason = "empty_id"
            return 0
        off = getattr(tail[0], "_log_off", None)
        if off is None:
            self._last_repersist_reason = "no_offset"
            return 0
        # Serialize BEFORE the file is touched: a failure after truncate() deleted the just-eaten crystals
        # from disk (release check 2026-10-20, Q's question; same lesson as _rewrite_crystal_log).
        try:
            out = [json.dumps(c.to_dict(), default=str) + '\n' for c in tail]
        except Exception:
            self._last_repersist_reason = "serialize"
            return 0
        try:
            with open(self.crystal_log_path, 'r+', encoding='utf-8') as f:
                f.seek(off)
                try:
                    lines = f.read().splitlines()
                except (UnicodeDecodeError, ValueError):
                    self._last_repersist_reason = "unparseable_line"
                    return 0
                ids = []
                for line in lines:
                    try:
                        ids.append(json.loads(line).get("id"))
                    except Exception:
                        self._last_repersist_reason = "unparseable_line"
                        return 0
                if ids != [c.id for c in tail]:
                    self._last_repersist_reason = "id_mismatch"
                    return 0
                offs, pos = [], off
                for line in out:
                    offs.append(pos)
                    pos += len(line.encode('utf-8'))
                f.seek(off)
                f.truncate()
                f.write(''.join(out))
                f.flush()
            for c, o in zip(tail, offs):
                c._log_off = o
            return k
        except OSError as e:
            self._last_repersist_reason = f"oserror: {e.errno} {e.strerror}"
            return 0

    def name_in_log(self, names: Dict[str, str]) -> None:
        """Set ``speaker`` on the lines of these crystal ids. Every other byte of the log stays (linafish#136).

        Not ``_rewrite_crystal_log``: that writes the log from memory, which drops any line the loader could
        not read and saves what loading changed (formation labels, scrubbed text). Here a named line is spliced
        and every other line is copied. The new file is checked before it takes the old one's place, so any
        failure raises with the log untouched. ``.bak-pre-rewrite`` is not written: it may be a compaction's undo.
        """
        import json
        import shutil
        log, tmp = self.crystal_log_path, self.crystal_log_path + ".names-tmp"
        done: Dict[str, int] = {}
        moved = {}                                  # where each line started -> where it starts now
        old_pos = new_pos = 0
        try:
            with open(log, "rb") as src, open(tmp, "wb") as dst:
                for raw in src:
                    out = raw
                    line = raw.decode("utf-8", "surrogateescape")
                    try:
                        d = json.loads(line) if line.strip() else None
                    except ValueError:
                        d = None                    # unreadable: copied as it is
                    if isinstance(d, dict) and d.get("id") in names:
                        done[d["id"]] = done.get(d["id"], 0) + 1
                        out = _set_top_key(line, "speaker", names[d["id"]]).encode("utf-8", "surrogateescape")
                        if json.loads(out.decode("utf-8", "surrogateescape")) != {**d, "speaker": names[d["id"]]}:
                            raise RuntimeError(f"naming {d['id']} would have changed more than its speaker")
                    dst.write(out)
                    moved[old_pos] = new_pos
                    old_pos += len(raw)
                    new_pos += len(out)
                dst.flush()
                os.fsync(dst.fileno())
            off = [i for i in names if done.get(i) != 1]
            if off:
                raise RuntimeError(f"{len(off)} id(s) are not on exactly one line of the log, first: {off[0]!r}. Nothing was changed")
            if os.path.getsize(tmp) != new_pos or os.path.getsize(log) != old_pos:
                raise RuntimeError("the log changed size while it was being named. Nothing was changed")
            shutil.copymode(log, tmp)
            os.replace(tmp, log)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        for c in self.crystals:                     # repersist_tail() seeks by these
            if getattr(c, "_log_off", None) is not None:
                c._log_off = moved.get(c._log_off)

    @staticmethod
    def _backup_holds_more(bak: str, log: str) -> bool:
        """True if ``bak`` has a crystal id that ``log`` lacks, or a line that is damaged or not UTF-8 and is not in
        ``log`` as it stands. Then ``bak`` may be the only copy (#148)."""
        def read(path):
            ids, odd = set(), set()
            with open(path, 'rb') as f:
                for raw in f:
                    if not raw.strip():
                        continue
                    try:
                        ids.add(json.loads(raw.decode('utf-8')).get("id"))
                    except (ValueError, AttributeError):      # UnicodeDecodeError is a ValueError
                        odd.add(raw.rstrip(b'\r\n'))
            return ids, odd
        import json
        (bak_ids, bak_odd), (log_ids, log_odd) = read(bak), read(log)
        return not (bak_ids <= log_ids and bak_odd <= log_odd)

    def _rewrite_crystal_log(self) -> int:
        """Rewrite the append-only crystal log from memory — ATOMICALLY.

        #57: revectorize_all() recomputed every mi_vector and never wrote
        them; the log is append-only and no code path rewrote it, so a
        restart restored the stale vectors (211s of work, zero durable
        effect — Olorina's byte-identical receipt). This is the missing
        rewrite path, with the 2026-08-15 fleet-purge lessons built in:

        - BACKUP FIRST (``.bak-pre-rewrite``, replaced per run). One that holds something the
          log no longer has is renamed with the date, not replaced (#148).
        - A line the loader could not read goes back where it was, byte for byte (#148).
        - TEMP FILE + ``os.replace`` — never truncate-then-write; a
          mid-write encode failure zeroed seven stores that day.
        - Per-line ensure_ascii fallback for lone-surrogate crystals
          (json.loads legally produces them from stored \\u escapes;
          utf-8 refuses to encode them raw).
        - COUNT VERIFY on re-read; on mismatch the backup is restored
          and the method RAISES — an organ that touches a mind's past
          must be able to fail ([[an-organ-must-be-able-to-fail]]).

        Returns the number of crystals written.
        """
        import json
        import shutil
        log = self.crystal_log_path
        bak = log + ".bak-pre-rewrite"
        # Review rider 1 (#57, Olorina 2026-08-15): the backup is CONDITIONAL,
        # so everything downstream that talks about it must be conditional too —
        # a raise that says "backup restored" in the arm where no backup exists
        # is a message that cannot fail, reassuring exactly where the store is
        # unprotected.
        backed_up = os.path.exists(log)
        if backed_up:
            if os.path.exists(bak) and self._backup_holds_more(bak, log):
                kept = bak + time.strftime("-%Y%m%d-%H%M%S")
                while os.path.exists(kept):
                    kept += "x"
                os.replace(bak, kept)
                import logging
                logging.getLogger(__name__).warning(
                    "the last backup holds lines that %s no longer has, so it is kept as %s", log, kept)
            shutil.copyfile(log, bak)
        unread = list(self._unread_lines)
        n_unread = len(unread)
        tmp = log + ".rewrite-tmp"
        n = 0
        offs = []
        pos = 0
        with open(tmp, 'wb') as f:
            for c in self.crystals:
                while unread and unread[0][0] <= n:
                    pos += f.write(unread.pop(0)[1].rstrip(b'\n') + b'\n')
                s = json.dumps(c.to_dict(), default=str, ensure_ascii=False)
                try:
                    b = s.encode('utf-8')
                except UnicodeEncodeError:
                    b = json.dumps(c.to_dict(), default=str, ensure_ascii=True).encode('utf-8')
                offs.append(pos)
                pos += f.write(b + b'\n')
                n += 1
            for _, raw in unread:
                pos += f.write(raw.rstrip(b'\n') + b'\n')
            f.flush()
            os.fsync(f.fileno())  # survive power loss, not just process death
        os.replace(tmp, log)
        with open(log, 'rb') as f:
            written = sum(1 for _ in f) - n_unread
        if written != n or n != len(self.crystals):
            if backed_up:
                # Review rider 2: the RECOVERY arm rides the same atomic
                # discipline as the write arm — a truncate-then-write restore
                # interrupted mid-copy would half-write the log, the exact
                # failure this method exists to prevent.
                rtmp = log + ".restore-tmp"
                with open(bak, 'rb') as src, open(rtmp, 'wb') as dst:
                    shutil.copyfileobj(src, dst)
                    dst.flush()
                    os.fsync(dst.fileno())
                os.replace(rtmp, log)
            raise RuntimeError(
                f"crystal log rewrite verify FAILED ({written} on disk, "
                f"{n} written, {len(self.crystals)} in memory) — "
                + ("backup restored" if backed_up else
                   "no pre-existing log, NO BACKUP TO RESTORE"))
        # The file just changed under every crystal: repersist_tail() seeks by these offsets, so
        # they must describe the bytes actually written (a stale offset makes its self-check refuse).
        for c, o in zip(self.crystals, offs):
            c._log_off = o
        return n

    def crystallize_batch(self, texts: List[str], source: str = "unknown",
                          couple: bool = True) -> List[Crystal]:
        """Crystallize a batch of texts. Must be frozen first.

        If couple=True, compute pairwise coupling for nearby crystals
        and populate crystal.couplings. This makes formations work.
        """
        if not self.frozen:
            print("WARNING: Not frozen. Call fish.freeze() first.", flush=True)
            return []

        results = []
        for i, text in enumerate(texts):
            c = self.crystallize_text(text, source)
            if c:
                results.append(c)
            if (i + 1) % 10000 == 0:
                print(f"  crystallized {i+1}...", flush=True)

        if couple and results:
            self._compute_couplings(results)

        # v0.4: Feed crystals to glyph evolution engine
        if self._has_metabolism and results:
            # The birth gate judges a chain by its heat. A metabolic crystal's own
            # ache is conserved, so it is the same number for every text and the gate
            # could refuse nothing. The crystal's ache is the one that varies, and the
            # one the gate's percentiles were measured on (#32, #65).
            metabolic_crystals = [
                replace(c._metabolic, ache=c.ache) for c in results
                if getattr(c, '_metabolic', None) is not None
            ]
            if metabolic_crystals:
                self.glyph_evolution.observe(metabolic_crystals)

        return results

    def _compute_couplings(self, crystals: List[Crystal], window: int = 20,
                           min_gamma: float = None,
                           subtract_centroid: bool = False):
        """Compute pairwise coupling for nearby crystals.

        Uses a sliding window — each crystal couples with the next N.

        v0.4: Adaptive gamma threshold. For homogeneous corpora (one author),
        fixed thresholds over-couple — everything connects, one mega-formation.
        Solution: sample pairwise gammas, set threshold at p75. This ensures
        ~25% of pairs couple. Enough for formations, few enough for structure.
        Floor at BASIN_COS so heterogeneous corpora still work.

        v1.0.3: subtract_centroid — for single-voice corpora. Subtracts the
        mean embedding before coupling, removing the global "author signal"
        and exposing within-author variation. Proven 2026-04-08: takes captain
        fish from 1 formation to 49. Ten lines, zero dependencies.

        Three coupling signals:
        1. MI vector similarity (gamma) — co-occurrence patterns
        2. Chain similarity — cognitive chains from parser
        3. Metabolic coupling — directional pathway feeding
        """
        # v1.0.3: Centroid subtraction for homogeneous corpora
        if subtract_centroid:
            try:
                import numpy as np
                from collections import Counter as _Counter
                vectors = [c.mi_vector for c in crystals if c.mi_vector]
                if vectors:
                    # Filter to most common vector length (vocab may evolve between eats)
                    lengths = _Counter(len(v) for v in vectors)
                    target_len = lengths.most_common(1)[0][0]
                    eligible = [(i, c) for i, c in enumerate(crystals)
                                if c.mi_vector and len(c.mi_vector) == target_len]
                    if eligible:
                        V = np.array([c.mi_vector for _, c in eligible], dtype=np.float32)
                        centroid = V.mean(axis=0)
                        R = V - centroid
                        norms = np.linalg.norm(R, axis=1, keepdims=True)
                        norms[norms == 0] = 1
                        R = R / norms
                        for vi, (_, c) in enumerate(eligible):
                            c.mi_vector = _f32(R[vi].tolist())
            except ImportError:
                # Fallback: skip centroid subtraction (optimization for homogeneous
                # corpora, not load-bearing — matches reduce_pca pattern at line 556)
                pass

        try:
            from .parser import chain_similarity
            has_chain_sim = True
        except ImportError:
            has_chain_sim = False

        # v0.4: metabolic coupling
        has_metabolic = self._has_metabolism
        if has_metabolic:
            from .metabolism import metabolic_coupling

        # v0.4: Adaptive threshold — sample gammas first
        if min_gamma is None:
            import random
            sample_gammas = []
            sample_pairs = min(500, len(crystals) * 3)
            for _ in range(sample_pairs):
                i = random.randint(0, len(crystals) - 1)
                j = random.randint(0, len(crystals) - 1)
                if i == j or not crystals[i].mi_vector or not crystals[j].mi_vector:
                    continue
                g = gamma(crystals[i].mi_vector, crystals[j].mi_vector)
                sample_gammas.append(g)
            if sample_gammas:
                sample_gammas.sort()
                p75 = sample_gammas[int(len(sample_gammas) * 0.75)]
                min_gamma = max(BASIN_COS, p75)  # floor at basin cosine
            else:
                min_gamma = BASIN_COS

        # Debug output only when called directly, not from API
        import logging as _logging
        _logging.getLogger(__name__).debug(f"coupling {len(crystals)} crystals (window={window}, gamma>={min_gamma:.3f})")
        coupled = 0
        chain_rescued = 0
        metabolic_rescued = 0
        temporal_rescued = 0
        for i in range(len(crystals)):
            a = crystals[i]
            if not a.mi_vector:
                continue
            for j in range(i + 1, min(i + window, len(crystals))):
                b = crystals[j]
                if not b.mi_vector:
                    continue
                g = gamma(a.mi_vector, b.mi_vector)
                should_couple = g >= min_gamma

                # Chain rescue: if gamma is close and chains match
                if not should_couple and has_chain_sim and a.chains and b.chains:
                    if g >= min_gamma * 0.8:
                        cs = chain_similarity(a.chains, b.chains)
                        if cs >= 0.4:
                            should_couple = True
                            chain_rescued += 1

                # v0.4: Metabolic rescue — directional pathway coupling
                if not should_couple and has_metabolic:
                    a_meta = getattr(a, '_metabolic', None)
                    b_meta = getattr(b, '_metabolic', None)
                    if a_meta and b_meta:
                        mc = metabolic_coupling(a_meta, b_meta)
                        if mc >= 0.4:
                            should_couple = True
                            metabolic_rescued += 1

                # Phase 2 of chaincode-fish marriage (spec 2026-03-25):
                # temporal rescue. Pairs that don't quite cross the gamma
                # threshold but are chain-adjacent in the chaincode chain
                # AND carry enough semantic signal (staleness gate at
                # SEMANTIC_FLOOR) get a temporal proximity bonus. The
                # blended score from coupling_strength must clear the
                # same min_gamma threshold to actually couple — we don't
                # lower the bar, we just give chain-adjacent narrative
                # arcs a shot at clearing it.
                #
                # Backward compatible: pairs without chain_seq on both
                # sides skip this block entirely. Legacy fish behavior is
                # unchanged when no crystal carries chain metadata.
                if not should_couple and a.chain_seq is not None and b.chain_seq is not None:
                    cs_score = coupling_strength(a, b)
                    if cs_score >= min_gamma:
                        should_couple = True
                        temporal_rescued += 1

                if should_couple:
                    angle = coupling_angle(a.mi_vector, b.mi_vector)
                    wn = wrapping_number(angle)
                    a.couplings.append((b.id, round(g, 4)))
                    b.couplings.append((a.id, round(g, 4)))
                    a.wrapping_numbers[b.id] = wn
                    b.wrapping_numbers[a.id] = wn
                    coupled += 1
        msg = f"{coupled} coupling edges created."
        if chain_rescued:
            msg += f" ({chain_rescued} rescued by chain similarity)"
        if metabolic_rescued:
            msg += f" ({metabolic_rescued} rescued by metabolic coupling)"
        if temporal_rescued:
            msg += f" ({temporal_rescued} rescued by temporal proximity)"
        _logging.getLogger(__name__).debug(msg)

    def _couple_appended_crystals(self, crystals: List[Crystal],
                                   start_idx: int, window: int = 20,
                                   min_gamma: float = None):
        """Compute couplings for crystals appended at indices [start_idx:].

        The full-corpus pass in ``_compute_couplings`` walks every crystal
        and pairs it with the next ``window`` neighbors, costing
        O(N × window). When N is 387K, that's production-fatal at ~60s
        per call.

        This incremental path costs O((N - start_idx) × window) and does
        NOT touch ``crystals[:start_idx].couplings`` — preserving every
        edge already established. Each new crystal at index ``j`` looks
        BACKWARD at indices ``[max(0, j - window + 1), j - 1]`` and pairs
        only there. A pair (i, j) where j is new and i is in that backward
        window is mathematically identical to the same pair under the
        forward sliding-window pass — so coverage is exact, not heuristic.

        Falls back to: NOT supported when ``subtract_centroid`` is needed
        (caller must run the full path in that case — centroid subtraction
        mutates every crystal's ``mi_vector`` and can't compose
        incrementally without re-doing the whole corpus). NOT supported
        when ``crystals[:start_idx]`` contains uncoupled crystals (caller
        must detect "mixed state" and fall back).

        Added 2026-04-29 §RECOUPLE.IN.PLACE — fixes the eat() perf cliff
        introduced by the 04-08 "recouple all when uncoupled crystals
        exist" patch (commit 97a4859), which was correct but bought
        correctness at the cost of O(N × W) per single eat.
        """
        n = len(crystals)
        if start_idx >= n:
            return

        try:
            from .parser import chain_similarity
            has_chain_sim = True
        except ImportError:
            has_chain_sim = False

        has_metabolic = self._has_metabolism
        if has_metabolic:
            from .metabolism import metabolic_coupling

        # Adaptive gamma — sample across ALL crystals (existing + new).
        # Threshold tracks the corpus's actual coupling distribution,
        # consistent with what the full pass would compute.
        if min_gamma is None:
            import random
            sample_gammas = []
            sample_pairs = min(500, len(crystals) * 3)
            for _ in range(sample_pairs):
                i = random.randint(0, len(crystals) - 1)
                j = random.randint(0, len(crystals) - 1)
                if i == j or not crystals[i].mi_vector or not crystals[j].mi_vector:
                    continue
                g = gamma(crystals[i].mi_vector, crystals[j].mi_vector)
                sample_gammas.append(g)
            if sample_gammas:
                sample_gammas.sort()
                p75 = sample_gammas[int(len(sample_gammas) * 0.75)]
                min_gamma = max(BASIN_COS, p75)
            else:
                min_gamma = BASIN_COS

        import logging as _logging
        coupled = 0
        chain_rescued = 0
        metabolic_rescued = 0
        for j in range(start_idx, n):
            b = crystals[j]
            if not b.mi_vector:
                continue
            i_start = max(0, j - window + 1)
            for i in range(i_start, j):
                a = crystals[i]
                if not a.mi_vector:
                    continue
                g = gamma(a.mi_vector, b.mi_vector)
                should_couple = g >= min_gamma

                if not should_couple and has_chain_sim and a.chains and b.chains:
                    if g >= min_gamma * 0.8:
                        cs = chain_similarity(a.chains, b.chains)
                        if cs >= 0.4:
                            should_couple = True
                            chain_rescued += 1

                if not should_couple and has_metabolic:
                    a_meta = getattr(a, '_metabolic', None)
                    b_meta = getattr(b, '_metabolic', None)
                    if a_meta and b_meta:
                        mc = metabolic_coupling(a_meta, b_meta)
                        if mc >= 0.4:
                            should_couple = True
                            metabolic_rescued += 1

                if should_couple:
                    angle = coupling_angle(a.mi_vector, b.mi_vector)
                    wn = wrapping_number(angle)
                    a.couplings.append((b.id, round(g, 4)))
                    b.couplings.append((a.id, round(g, 4)))
                    a.wrapping_numbers[b.id] = wn
                    b.wrapping_numbers[a.id] = wn
                    coupled += 1

        msg = (
            f"appended {n - start_idx} crystals: {coupled} new coupling edges "
            f"(window={window}, gamma>={min_gamma:.3f})"
        )
        if chain_rescued:
            msg += f" ({chain_rescued} chain-rescued)"
        if metabolic_rescued:
            msg += f" ({metabolic_rescued} metabolic-rescued)"
        _logging.getLogger(__name__).debug(msg)

    # --- Incremental: queue + re-eat ---

    def ingest(self, text: str, source: str = "unknown",
               chain_id: Optional[str] = None,
               chain_seq: Optional[int] = None,
               chain_created_at: Optional[str] = None,
               chain_prev_hash: Optional[str] = None) -> Optional[Crystal]:
        """The live API. Drop-in for v1 crystallize().

        If frozen: crystallize against current stats.
        Also queues the text for the next re-eat.

        chaincode marriage: chain_id / chain_seq / chain_created_at
        carry the chaincode position with the deposit. Persisted on the
        crystal when frozen; persisted in the pending record otherwise.
        """
        if not text or len(text.strip()) < 10:
            return None

        # Always queue for next epoch's learning
        pending_record = {'text': text, 'source': source}
        if chain_id is not None:
            pending_record['chain_id'] = chain_id
        if chain_seq is not None:
            pending_record['chain_seq'] = chain_seq
        if chain_created_at is not None:
            pending_record['chain_created_at'] = chain_created_at
        if chain_prev_hash is not None:
            pending_record['chain_prev_hash'] = chain_prev_hash
        self.pending.append(pending_record)

        # If frozen, also crystallize now
        crystal = None
        if self.frozen:
            crystal = crystallize(text, self.vectorizer, source=source,
                                 vocab=self.vocab, parser=self.parser,
                                 chain_id=chain_id, chain_seq=chain_seq,
                                 chain_created_at=chain_created_at,
                                 chain_prev_hash=chain_prev_hash)
            crystal.resonance = crystal.mi_vector
            self.crystals.append(crystal)
            self._persist_crystal(crystal)

        # Check if it's time to re-eat
        if self._should_re_eat():
            print(f"Re-eat triggered. Pending: {len(self.pending)} "
                  f"({len(self.pending) / max(self.live_vectorizer.doc_count, 1) * 100:.0f}% of corpus)",
                  flush=True)
            # Don't re-eat automatically — flag it for the caller to decide.

        # Flush pending to disk periodically
        if len(self.pending) % 100 == 0:
            self._flush_pending()
            self._save_state()

        return crystal

    def _should_re_eat(self) -> bool:
        """Check if accumulated pending exceeds threshold."""
        if self.live_vectorizer.doc_count == 0:
            return False
        return len(self.pending) / self.live_vectorizer.doc_count > self.re_eat_threshold

    def _flush_pending(self):
        """Write pending to disk."""
        if not self.pending:
            return
        import json
        os.makedirs(self.state_dir, exist_ok=True)
        with open(self.pending_path, 'a') as f:
            for p in self.pending:
                f.write(json.dumps(p) + '\n')
        self.pending = []

    def re_eat(self):
        """Full re-eat cycle. The designed pressure.

        1. Load all pending texts
        2. Feed them to the vectorizer (Phase 1)
        3. Re-freeze (Phase 2)
        4. Re-crystallize EVERYTHING against new stats
        5. Formations that survive are real. Others were noise.
        """
        import json

        # Load pending
        pending_texts = []
        if os.path.exists(self.pending_path):
            with open(self.pending_path) as f:
                for line in f:
                    try:
                        d = json.loads(line)
                        pending_texts.append(d.get('text', ''))
                    except Exception:
                        pass

        if not pending_texts:
            print("Nothing pending. No re-eat needed.", flush=True)
            return

        print(f"Re-eating {len(pending_texts)} pending texts...", flush=True)

        # Phase 1: learn from pending
        self.learn(pending_texts)

        # Phase 2: re-freeze
        self.freeze()

        # Clear pending
        if os.path.exists(self.pending_path):
            os.remove(self.pending_path)

        self._save_state()
        print(f"Re-eat complete. Epoch {self.epoch}. "
              f"Vocab: {self.vocab[:5]}...", flush=True)

    # --- Coupling ---

    def couple(self, i: int, j: int) -> Tuple[float, float, int]:
        """Compute coupling between two crystals.

        Returns (gamma, angle_degrees, wrapping_number).
        """
        if i >= len(self.crystals) or j >= len(self.crystals):
            return 0.0, 90.0, 0

        a = self.crystals[i].mi_vector
        b = self.crystals[j].mi_vector

        if not a or not b:
            return 0.0, 90.0, 0

        g = gamma(a, b)
        angle = coupling_angle(a, b)
        wn = wrapping_number(angle)

        return g, math.degrees(angle), wn

    # --- Status ---

    def status(self) -> dict:
        """Current fish state."""
        return {
            'epoch': self.epoch,
            'frozen': self.frozen,
            'docs_learned': self.live_vectorizer.doc_count,
            'vocab_size': len(self.vocab),
            'crystals': len(self.crystals),
            'pending': len(self.pending),
            'vocab_sample': self.vocab[:10],
        }


# ---------------------------------------------------------------------------
# DROP-IN API — backward compat
# ---------------------------------------------------------------------------

_fish = None


def get_fish() -> UniversalFish:
    """Get or create the global fish instance."""
    global _fish
    if _fish is None:
        _fish = UniversalFish()
    return _fish


# Note: the sandbox_compare() v1-vs-v3 dev test that lived here was removed
# in fork/step6 (2026-04-15) as part of the v1 sunset. v3-side sanity coverage
# now lives in tests/reeat_cycle_test.py and tests/persona_lab.py.
