# LiNafish Architecture

## Processing Pipeline

```
  Documents                  Crystals              Formations           Output
  ─────────                  ────────              ──────────           ──────

  .md .txt .pdf    ┌──────────────────┐   ┌────────────────┐   ┌──────────────┐
  .docx .json .py  │   CRYSTALLIZE    │   │     COUPLE     │   │     FORM     │
       │           │                  │   │                │   │              │
       ▼           │  text ──► tokens │   │  pairwise γ    │   │  BFS flood   │
  ┌─────────┐      │  tokens ──► 8d   │   │  (Jaccard on   │   │  fill on     │
  │ INGEST  │      │  vector (QLP)    │   │   8d vectors)  │   │  coupling    │
  │         │──────│  + keywords      │───│                │───│  graph       │
  │ extract │      │  + ache score    │   │  crystals with │   │              │
  │ chunk   │      │  = Crystal       │   │  γ > threshold │   │  min size    │
  │ detect  │      │                  │   │  get coupled   │   │  gate (≥2)   │
  └─────────┘      └──────────────────┘   └────────────────┘   └──────┬───────┘
                                                                      │
                      ┌───────────────────────────────────────────────┘
                      ▼
               ┌─────────────┐     ┌───────────────┐     ┌─────────────────┐
               │  PORTRAIT   │     │    SERVE      │     │     GROW        │
               │             │     │               │     │                 │
               │  formations │     │  HTTP /pfc    │     │  new text ──►   │
               │  ──► named  │     │  MCP tools:   │     │  re-crystallize │
               │  cognitive  │────►│   taste, eat, │────►│  re-couple      │
               │  patterns   │     │   pfc, health │     │  re-form        │
               │  ──► fish.md│     │   status      │     │  ──► fish grows │
               └─────────────┘     └───────────────┘     └─────────────────┘
```

## Overview

LiNafish is a cognitive profiling library. It reads a person's writing, measures _how_ they think across 8 dimensions, and produces a portable file (`fish.md`) that any LLM can read to understand that person's cognitive patterns.

The core insight: coupling measures cognitive architecture, not topic. Two texts about completely different subjects will couple if the author uses the same cognitive operations — the same ratio of feeling to structuring to testing. This is what makes the fish a portrait of the person rather than a summary of their topics.

Pure Python. No required dependencies. No GPU. No cloud. No account.

## Stage 1: Ingest

**Module:** `linafish/ingest.py`
**Role:** Read files and extract text chunks.

The ingest layer handles format-specific extraction:

| Format | Method |
|--------|--------|
| `.md`  | Split on headers. Each section becomes a chunk. |
| `.txt` | Split on blank lines (paragraph boundaries). |
| `.pdf` | Extract via PyMuPDF (`fitz`) if available, falling back to `pdfplumber`, else skip. |
| `.docx`| Extract via `python-docx` if available, else skip. |
| `.json`| Extract string values recursively. |
| `.py`, `.js`, etc. | Chunk by class/function definitions. |

Each chunk is a `Chunk` dataclass carrying the text, source path, section name, chunk type (narrative, data, code, metadata), and position within the source file.

Chunking is semantic, not mechanical. A markdown file splits at headers because that is where the author marked meaning boundaries. A 512-token sliding window does not know where meaning lives. Headers do.

**Key function:** `ingest_directory(path) -> list[Chunk]`

## Stage 2: Crystallize

**Module:** `linafish/crystallizer_v3.py` (MI-based, v3)
**Role:** Compress each text into an 8-dimensional cognitive signature.

The engine uses v3 (`crystallizer_v3.py`). The v1 keyword crystallizer described below is historical — it no longer ships as a separate module, but its scoring model explains where the design came from.

### The 8 Dimensions (QLP-8)

| Code | Name | What it measures |
|------|------|-----------------|
| KO | Knowing | Generating, synthesizing, analyzing, extracting |
| TE | Testing | Verifying, validating, measuring, predicting |
| SF | Structuring | Organizing, connecting, framing hierarchies |
| CR | Relating | Contextualizing, bridging, relating to time/place/people |
| IC | Wanting | Feeling, desiring, grieving, hoping, needing |
| DE | Specializing | Domain-specific technical/scientific/philosophical depth |
| EW | Acting | Executing, building, deploying, doing physical work |
| AI | Reflecting | Meta-cognition, learning about learning, self-awareness |

### v1 Vectorization (keyword TF-IDF — historical)

1. Tokenize text into lowercase alpha tokens.
2. For each dimension, count keyword hits from a curated vocabulary (~30-50 terms per dimension).
3. Score = `density * 0.6 + coverage * 0.4`, where density is hit frequency and coverage is vocabulary breadth.
4. Normalize so the maximum dimension scores 1.0.

Result: an 8-element float vector. Deterministic. Reproducible. No model weights.

### v3 Vectorization (mutual information)

1. Build a corpus-wide co-occurrence matrix.
2. Compute mutual information between each term and each cognitive dimension using a canonical seed grammar (8 dimensions x ~10 seed terms).
3. The MI vectorizer learns a vocabulary specific to the corpus — personal vocabulary, not a fixed keyword list.
4. Crystals carry an `mi_vector` (full vocabulary length). `resonance` is a runtime alias for it, kept because `formations.py` indexes `resonance` directly; it is not stored.

The canonical seed grammar ("the grimoire") bootstraps new corpora. As R(n) grows with more exchanges, corpus-specific terms displace the seeds. The grimoire fades by design.

### Crystal Data Structure

A sketch of the real dataclass (`crystallizer_v3.py`; abridged — chain and
episodic metadata fields omitted):

```python
@dataclass
class Crystal:
    id: str                    # SHA-based hash
    ts: str                    # ISO timestamp
    text: str                  # source text (capped at MAX_CRYSTAL_TEXT = 32768 chars)
    source: str                # file path or label
    speaker: Optional[str]     # whose words, as given when eaten; never guessed
    mi_vector: List[float]     # MI-based vector (length = vocabulary)
    resonance: List[float]     # runtime alias for mi_vector; not persisted
    keywords: List[str]        # top tokens by MI contribution
    couplings: List[Tuple[str, float]]  # [(crystal_id, gamma)]
    structural: bool           # long-lived (True) vs ephemeral (False)
    ache: float                # unresolved-tension score
    formation: Optional[str]   # assigned formation name
    cognitive_vector: List[float]  # 8-dim QLP parse [KO,TE,SF,CR,IC,DE,EW,AI]
    chains: List[Tuple[str, ...]]  # thought chains, e.g. [("IC","EW")]
    modifiers: Dict[str, float]    # ^depth +scope *focus ~flex !urgent
```
On disk the vector is written once, as base64 float32 under the key `miv_b32`
(~5x smaller than a JSON float64 list). The loader still reads the legacy plain
`mi_vector` list, so no existing fish is migrated or rewritten.


### Ache

Every crystal carries an `ache` score. In v3 this is `ache_relevance()`
(`crystallizer_v3.py`) — a measure of how much unresolved tension (prediction
error) the text carries, computed as inverse-document-frequency-weighted token
surprise: rare tokens in unusual combinations score high; common tokens in
expected patterns score low. (The old v1 formula
`0.40*cycles + 0.30*misses + 0.30*depth_variance` is gone.)

Ache is fuel, not error. High ache means the text had more to say than the crystal could capture.

## Stage 3: Couple

**Module:** `linafish/crystallizer_v3.py` (coupling pass + `gamma`)
**Role:** Compare crystals pairwise and link those with similar cognitive architecture.

### Gamma Coefficient

The primary coupling metric is a Jaccard-style overlap on the 8-dimensional vectors:

```
gamma(a, b) = sum(min(a_i, b_i)) / sum(max(a_i, b_i))
```

Range: [0, 1]. Two crystals with identical cognitive profiles score 1.0. Two with no dimensional overlap score 0.0.

A secondary cosine similarity check catches directional similarity that gamma misses — texts that point the same cognitive direction but at different magnitudes.

### Adaptive Threshold

The gamma threshold is not hardcoded. When no threshold is supplied, the coupling pass (`crystallizer_v3.py`) samples random crystal pairs (up to 500), sorts their gammas, and sets the threshold to the 75th percentile of the sample, floored at `BASIN_COS` (1/√5 ≈ 0.447). This prevents both under-coupling (sparse corpora) and over-coupling (dense corpora).

### Coupling is the Key Operation

This is where topic drops out and cognitive habit remains. A journal entry about grief (high IC, high CR) and a journal entry about gardening (high IC, high EW) will couple if both show the same pattern of turning feeling into action. The _what_ differs. The _how_ matches. That match is the coupling.

Uses numpy when available for vectorized pairwise computation. Falls back to pure Python with identical results.

## Stage 4: Form

**Module:** `linafish/formations.py`
**Role:** Discover formations — recurring cognitive patterns — from the coupling graph.

### Algorithm

1. **Fission**: If any connected component exceeds 15% of the total crystal count, cut weak links (bottom 30th percentile of gamma within that component) and re-flood. This prevents mega-formations that say nothing.

2. **BFS flood fill**: Treat crystals as nodes and couplings as edges. Run breadth-first search to find connected components. Each component is a candidate formation.

3. **Minimum size gate**: Components with fewer than 2 crystals are discarded. Single crystals are noise or one-offs — formations represent _habits_, which require repetition.

4. **Naming**: Each formation is named from its cognitive signature, not its keywords. The top 2-3 cognitive dimensions form the name: `ACTING+RELATING_via_FEELING`. This names what the person _does_ cognitively, not what they write about.

5. **Theme keywords**: The top 5 keywords across all member crystals are collected for human readability, but the name comes from the dimensions.

### Formation Data Structure

A sketch of the real dataclass (`formations.py`; abridged — trust/ranking
signals omitted):

```python
@dataclass
class Formation:
    id: int
    name: str                     # e.g. "ACTING+RELATING_via_FEELING"
    keywords: List[str]           # most common keywords across members
    member_ids: List[str]         # member crystal ids
    centroid: List[float]         # average QLP vector
    representative_text: str      # most-connected crystal's text
    crystal_count: int
    cognitive_centroid: List[float]  # 8-dim average across members
    top_chains: List[str]         # most common thought chains in members
```

### Shuffle Invariance

Formations are deterministic given the same input. The coupling graph depends only on pairwise gamma values, which are commutative. BFS finds the same connected components regardless of traversal order. Verified experimentally: same formations across 7 randomized input orderings, with only naming tie-breaks varying (from `Counter.most_common` ties).

## Stage 5: Portrait

**Module:** `linafish/engine.py` (`FishEngine.pfc()`, fish.md rendering)
**Role:** Render formations into a human-readable, AI-readable file.

The `fish.md` file is the output artifact. Structure:

```markdown
# [name].fish.md
*N crystals. M formations. Last fed: [timestamp].*

## Formations

**ACTING+RELATING_via_FEELING** (12 crystals)
  Dominant: EW (Acting), CR (Relating), IC (Feeling)
  Theme: work, garden, mother, morning, quiet
  This person habitually turns emotion into physical action
  and tests whether the action landed in relationship.

**KNOWING+TESTING_via_STRUCTURING** (8 crystals)
  ...

## AI Overlay Instructions
[Instructions for any LLM reading this file]

<!-- STATE (machine-readable JSON below this line) -->
```

The file is simultaneously:
- **Human-readable**: anyone can open it and understand the person's cognitive patterns.
- **AI-readable**: any LLM that reads it at session start arrives "warm" — knowing how the person thinks, not just what they have said.
- **Git-versionable**: every change is committed. The fish has a history.

The `pfc()` method returns the formations section as a string, suitable for injection into an AI's context window.

## Stage 6: Serve

**Modules:** `linafish/http_server.py`, `linafish/server.py`
**Role:** Expose the fish over HTTP or MCP for live AI integration.

### HTTP Server (`http_server.py`)

Stdlib-only HTTP server. Zero dependencies.

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/pfc` | GET | Formations as text (the metacognitive overlay) |
| `/boot` | GET | AI primer + formations (full warm-boot payload) |
| `/health` | GET | Engine stats as JSON |
| `/eat` | POST | Feed text: `{"text": "...", "source": "..."}` |
| `/speakers` | POST | Name who said it on crystals already held |
| `/taste` | POST | Cross-corpus match: `{"text": "...", "top": 5}` |
| `/match` | POST | Tight recall (higher threshold than taste) |
| `/fish` | GET | Raw fish.md contents |

### MCP Server (`server.py`)

Stdio-based MCP (Model Context Protocol) server for Claude Code integration. Exposes 5 tools:

| Tool | Description |
|------|-------------|
| `fish_pfc` | Get the metacognitive overlay |
| `fish_eat` | Feed new content |
| `fish_taste` | Cross-corpus matching (looser threshold) |
| `fish_match` | Tight recall (stricter threshold) |
| `fish_health` | Engine statistics |

Both servers wrap the same `FishEngine` instance.

## Stage 7: Grow

**Module:** `linafish/engine.py` (`FishEngine.eat()`, `FishEngine.eat_path()`)
**Role:** Incremental learning. The fish deepens over time.

When new text is fed to the engine:

1. The text is crystallized against the current vocabulary.
2. The new crystal is coupled against all existing crystals.
3. Formations are recomputed (full BFS, not incremental patching).
4. The fish.md file is regenerated and git-committed.

The vocabulary itself can evolve. The v3 engine tracks co-occurrence statistics across all ingested text. When the corpus grows, the MI vectorizer can be retrained (a "re-eat" cycle), which may shift which terms are most informative. Terms that were distinctive early on may become common; new terms may emerge as distinctive.

### Assessment Integration

The engine optionally integrates an RTI-parallel assessment layer:

- **Pre-assessment**: Before first ingestion, screen the corpus to set the intimacy parameter `d` (warm/blend/stranger) and per-term seed weights. Analogous to universal screening in education.
- **Formative assessment**: At each re-eat cycle, compare current state to the last snapshot. What formations survived? What dissolved? What emerged? Adjust seed weights accordingly. The re-eat _is_ the formative assessment — same operation, two lenses.

## Module Map

```
linafish/
├── __init__.py            # Exports: FishEngine, go
├── __main__.py            # CLI entry point (all verbs)
├── engine.py              # FishEngine — the core orchestrator
├── crystallizer_v3.py     # The crystallizer (MI x ache) + coupling pass
├── formations.py          # Formation detection (BFS on coupling graph)
├── formation_gardener.py  # Formation maintenance (merge/prune)
├── ingest.py              # File reading and chunking
├── quickstart.py          # `linafish go` one-command entry
├── server.py              # MCP server (stdio)
├── http_server.py         # HTTP server (stdlib)
├── converse.py            # Multi-fish converse server
├── assessment.py          # RTI-parallel pre/formative assessment
├── metrics.py             # R(n) and growth tracking
├── parser.py              # QLP grammar parser
├── quantum_operations.py  # QUANTUM operation detection
├── metabolism.py          # Metabolic loops between dimensions
├── emergence.py           # Emergence metrics
├── episodic.py            # Episodic recall (moments in time)
├── heart.py               # The heart beat (words surface unbidden)
├── vizmem.py              # Visuospatial sketchpad (image bindings)
├── deep.py                # Optional inference layer (`meditate --descend`)
├── afferent.py            # "Which fish knows about this?" router
├── school.py              # Schools of sub-fish
├── listener.py            # `listen` daemons (stdin/folder/MQTT)
├── daemon.py, daily.py    # Background tending
├── absorb.py              # Import existing AI-memory exports
├── keeper.py, guppy.py    # Keeper voices; self-feeding fish
├── locks.py               # State-file locking
└── data/
    ├── ai_primer.md       # Instructions for any LLM reading a fish
    └── AGENTS.md          # The AI-integrator briefing (`linafish introduce`)
```

(Not exhaustive — see `ls linafish/` for the full list.)

## Design Decisions

**Counting over neural embeddings.** The vector is computed from word counts and a mutual-information vocabulary learned from the corpus itself (v3). This means: no GPU, no model download, no API call, and results reproducible on any machine that can count words. The tradeoff is that a small corpus leans on the seed grammar until its own vocabulary accumulates; `LINAFISH_PROTECTED_VOCAB` reserves axes for terms you care about.

**Local files over databases.** All state lives in `~/.linafish/` as JSON, JSONL, and markdown files. No SQLite. No cloud sync. No account creation. The fish.md file is the primary artifact — if you lose everything else, the fish.md still teaches an AI who you are.

**fish.md is the interface.** The output file is simultaneously documentation, data, and API. A human reads the formations section. An AI reads the overlay instructions. Git versions the changes. There is no separate "export" step — the fish.md _is_ the export.

**Coupling on cognitive dimensions, not topics.** This is the central design choice. Two texts couple when they share cognitive architecture (the same ratio of knowing to feeling to acting), regardless of subject matter. This produces a portrait of _how someone thinks_, not a topic model of _what they write about_.

**Shuffle invariance.** The pipeline produces the same formations regardless of document input order. Gamma is commutative. BFS finds the same connected components regardless of traversal starting point. The only variance is in formation _naming_ when keyword frequency ties occur (Counter.most_common tie-breaking is insertion-order dependent). Formation membership is stable.

**Pure Python with optional acceleration.** Numpy is used when available for vectorized pairwise gamma computation (`couple_crystals`). Without numpy, the same computation runs in pure Python nested loops. Results are identical. Performance differs: numpy matters at >1000 crystals.

**The grimoire fades.** The canonical seed vocabulary bootstraps new corpora but is designed to be displaced as the corpus develops its own distinctive terms. A fish that has ingested 500 documents uses mostly corpus-learned vocabulary. A fish with 5 documents relies heavily on the seeds. This is intentional — the system adapts to the person, not the other way around.
