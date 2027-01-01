# Changelog

All notable changes to linafish are recorded here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

This package is dedicated to [Caroline Marie
Dill](https://github.com/sdill1973a/linafish#what-this-is).

---

## [Unreleased]

### Fixed

- **A fish served with `linafish converse` now gets its upkeep.** Every 6 hours `linafish http` runs the assessment, the
  gardener and the growth record (the fix for #48); `converse` never did. It does now, on the same schedule.
  `serve_converse(re_eat_interval_hours=0)` turns it off. An `/eat` that arrives during a cycle waits for it: on a copy
  of a 34,935-crystal fish a cycle took 1.5 seconds (#159).
- **Upkeep no longer depends on how long the server stays up.** The wait started over at every start, so a server restarted
  more often than every 6 hours never ran a cycle, and nothing said so. It now counts from the fish's last growth record:
  overdue runs two minutes after start, not yet due waits out the rest (#161).
- **With `LINAFISH_LIGHT_VECTORS=on` and numpy 2, upkeep no longer breaks `/health`.** The averages came out as numpy
  numbers, which cannot be written as JSON: the growth record was not saved, and `/health` returned nothing from the first
  cycle on. Found on a live fish by Olorina. The setting is off by default.
- **A growth record cut off mid-write no longer stops a fish from starting.** The record is now written whole or not at all,
  and one that cannot be read is renamed beside itself, kept, and started fresh. Found by Olorina while reviewing #161's fix.
- `POST /re-eat` works on the converse server. `GET /growth` was already telling people to use it (#159).

## [2.7.0] - 2026-12-31

### Changed

- **`taste` looks for your words first.** Until now it ranked memories by likeness of meaning, and a word the fish held
  only once often did not come back at all. The exact-word search (BM25, in the package since 2.4.0 behind
  `LINAFISH_TASTE_SPARSE=on`) is now what answers: on the command line, over MCP (`fish_taste`), `http` and `converse`.
  Set `LINAFISH_TASTE_SPARSE=off` to get the old ranking back. If you already run with `=on`, what changes for you is the
  number fix and `top=0`, both below.
- What to expect from the change:
  - A question with no word the fish holds gets "no signal", not five loosely related memories. One held word is
    enough for an answer, so "what did Bob say about zzqx" still returns memories of Bob.
  - A fish fed one document answers. The old search needed a second document before it could.
  - `relevance` is scaled to the best hit, so the first match always reads 1.0. Read `loudness` for how much of the
    question was found together in one memory.
  - A command that runs once builds the word index each time: about 3 seconds more on a fish of 20,000 memories
    (measured: 3.1 s to load, 2.9 s for the first question, 0.1 s for the next). A server builds it once, and the
    first question after a start or a large feed waits for it.
  - `LINAFISH_QUOTE_MAX_MB=0` still turns the quote rule off, but it no longer keeps the word index out of memory: the
    exact-word search is that index (about 50 MB on a fish with 90 MB of text). `LINAFISH_TASTE_SPARSE=off` with
    `LINAFISH_QUOTE_MAX_MB=0` is the setting that builds none.
  - `fish_match` and `recall` are separate searches and did not change. `fish_match` still answers little for a
    question of a few words.
- `taste` with `top=0` returns no matches on the exact-word search, as it always did on the old one. It used to return
  every memory sharing a word with the question.

### Fixed

- The exact-word search could not find a number. Its index kept letters only, so "127 of 127", a date or a port never
  matched. It keeps digits now. A name with a number stuck to it ("Qwen3", "7pm") is found whole and by its parts of two
  characters or more.

- The exact-word search could answer from a word index that no longer matched the fish. If the fish was emptied or
  reloaded and then held as many memories as before, a question got the memory now sitting at an old position, or
  nothing. The index is rebuilt when the list it was built from has changed. This was in every release with
  `LINAFISH_TASTE_SPARSE=on`; found in the review of this one.

### Known limit

- `grounding.band` is still not a yes or a no. On the exact-word search a sentence made up from words the fish holds can
  read `grounded`, because each word is found. Read the matches and check the source.

## [2.6.0] - 2026-12-20

### Added

- A crystal can record who said it. Pass `--speaker NAME` to `eat`, `listen` or `school eat`, or `speaker` over HTTP, MCP or
  Python. Nothing guesses it: if you don't say, it reads `unknown`. A server's `taste` shows it; `recall` does not yet. (#125)
- `linafish speakers FILE` names who said it on crystals a fish already holds, one `id<TAB>speaker` a line. For a served
  fish, use `POST /speakers`. A name already there is kept unless you ask to overwrite it. (#127)
- `GET /crystals` hands out `episode_id`, `episode_seq` and `episode_kind`, and `POST` stores them, so a question and its
  answer stay a pair when they move to another fish.
- The sparse `taste` reports `loudness`: how much of the question was found together in one memory. `relevance` is scaled
  to the best hit, so it reads 1.0 even when the fish holds nothing on the subject. This number isn't scaled.
- `converse` and `http` now keep memories the question quotes on a fish of any size. They build a word index after they
  start, on a slow background thread, so the first questions don't wait for it. Expect about 50 MB more memory on a fish
  with 90 MB of text. `LINAFISH_QUOTE_MAX_MB=0` turns the rule and the index off. Commands that run once never build it.
- `linafish doctor --name X` says how much the fish grew in the last hour, 24 hours and 7 days, how old the newest memory
  is and where it came from. Before, it gave only file sizes. `listen` ends with how many crystals it wrote and the last
  id, and counts every kind of refusal. `eat` prints the last id.
- When a text is longer than one crystal holds (32,768 characters), the result of `eat` says how many were left out, as
  `chars_dropped`. It's there in Python, over HTTP on `/eat` and `/crystals`, and over MCP. Before, only the log said it.
  Files aren't affected: they are split into short passages first.

### Fixed

- The privacy page said a `.qlp` file was safe to share and held none of your words. That was wrong: it quotes one passage
  of yours word for word, and it can name people. If you shared one, open it and read the `§READING` section. The page also
  said your text is thrown away after eating. It is kept, in the state files and in the folder's git history. The files
  themselves haven't changed, only the page. Every release up to 2.5.3 that has this page said it.
- `taste` could miss a memory the question quotes word for word, though `recall` found it. It now keeps it. (#87)
- A fish's fixed vocabulary basis could lose word pairs to the pair limit, so its scores shifted after a save. It now keeps
  every pair it scores with. (#124)
- On load, a fish checks that its stored vectors match its own basis, and marks itself stale if they don't. (#138)
- Several first questions arriving together could spoil the sparse index, and then no `taste` answered while `/health`
  stayed green. The first question now builds it and the rest wait.
- A crystal record keeps fields this version doesn't know when the log is rewritten. Before, they were dropped. (#128)
- A crystal log line that can't be read, such as one torn by a crash, is no longer dropped when the log is rewritten. It
  stays where it was, byte for byte, and `revectorize` says how many there are. Before, the first rewrite dropped it and
  the second overwrote the only backup. An `eat` that adopts a new basis rewrites the log too, so this could happen without
  anyone running `revectorize`. (#148)
- `.bak-pre-rewrite` is kept under a dated name, not replaced, if it holds anything the log no longer has. (#148)
- `LINAFISH_MAX_CRYSTALS` was ignored by `linafish eat` and by batches, which could grow a fish past its limit. They now
  stop there and say how many passages were refused. `eat` exits with an error when the limit kept everything out.
- `go` on 200 or more passages ignored the limit too, and on fewer it called refused passages "already held". It now keeps to
  the limit and counts refused, already held and not kept apart.
- `watch` ate a whole file again each time it was saved, so a journal you add to every day was stored over and over. It now
  takes only the passages the fish doesn't hold, says how many were new, and names a file it could not read. At the start
  it says how many files changed while it wasn't running, and the command that takes them in.
- `listen` on a folder lost what you added to the end of a file. Its repeat check read only the first 500 characters, so a
  longer file that grew looked like a repeat. It now compares whole passages and takes the new ones.
- Reading a text or markdown file dropped every paragraph of 20 characters or fewer, so "I said no." never reached the fish. A
  short paragraph now joins the one before it, or the one after if it comes first. If you feed a file again that the fish
  already holds, the passages that gained a short line are taken in as new, once.
- The gate that decides which thought chains become a fish's own glyphs could not refuse any. It was handed an ache total
  that is conserved, so it is the same number for every text. It now reads the crystal's ache, which varies. Only code
  that calls `crystallize_batch` reaches this gate; no `linafish` command does yet, so eating and tasting are unchanged.
- Ache across the eight pathways now totals K for every text. It totalled 7K when anything fired and K when nothing did
  (#65).
- The same text could get a different thought chain, or a different fifth keyword, each time Python started, because tied
  scores were settled by the order of a set. Ties now always settle the same way.
- With `LINAFISH_TASTE_SPARSE=on`, `taste` could leave out a memory the question quotes word for word. That route returned
  before the rule that keeps it. It now keeps a whole quote; everything else is answered as before. (#87)

### Changed

- A large fish keeps its learned word pairs in a file on disk instead of in memory, so it needs less memory.
  `LINAFISH_LEARNER_ON_DISK=0` keeps them in memory, as before. (#123)
- The grounding check in `taste` is faster on a fish that ate a lot lately: a median of 71 ms instead of 899 ms on 56,863
  memories, with the same result.
- Opening a large fish is faster. Filing 24,000 memories into formations took 3.1 seconds and now takes 1.8, with the same
  result.
- The formative log's `r_n_delta` is now `crystals_per_formation_delta`, which is what it always measured. It was logged
  beside `r_n`, the share of crystals that couple, and was never the change in it. Entries already in a log keep the old
  name. `DeltaReport.r_n_delta` in `metrics.py` really is the change in its own `r_n` and stays as it was. (#41)
- The phase label in `/health`, `meditate`, `emerge` and the logs says what was counted. Phase 2 read "Self-Authorship"; it
  now reads "new operations, over 10% self-reflection". A book about whaling reached the old label as easily as the
  *Meditations* did (#41). The phase numbers and the keys are the same. In `emerge`, `emergent:` is `self-reflection led:`.
  The maintenance line in the log gives the phase number instead of a label.

### Removed

- `emergent_formations` and `emergent_count` in the `/health` emergence block. They were the old names for
  `meta_dominant_formations` and `meta_dominant_count`, kept since 1.7.1 for anything still reading them (#41).

## [2.5.3] - 2026-12-11

### Fixed

- `recall` missed a query word when the stored text had punctuation next to it. A search for `garfunkel` gave no credit
  to a memory that said "Garfunkel," or "(Garfunkel)", so the right memory could rank below ones that only shared common
  words. Sentence marks, quotes, brackets and markdown now come off a word before it is counted. Symbols that make a
  word what it is stay on: `c++` and `c#` are not `c`, and `.net` is not `net`.
- `recall` weighed a query word by every memory that contained it as a piece of a longer word, so `art` looked common
  because of `start` and `part`. A word is now weighed by the memories that hold it as a whole word, so rare words count
  for more.
- Stopping `converse` or `http` while the background timer was saving left the server running until the supervisor
  killed it. The stop now waits for that save, commits, and exits.
- A slow `git add` that ran out of time was killed and left `.git/index.lock` behind, so every later history commit in that
  fish failed until the lock was deleted. Git now gets time to clean up before it is killed, and `add` and `commit` get 30s
  each instead of 10s. On Windows only the longer limit applies.

## [2.5.2] - 2026-12-03 — "Chartered Fish"

<img src="docs/assets/chartered_fish.png" alt="Chartered Fish: a sea captain holding up a fish" width="220">

### Added

- **Update check you can toggle — OFF by default.** `linafish updates on|off|status|now`. When on, linafish looks at
  PyPI at most once a day after a command, times out in 2 s, and prints one line to a terminal only when a strictly
  newer release exists. Never in pipes, servers or service logs. `LINAFISH_UPDATE_CHECK=1/0` overrides the saved
  setting. Settings live in `~/.config/linafish/`, never in a fish's state dir.

### Fixed

- `doctor --check-updates` told a build AHEAD of PyPI to "update" (a downgrade): it compared versions as text. It now
  compares them as versions and says when you are ahead.

### Added (Chartered Fish)

- **Chartered fish.** A school member can carry a charter — `<member>/charter.json`, `{"about": "...", "terms": [...]}` —
  a base list of what it is about. A chartered member eats only text that touches its charter; the rest slides past
  (the central fish still keeps everything). Text that touches most charters at once (boilerplate, ritual text) is
  skipped by every chartered member (`School(broad_share=0.40)`, applies with 3+ chartered members). Charters are
  read on every eat, so editing one changes what the fish takes next. `refeed` honours the charter. A member with no
  charter behaves exactly as before.

### Fixed

- **The school docstring promised a filter that did not exist.** It said "coupling math decides what sticks", but
  `member.eat()` always added the text, so a topic fish fed from a busy stream filled with off-topic text (one real
  topic fish measured at 97% off-topic). Charters are the filter it described.

### Fixed (memory)

- **2.5.x could need double the memory of 2.4.2 on a big fish.** 2.5.1 loaded the full basis and the full learner,
  then slimmed the basis, so the peak held two full pair tables and the freed memory often stayed with the process.
  On a 15.1M-pair fish 2.5.1 measured about twice 2.4.2's private memory. The basis is now slimmed AS it loads (same
  conditions as before: frozen, a vocabulary, no basis/state mismatch, `LINAFISH_SLIM_BASIS` not `0`), and one parse
  of the file feeds both the basis and the learner. Same fish: 3.40 GB vs 2.4.2's 4.24 GB, peak 4.38 vs 5.51 GB.
  Vectors bit-identical to 2.4.2.
- **Pair tables hold one copy of each word.** Token strings in pair keys are interned at load. A 6.2M-pair table went
  from 1,247 MB to 696 MB with an identical result.
- **Tests no longer touch your `~/.linafish`.** A bare `UniversalFish()` in the suite defaulted to the developer's own
  fish directory and wrote test data into it. Every test now runs with a throwaway home.

### Known (from the cold review, accepted for this release)

- Charter terms match whole words; a term with punctuation (`e.g.`) matches as a substring.
- The broad-text skip applies when text touches MORE than 40% of chartered members (2 of 3 counts). `School(broad_share=...)`.
- `refeed` applies each member's charter but not the broad-text skip, so a refeed can feed a member text a live eat skipped.
- Interned pair tokens live for the life of the process; a server that swaps many large fish keeps their words.
- The learner is still loaded whole when the basis is slimmed at load, on purpose: vocabulary election and grounding
  need every pair, and slimming it would drop rare pairs (names, dates) with no warning.

## [2.5.1] - 2026-11-30

### Fixed

- **The basis no longer costs a second full copy of the statistics.** 2.5 kept the basis as
  a complete snapshot of the vectorizer, but every basis read (`vectorize`/`mi_ache_vector`
  against the fish's vocab, `ache_relevance`, the drift check) touches a pair only when one
  side is a vocab word. At adoption the basis is now slimmed to those pairs
  (`MIVectorizer.slim_to`); unigram counts stay whole and the pair mass is pinned first, so
  vectors are bit-identical. Measured on a real 14.9M-pair fish with a 21,528-word living
  vocab: 302 probes, 0 mismatched; the basis held 5.45M pairs instead of 14.9M; in memory
  +1.4 GB instead of +3.3 GB (CPython 3.12, fresh process); file 183 MB instead of 367 MB.
  A fish with a 200-word vocab keeps far less.
- The 2.5.0 note said a very large fish "can need on the order of a gigabyte more". Measured,
  that fish needed 3.3 GB more on 2.5.0.
- A fish from before 2.5 (one stats file, no `mi_vectorizer_live.json`) slims its basis in
  memory on load and leaves the file untouched. On its first adoption the learner file is
  written before the slimmed basis file, so the learner is never rebuilt from a slimmed file;
  if that file is missing anyway, load warns and `linafish revectorize` rebuilds it.
- A slimmed basis file records `basis_slim` (the words it keeps) and does not trigger the
  "pairs dropped at save" warning.
- **The tokenizer skips encoded blobs.** A run of 200+ non-space characters (an image or file
  stored as text: base64, a `data:` URI) is never a word, but split into alpha pieces it fed a
  real fish ~1,000 such passages and 950,000 junk "words". `tokenize` now skips those runs;
  ordinary text, paths and URLs under 200 characters tokenize as before.
  A stored crystal that holds such a run was vectorized with the old tokenizer, so it matches
  its own text slightly less exactly until `linafish revectorize` (which also drops the junk
  words from the statistics; that is the cleanup for a fish that ate blobs).
- `LINAFISH_SLIM_BASIS=0` stops new slimming; a basis already slimmed stays slim until the next
  adoption or `linafish revectorize` re-adopts it whole.

## [2.5.0] - 2026-11-29

### Fixed

- A lockfile left by a dead writer is now stolen instead of stalling every state write for the full timeout (#91). A live or unknown holder is still waited on; the timeout error says which.
- `/shutdown` no longer claims "nssm will restart"; it says restart is up to your supervisor (#55).
- `tomli` is now declared as a dependency on Python 3.10 (the heart needs a TOML parser there). The "no dependencies" promise holds for 3.11+.
- `linafish go` now commits its work (`go: <name> | N documents, M new passages | ...`), so a later
  `eat` followed by `revert` no longer deletes the whole fish. `eat` commits name their source
  (`ate: <file> | 21c 5f | +15`). `revert` says what it will drop and warns when the fish would be
  empty; `revert` without `-n` discovers the fish like `history`/`diff`.
- Bare `linafish eat` skips byte-identical passages by default (#54) and says
  `N passages already held (skipped)`; `--allow-duplicates` restores the old behaviour.
- `revert` previews net crystals removed (added - deleted), so a rewrite commit no longer reads as
  an empty fish. A no-op `go` re-run no longer rewrites the soul file (`.qlp`), leaving the tree clean.
- `repersist_tail` returned 0 from every failure branch and no caller read it, so a crystal could sit on disk without its formation and couplings, silently. It now records `_last_repersist_reason`, `eat`/`eat_many`/`eat_path` count it in `engine.degraded["repersist_tail"]`, warn once, and `eat()` returns `"repersisted": False` when it fires.
- `revectorize_all` reported `revectorized: True` while per-crystal failures were swallowed (`except: pass`). The result now carries `failed` and `first_error`, `degraded["revectorize_failed"]` counts them, and `linafish revectorize` prints a warning and exits 2 (after committing) when any crystal kept its old vector.
- The eat gate treated a vectorizer exception exactly like a fish with no vocab ("unpredictable", admit). It still fails open, but `eat()` now returns `"gate_error"`, `degraded["gate_error"]` counts it, and it warns once per process (the counter keeps counting; poll `health()["degraded"]`).
- The sparse taste route turned a probe/gamma exception into gamma 0.0, which read as "nothing resonated". It now reports `grounding.band: "error"` with `grounding.error`, a top-level `probe_error`, and `degraded["taste_probe_error"]`.
- `health()` always carries a `degraded` dict (all zeros is the healthy reading).
- **The second-eat burial** (the 2.4.2 "Known" block below stays as the record). Feed batch A, then
  batch B on another topic, and every A note stopped finding itself (30/30 -> 0/30; `linafish
  revectorize` restored it). Mechanism: `learn()` cleared `frozen`, so every eat re-elected the
  vocabulary, AND vectorization reads the vectorizer's live statistics, so a stored vector was "this
  text against the statistics of the minute it was eaten" while a query probe was "this text against
  today's" (`linafish live` kept positions append-only and still scored 0/30). 2.5 holds one basis,
  `(vocab, a snapshot of the vectorizer statistics)`: `fish.vectorizer` is the basis, the new
  `fish.live_vectorizer` is the learner, and the basis changes through ONE primitive
  (`FishEngine._adopt_basis`) - on the first eat, on re-eat, on `revectorize`, and when a sampled
  self-gamma drift check says the fish has moved topic. Stored vectors, new vectors and query probes
  all read the same object, so exact self-recall is 1.0 by construction. A fish under
  `LINAFISH_REVEC_SYNC_MAX` crystals (default 2000) revectorizes on adoption; a larger one keeps its OLD basis
  (nothing is buried) and is marked **stale** until `linafish revectorize` adopts the new one: `taste_dict` always carries `"stale"` (plus `stale_reason`,
  `stale_since_epoch`), `taste()` prepends a `[stale]` line, `health()` carries `vectors_stale` and
  `live_doc_count`, `linafish eat` and `doctor` print the `linafish revectorize` hint. `revectorize`
  clears it (not if a crystal failed to revectorize). Old fish load with their stored statistics as
  the basis and are not stale; a new `mi_vectorizer_live.json` holds the learner.
  Knobs (env or `FishEngine` kwarg): `LINAFISH_REVEC_SYNC_MAX` (2000), `LINAFISH_DRIFT_MIN_DOCS` (8),
  `LINAFISH_DRIFT_MIN_FRAC` (0.05), `LINAFISH_DRIFT_SAMPLE` (16), `LINAFISH_DRIFT_FLOOR` (0.75), `LINAFISH_DRIFT_NOVEL` (0.15: fraction of recent-doc tokens the basis never saw; adopts or flags stale on a topic shift that self-gamma cannot see).
  `_re_eat_locked` and the `go` batch path (re-elected and never revectorized) route through the same
  primitive.
- living_vocab fish now grow at basis adoption, not on every eat — per-eat growth buried old memories (2.4.2 Known); large living fish flag stale until `linafish revectorize` runs.

### Notes

- **Memory:** the basis is a second copy of the vectorizer statistics, so vectorizer memory roughly
  doubles. Measured: +65 MB on a 5,000-crystal fish; a very large fish (millions of co-occurrence
  pairs) can need on the order of a gigabyte more. Slimming the basis to what vectorization reads
  is planned.

## [2.4.2] - 2026-11-14

The grounding band can say `grounded` again, and the package says only what is true
of itself: the tests ship with what they read, the PyPI page's links go somewhere,
and the metadata drops a typing claim it never backed.

**What changes when you upgrade:** `grounding.band` in a served fish's `/taste` JSON
(`format: json`) can be `"grounded"` again. The composition floor that made it
unreachable shipped in 2.2.0; on the two served fish measured for this release, 120 of
120 probes since then came back `thin` or lower, so anything that branched on the band
has likely only seen `thin` / `thin-recent` / `ungrounded`. It will now see `grounded`
for well-attested lines. Same meaning as before: well-attested, not true. Nothing else
changes by default.

### Changed
- **AGENTS.md — the briefing `linafish introduce` prints — no longer tells an AI that
  `thin` means the fish does not hold the thing.** Measured 2026-11-14 on two served
  fish, the band did not separate held from invented (120 of 120 probes came back
  not-grounded, true and invented alike). The band is described as co-occurrence, not
  attestation; an AI is told to read `evidence` and `matches` and check the source
  before saying the fish does or does not hold something. (#113)

### Fixed
- **`eat` no longer crashes under DEBUG logging.** Nine `logger.debug(...)` calls in
  the engine still carried `file=sys.stderr` from when they were `print`s; with
  `logging` at DEBUG, `eat_path` and the maintenance cycle raised
  `TypeError: Logger._log() got an unexpected keyword argument 'file'`. Pinned by a
  test over the module source.
- **A crystal log with lines that do not parse now says so on load.** `_load_state`
  skipped them silently and the fish reported itself whole; it now logs one warning
  with the count ("2 line(s) ... did not parse ... 1 loaded"). Blank lines are not
  counted. Nothing is deleted — the lines stay in the file.
- **A one-document fish says why it cannot answer.** Fed a single note, the fish
  freezes in stranger mode with an empty vocabulary (every idf is 0), the crystal's
  vector is empty, and `ask`/`taste` said "Text too short or no signal detected" about
  a query that was neither. `taste_dict` now returns `reason: "no_vocab"` and `taste`
  says the fish has crystals but no vocabulary yet; a second piece of writing gives it
  axes. (The first crystal's vector stays empty until `revectorize`; see Known.)
- **Docs caught up with the band change below:** AGENTS.md no longer says "none came
  back `grounded`" (that was the pre-fix measurement); the `taste_dict` docstring no
  longer tells readers `thin` "IS the answer"; `docs/testing.md` describes both guards.

- **`linafish converse` without `-n` serves the fish that is there.** The parser defaulted
  the name to `linafish`, so after `go ~/my-writing` a bare `converse` (which `doctor` itself
  suggests) served an empty fish of that name for as long as it ran. It now follows the rule
  `http` and `serve` got in 2.3.2: one fish in the state dir is served and named on stderr;
  several is a refusal that lists them. `docs/configuration.md` said the default was
  `linafish` for all three servers; corrected.
- **The MCP server answers every request.** `resources/list`, `prompts/list` and any other
  method it does not implement got no reply at all, so a client that probes them (several
  do, whatever the advertised capabilities) waited on the request until its own timeout.
  Any request with an `id` now gets JSON-RPC `-32601 Method not found`; notifications stay
  silent.
- **`eat` on a sealed fish says so and exits 1.** It printed `0 crystals added`, a full
  portrait, and exit 0 — a silent no-op that reads as success. Now: `Fish 'x' is sealed
  (at …) — nothing eaten` on stderr, exit 1.
- **`live`, `seal`, `compact` and `revectorize` commit.** They saved state without a commit
  (the 2.3.0 default), so the fish repo sat dirty: `history` did not show the seal and
  `revert` failed with git's "local changes would be overwritten". Each now commits under
  its own name, and `*.bak-*` (the crystal-log backup `compact`/`revectorize` leave behind,
  a full copy of every crystal) is ignored first so the commit does not store it. A copy an
  earlier commit already tracked stays tracked until `git rm --cached <name>_crystals.jsonl.bak-pre-rewrite`.
- **`keeper init` prints a next step that feeds the keeper it just made.** The `Feed:` hint
  had no `--state-dir`; run as printed on a custom state dir it created a new, empty fish of
  the same name under `~/.linafish` instead. The hint now names the keeper's own directory.
- **`doctor` and `capabilities` no longer print a `FutureWarning`** on every run when
  PyMuPDF ≥ 1.24 is installed (`import fitz` is deprecated there); the new module name is
  tried first, in the dependency probes and in the PDF reader. `doctor`'s port labels no
  longer carry this box's own fish names (`me fish`, `room fish`).
- **`grounding.band` can reach `grounded` again, and it now needs most of the query's
  pairs attested, not one.** Calibrated 2026-11-14 on two served fish (21K and 41K
  crystals) with 20 invented / 20 true / 20 identity lines each: 0 of 120 came back
  `grounded`. Two causes. (1) The composition floor (top-match gamma ≥ 0.885) was
  unreachable by construction — a stored crystal's own text, re-tasted verbatim, scores
  gamma 0.34–0.43 against its own vector because the vectorizer keeps moving after the
  crystal is stored — so every line that cleared the evidence edge was demoted, true and
  invented alike. gamma also does not separate true from invented (AUC 0.46, chance level; it ranks an
  invented line above the namesake line from the README on both fish). The default
  floor is now 0.0: gamma 0.0 (nothing resonated) still can never be grounded; the
  `gamma_floor` parameter stays for callers who want a stricter cut. (2) `max_evidence`
  does not separate either (AUC 0.70) — one borrowed real pair lifts an invented sentence
  over 1.30 — but `mean_evidence` does (AUC 0.95). `grounded` now also requires
  `mean_evidence >= 0.25`; below it the band is `thin` with `demoted_by: "spread"`.
  Threshold chosen on half the rows (0.247) and checked on the other half (0.209). Result
  on the held-out half, computed from the recorded features of the 120 probes (not re-run
  live — the served fish carry the installed build): invented→grounded 0/20,
  true→grounded 12/20, identity 6/20 (before: 0 everywhere). The namesake line from the README
  is `grounded` on both fish under the new gate; it was `thin` on both before. Still true and still documented: `grounded` means well-attested,
  not true — a short invented line that borrows one real pair still grounds — and `thin`
  does not mean the fish lacks it. (#114)
- **`pytest` from the released tarball runs clean.** The 2.4.1 sdist carried the tests
  but not the repo-root `AGENTS.md` or `scripts/migrate_to_addressed_formations.py`
  that two of them read, so a run from the tarball failed 2 of 674. Both ship now.
- **The links on the PyPI page go somewhere.** PyPI renders the README without
  rewriting relative links, so every `docs/…` and `AGENTS.md` link on the project page
  pointed at a URL under pypi.org that does not exist. They are absolute now; GitHub
  renders them the same.

### Maintenance
- Dropped the `Typing :: Typed` classifier: no `py.typed` marker has ever shipped and
  nothing type-checks the package, so the classifier promised something the wheel did
  not carry (since 1.1.2).
- The `Research` URL in the package metadata now points at the paper's concept DOI
  (10.5281/zenodo.18477224), which resolves to the latest version. It used to point at
  the original record; the author has since published a version that partially
  withdraws the AI-judged results, and that is the one a new reader should land on.

### Known (measured 2026-11-14, not fixed — a design call, see the release review)
**Fixed in 2.5.0** — see "The second-eat burial" under [2.5.0] above; this block stays as the record of the measurement.
- **Every re-freeze makes earlier crystals lose to the newest batch.** `eat_path` and
  per-text `eat` re-elect the vocabulary and bump the epoch on every call (a served
  21K-crystal fish reads epoch 40,210). Stored vectors keep the statistics of the day
  they were eaten; a query is vectorized with today's. Measured on two 30-note
  batches: a note's own text finds itself top-1 30/30 after one batch, **0/30** after
  the second (the winner is always a batch-2 note, gamma 0.92 vs 0.58 to itself);
  same 60 notes in one batch, 30/30. `linafish live` keeps positions stable but does
  NOT fix this (0/30 too). `revectorize` restores 30/30. Nothing runs it or tells the
  user to. The `revectorize_all` docstring describes the opposite failure ("vocab is
  frozen after the first batch") and is wrong about the mechanism.

### Docs
- Truth sweep before release. AGENTS.md's band paragraph describes the gate as it is after
  the fix above (`grounded` is reachable; `thin` is still not absence). `eat` has not left a
  copy of the fish in the current directory since 2.4.1, and getting-started and
  configuration stop saying it does. The `--vocab` JSON / `extend_vocabulary()` advice in
  how-it-works and architecture, which nothing reads, is replaced by
  `LINAFISH_PROTECTED_VOCAB`; the two 2.4.0 opt-ins (`LINAFISH_TASTE_SPARSE`,
  `LINAFISH_LIGHT_VECTORS`) join the environment table. privacy.md names the verbs that
  reach the network and when. The paper is cited by its Zenodo title, and the PyPI
  `Research` link points at the concept DOI so it resolves to the withdrawal-corrected
  version instead of the original. Test counts regenerated.

## [2.4.1] - 2026-11-08

Fixes found by two AI minds installing linafish from the README as strangers would
(one on Linux, one on Windows), plus a one-page README.

**What changes when you upgrade:** `eat` without `-o` no longer leaves a `<name>.fish.md`
in the folder you run it from; the fish is in its state directory (`~/.linafish/` by
default). Scripts that read the old copy should read the state-directory file or pass
`-o`. `doctor` may take a few seconds longer when a port is held by a daemon that does
not answer.

### Changed
- **README is one landing page instead of four.** About 160 lines: what linafish is, a
  first fish, how your AI reads it, heart, and links to the docs. The command list, the
  research and the origin story each appear once.

### Fixed
- **`eat` no longer writes `<name>.fish.md` into the folder you run it from.** The fish
  lives in its state directory only.
- **`check` says "I know you." only at about 30 entries**, the bar its own advice already
  named. Below that it calls the portrait a first sketch.
- **`http` on a busy port says what is actually on it:** the same fish, a different fish
  (use `-p PORT`), one still loading, or something that is not a fish.
- **`doctor` counts only daemons serving this state directory's fish.** On a shared
  machine it used to report other people's servers as yours.
- **`converse` gets the eat-latency save gate `http` already had.** A served `/eat` on a
  21K-crystal fish took 13–18 s because every eat rewrote the whole fish.md; the full save
  now runs every 200 eats and on a 30 s timer, off the request path. Crystals are still
  written to the append-only JSONL on every eat; shutdown flushes.

### Maintenance
- CI: actions/checkout and actions/upload-artifact to v7; setuptools dev bound to <85.

## [2.4.0] - 2026-10-20

A faster fish, a fish that keeps what it learned at eat, and Windows support that reads
your writing in whatever encoding it was saved in. Two new retrieval and storage modes
ship off by default; turn them on with an environment variable.

**What changes by default when you upgrade:** taste and eat are faster (numpy, when it
is installed), vectors take less memory, and each eat now writes the crystal's formation
and couplings to disk instead of recomputing them on every cold load. Existing fish load
as they are; no migration step.

### Added
- **Sparse-key taste (opt-in): `LINAFISH_TASTE_SPARSE=on`.** A BM25 index over each
  crystal's own terms (`linafish/sparse.py`, `FishEngine.taste_sparse`). On two live fish
  (35K and 14K crystals) the dense vector ranked by vector length more than by content;
  the term index answered the same test queries at 6–10 of 10, 1–139 ms per answer. The
  sparse route carries the same grounding band as the dense one. The dense vector is
  untouched and still drives eating.
- **Light vectors (opt-in): `LINAFISH_LIGHT_VECTORS=on`.** Vectors live once in a
  memory-mapped float32 sidecar beside the crystal log. Each write is a whole new sidecar
  swapped in by `os.replace`, so a reader never sees a torn page; if the swap fails
  (Windows refuses to replace a mapped file; a full disk), covered crystals fall back to
  the old sidecar or the log and never come back empty. Formations keep a digest of
  their text instead of a second copy.

### Changed
- **Persist after eat.** Formation and couplings were computed after the crystal was
  appended and never written, so every cold load recomputed them. `repersist_tail`
  now rewrites the just-eaten lines once they exist. It verifies by id and refuses when
  the tail moved or an id is empty, and it serializes every line before it touches the
  file, so a failure leaves the log as it was.
- **Faster scoring.** `gamma_scan` scores the whole fish in one numpy pass for taste,
  match and pivot (same match set and top 10 on a real fish, 5–6x faster). `gamma` and
  `coupling_angle` use numpy for long vectors (eats ~9x faster on a 13.8K-crystal fish).
  Without numpy, or under 64 vectors, the plain loop runs as before.
- **float32 in memory.** `mi_vector` and resonance load as `array('f')` straight from the
  stored float32 bytes: identical values, about an eighth of the memory.

### Fixed
- **An eat after a crash no longer disappears.** If a crash left the crystal log ending
  mid-line, the next eat was appended onto that torn line and both were lost on reload
  (2.3.1 did this too). The append now closes the torn line first; it stays one
  unreadable line, which the loader skips, and the new crystal is kept.
- **Windows: writing in any common encoding.** Files are read as UTF-8, UTF-16 or UTF-8
  with a BOM, and fall back to cp1252 per line rather than for the whole file, so one
  stray byte no longer turns a whole document into replacement characters. `read_jsonl`
  and `read_csv` stream again. MCP stdio is UTF-8; `server.py` guards `sys.stdin.buffer`.
  A PowerShell getting-started guide. (Reviewed by Olorina.)
- **Tests are Windows-safe.** The CLI tests set `USERPROFILE` as well as `HOME`, so the
  suite never writes into a tester's real `~/.linafish`.

## [2.3.1] - 2026-09-24

A small release: two feeders can now refuse repeats, and a vocabulary guarantee built
for one fish is now a switch you turn on rather than a default everyone gets. Upgrading
changes nothing for a fish unless you set the new variable.

### Changed
- **Protected vocabulary is opt-in: `LINAFISH_PROTECTED_VOCAB`.** A protected term that
  occurs in your corpus at least once is reserved an axis before scoring, so a rare but
  identity-bearing word can never be squeezed out of a fish's coordinate system. It never
  invents a term the corpus has not said, and it reserves at most half the vocabulary.
  Unset or `off` (the default): no reserved axes, the same election as 2.3.0. `on`: the
  package's built-in identity set (`PROTECTED_VOCAB` in `crystallizer_v3.py`, written for
  the author's own fish). A comma list names your own terms:
  `LINAFISH_PROTECTED_VOCAB=maria,river,garden`. The protection is wired into every
  vocabulary election — freeze, rebuild, re-eat, fusion, quickstart, and the append-only
  `extend_vocab`. On master between 2.3.0 and this release it was on for everyone with no
  switch; a pre-release review caught that one mention of a common word like "home" took
  a front slot in a stranger's fish. Tested both ways, including a default-off freeze that
  must not reserve a present term.

### Added
- `linafish converse --dedupe` — a served fish can refuse a byte-exact repeat on `/eat`
  (reply `{"crystals_added": 0, "reason": "duplicate"}`). The engine has carried
  `dedupe=True` for every direct caller; the served path never exposed it. Receipt: a
  feeder killed at the hour re-sent the same 491 chunks fourteen times and a served fish
  took 2,175 exact copies. Off by default.
- `linafish school eat --dedupe` — the same refusal for every fish in a school (central
  and members). Off by default; `listen` already dedupes by default.
- `MIVectorizer.extend_vocab(..., protect=, protect_max_frac=)` and
  `crystallizer_v3.protected_vocab()` (the set as the environment configures it).

### Fixed
- **Bare read verbs find the fish `go` built.** `ask`, `check`, `whisper`, `meditate`, `history` and `diff` no
  longer default `-n` to `linafish`; with no name they use the one fish in the state dir (several: the most
  recently fed, said on stderr). `http` and `serve` serve the one fish, and REFUSE and list when there are several.
  Verbs that change a fish (`revert`, `session`, `compact`, `revectorize`, `listen`, …) keep an explicit default.
  Tested through the real parser (the older test bypassed it).
- **Fusion's vocabulary-stability check could not fail under protection.** It compared the
  first 20 vocabulary terms between cycles; with protection on, those are a fixed block of
  protected terms, so fusion declared "stable" after one cycle whatever the corpus axes did.
  It now compares the head with protected terms removed.
- The "What's next" hints `go` prints name the fish (`-n`, and `--state-dir` when not the
  default) and no longer suggest `http --feed <dir>`, which built a second fish.
- `--vocab` and `--hint` say in `--help` that they are no-ops (they have been since the v3
  vectorizer; they only warned at runtime).
- Docs: the README quickstart no longer ends in "Several fish live here"; the AGENTS.md that
  `linafish introduce` prints matches the repo copy and no longer gives a failing
  `http --feed` step or calls `/pfc` JSON; `docs/testing.md` counts regenerated;
  README opening rewritten to say what a fish IS — a record that keeps learning, versioned, readable by any AI —
  with the study stated plainly (one rater, the subject, blind; the AI-judged follow-up withdrawn pending a re-run),
  tested on two cold readers; `docs/configuration.md` corrected (`--vocab`/`--hint`, the `eat` flags, `room`'s broker
  flags, `hunt --swim`) and documents `LINAFISH_PROTECTED_VOCAB`. New:
  **`docs/getting-started.md`** — your first ten minutes.

### Known limitations (found in the same review, not fixed here)
- Fish that share one `--state-dir` share one vectorizer, so eating an unrelated fish into
  the same directory changes another fish's answers. Use one state dir per fish.
- Asking a fish name that does not exist initialises the state dir and answers "empty",
  so a typo looks like an unfed fish.
- The next-step hints written into `fish.md` still omit `--state-dir` (the ones `go` prints now carry it).
- `School.add_member` does not pass `dedupe`; after a restart, dedupe does not recognise
  repeats of texts longer than 32,768 characters.

## [2.3.0] - 2026-09-15

A fish is a directory of your writing's cognitive record — crystals, their vectors, and a
readable `fish.md` — not a running process. Two defaults changed in this release. Read
those first if you upgrade a running install.

**Known gap, stated up front.** This release gives a fish two ways to say no at the door —
a heartbeat guard, and an opt-in surprise gate — and a ceiling it stops at. It does not yet
carry the design's post-entry noise organ: usage decay and a safe prune (Canonical Grammar
step 5, *"prune unused glyphs when frequency < minimum_threshold"*; LIFI's
`decay_rate(time, reuse_frequency)`). Until that ships, the ceiling is a stop, not a cleaner:
a fish that reaches `LINAFISH_MAX_CRYSTALS` refuses and holds, it does not tidy itself. The
store rule the design promises — *everything enters, ache sorts* — is why the gate is off by
default and why the organ is the next build.

### Fixed (2026-09-13)
- **Retained MQTT deliveries are refused as state, not eaten as messages** — `linafish listen`
  and `linafish room` both subscribe on every (re)connect, and a broker answers each new
  subscription with the retained value of every topic; eaten naively, each replay was a new
  crystal. On a node that restarts on OOM this is a loop (reported by THX on a peer node:
  80,673 → 130,757 crystals in 20 days). The listener now reports `retained` in its refusal summary; the room daemon
  counts it as a skip. `clean_session` is unchanged — a re-subscribing client gets the retained
  set regardless, so the retain flag is the guard.
- **A reachability test per guard** (`tests/test_guards_are_reached.py`): every live entry
  point must reach `FishEngine.eat()`, the engine must carry heartbeat/habituation/ceiling,
  both MQTT transports must check `retain` before feeding, and `admit=False` is allowed only in
  the declared deposit verb. A guard built on the wrong path now fails the day it is written.

### Changed defaults

- **The fish can refuse what it can predict — opt in.** With `LINAFISH_HABITUATION=on`, every
  path that feeds a fish — `listen`, `room`, the HTTP and converse servers, a school — writes in
  proportion to *surprise*.
  Deliberate deposits — `eat FILE`, `go`, or `engine.eat(text, admit=False)` from Python —
  always write. A message that its source's stream already
  predicts is counted, not crystallized; heartbeats and status pings are never
  crystallized; a spike in surprise starts a new episode. Every refusal is counted beside the
  fish's state; `listen` prints the counts when the stream seals. Off by default: the design's own store rule is "the valve is open, everything enters,
  ache sorts", and the post-entry organ that rule relies on (usage decay, a safe prune) is
  not yet wired — so refusing at the door is a choice a node makes, not a default it
  inherits. `LINAFISH_HABITUATION_FLOOR` tunes it (default `0.05`: on a 2,000-message repetitive
  stream and 298 passages of ordinary prose, that floor refused 89% of the stream and
  none of the prose). What the fish cannot predict —
  its first message from a source, or a fish with no vocabulary yet — is always written.
- **The Python engine no longer commits to git on every eat.** `FishEngine(git_autocommit=…)`
  defaults to `False`. The crystal log is the durable record; a commit is a rollback point,
  and one per stream is what a rollback point is for. `linafish eat` from the shell still
  makes one commit per eat, `listen` one per stream, and the long-running servers (`serve`,
  `converse`, a school) commit every 100 eats. If your own code relied on the old default, pass `git_autocommit=True` or
  `commit_every_n_eats=N`.

### Changed behaviour (not a default)

- **`linafish eat FILE --state-dir DIR` no longer also writes `NAME.fish.md` into the
  current directory.** Before, it wrote two copies: one in the state directory and one where
  you ran the command. Now, with an explicit `--state-dir`, the copy in the state directory
  is the output. To get the extra copy back, pass `-o ./NAME.fish.md`. A bare `eat` with no
  `--state-dir` is unchanged.

### Added

- **A ceiling the fish can refuse at.** `FishEngine(max_crystals=N)` or
  `LINAFISH_MAX_CRYSTALS=N`: at N crystals, `eat()` returns `reason: "ceiling"` instead of
  growing. Every crystal is resident in memory at roughly 90 KB; set this on a machine that
  has been running out of memory. Unset means no ceiling, as before. A ceiling is a stop,
  not a cleaner — see the known gap at the top of this release.
- **Episodes on streams.** Crystals written by a listener carry `episode_id` and
  `episode_seq`, so `recall_episodic` can walk a stream in time. Older stream crystals stay
  as they are and still answer.
- **A living vocabulary has two doors.** `linafish live -n <fish>` lets the axis set grow.
  The traditional door admits a term that out-ranks an incumbent. The emerging door admits
  a term that is rising in the recent window even when it never out-ranks the old guard.
  Existing axes never move.
- **Every environment variable is documented** in `docs/configuration.md`, in one table.

### Fixed

- The emerging door kept time on a borrowed clock: after a stretch with tracking off, a
  term that had gone quiet still read as rising. It has its own clock now; files written
  before it self-heal on the next feed. Rebuilding a living fish's vectors no longer wipes
  its emergence record.
- The listener's expectation is tied to the vocabulary it was built against. When the
  vocabulary is re-derived, the old expectation is dropped and the next message is written
  as unpredictable, instead of being compared against the wrong axes.
- Two episodes cut inside the same second for one source no longer share an id.
- Intensifiers (`very`, `really`, `extremely`, …) now count toward the `*` (emphasis) modifier
  instead of being discarded as stopwords. Modifier scores for text with intensifiers shift
  accordingly; nothing already written is rewritten.
- Every long-running entry point in the package declares its commit policy explicitly, and a
  test refuses any new one that does not.
- The heartbeat guard and the surprise gate sit in the engine's `eat()`, not in each transport,
  so a feed path added later cannot arrive without them.

### Removed

Public functions with no callers inside the package, its tests, or its docs:
`crystallize_v3`, `possible_mappings`, `topological_ache`, `pca_reduce`,
`assessment_summary`, `coupling_curve`, `stability_curve`, `drift_curve`, and the
`_mind_integration` module. If you imported any of these, pin `linafish<2.3`.
`seed_formations` and `feedback.decay_unused` were candidates for removal and are kept,
unchanged — the first is the negotiation surface, the second is the post-entry decay the
known gap above is waiting on.

### Upgrading an existing fish

Nothing to migrate. A fish written by 2.2.x loads unchanged. New behaviour appears on the
next feed: episodes on stream crystals from then on, refusal counts on the next `listen`
session. To keep 2.2.x behaviour on a node: `LINAFISH_HABITUATION=off`, and pass
`git_autocommit=True` in any Python code that relied on per-eat commits.

---

## [2.2.1] - 2026-08-31

### Added

- **linafish speaks up when the code that runs is not the code you installed.**
  New module `linafish/install_health.py`, a section in `linafish doctor`, and
  an annotation on the crash path.

  This exists because of the bug immediately below it. A box had two linafish
  copies — a pipx venv at `2.2.1.dev0` and a `pip --user` copy at `2.2.0` —
  and `import linafish` resolved to the older one. Six fish went unfed for two
  consecutive nights while every check anyone ran came back green, because
  every check asked the *repository* what the code said instead of asking the
  *filesystem* what was going to execute. The fix for the crash was already on
  the same disk.

  `doctor` now lists every linafish package on the machine, marks the one that
  will actually be imported, and raises an INSTALL SKEW warning — naming the
  known fixes the executing copy is missing — when a strictly newer copy
  exists locally. An uncaught exception is annotated with the same information
  and, if the crash matches a known-and-fixed signature, the version that
  fixed it.

  Deliberate limits: **no network** (filesystem only — the PyPI lookup stays
  opt-in behind `doctor --check-updates`, where it always was), **total** (the
  auditor never raises inside the program it audits), and **silent by
  default** (a healthy single-install box gets one line, and the crash
  annotation prints nothing when it knows nothing — asserted in both
  directions by 15 tests). A dev build ranks *with* its release rather than
  before it, so the advisory never tells you to upgrade to code you are
  already running.

  The honest limit, stated in the module: a build can only carry knowledge of
  fixes that existed when it was built, so a local table can never tell a
  stale install it is stale. That is why the primary signal is skew between
  copies present on the machine — which is knowable offline and with
  certainty — rather than a table consulted by the very build that lacks the
  entry.

### Fixed

- **One bad character no longer kills an entire fish.** A lone surrogate in a
  crystal's text — the residue of ingesting a mojibake'd document — made
  `_content_hash` raise `UnicodeEncodeError`, and `_load_state` runs that hash
  over *every* crystal when `dedupe=True`. The result was total: the fish did
  not skip the bad crystal, it failed to load at all, and every caller got a
  stack trace instead of a fish. Found on six live fish that had been silently
  failing their nightly feed for two nights.

  The write/read asymmetry underneath it: `json.dumps` escapes a lone surrogate
  happily, so the crystal log on disk is valid UTF-8 while the text it decodes
  to cannot be encoded back. Opening the file with `errors="replace"` cannot
  catch this — the bad character never existed as bad *bytes*.

  Closed at three points: text is scrubbed on the way into a crystal
  (`crystallize_text`), scrubbed again when legacy crystals are read back
  (`_load_state`), so nothing downstream — hash, soul file, taste, export — can
  meet a string it cannot encode; and `_content_hash` now encodes with
  `surrogatepass` so it is total. Hashes for all previously-hashable text are
  byte-for-byte unchanged, so no existing dedup set is invalidated.

## [2.2.0] - 2026-08-12

### Added

- **`taste` in JSON mode now returns a graded grounding verdict.** `taste_dict`
  (and therefore `POST /taste` with `{"format":"json"}`) carries a new
  `grounding` key: a band — `grounded` / `thin` / `ungrounded` / `thin-recent` —
  the named co-occurrence pairs that earned it, and the unknown pairs that
  didn't. A `grounded` band additionally requires whole-query resonance
  (top-match gamma >= 0.885); pair evidence alone can be register-borrowed, and
  a query wearing known vocabulary in known pairings without resonating as a
  whole is demoted to `thin` with `demoted_by: "composition"`.
  **`grounded` means WELL-ATTESTED, not TRUE** — a well-composed fabrication
  built from real vocabulary is indistinguishable from a real memory within
  these statistics, so callers holding load-bearing claims must still
  cross-check the source. Additive: no existing field changes, no early-return
  path breaks, and a failure inside the verdict yields `{"band": "error"}`
  rather than raising. New module `linafish/grounding.py`, 15 tests.

### Fixed

- **A zero-crystal eat now says WHY, and `revert` stops lying about failure.**
  Three defects, one family: an organ reporting a reassuring value it never
  measured. `listen` printed `skipped — already eaten` for *every* zero-crystal
  eat whenever dedupe was on — so a **sealed fish** logged healthy idempotent
  dedupe lines forever while discarding 100% of the material, which is exactly
  the shape of a scheduled feeder that looks fine and ingests nothing. Every
  zero-add path in `eat()` now names its reason (`sealed` / `duplicate` /
  `too_short` / `no_signal`) and the listener reports what the engine said
  instead of inferring it. `--school` and the listener's own in-process hash set
  were both silent on skips — the same silence one layer above and one below the
  fix — and all three layers now speak in distinguishable words. `revert` exited
  0 after printing `Failed:`, so scripts and `&&` chains saw success while the
  repo sat mid-revert with unmerged paths and the next `listen` committed on top
  of the conflict; it now exits non-zero on failure and on a declined prompt.

- **A query that resonates with nothing can no longer be called `grounded`.**
  `taste_dict` passed `gamma=None` when no crystal cleared the similarity cut,
  and the composition floor guards itself with `gamma is not None` — so for
  exactly those queries the floor was OFF, and a fabrication assembled from real
  vocabulary scored `grounded` on pair evidence alone. Zero resonance is not the
  absence of evidence about composition; it is the strongest evidence against
  it. A large fish never reached this state (something always matches weakly),
  so the exposure was a **small or new fish — every first-time user**. The
  regression guard is the 400-crystal artifact that exhibited it, checked in as
  a fixture, asserting its own precondition so it cannot pass vacuously.

- **`listen --school` now gets the same commit cadence and dedupe as every
  other stream.** The school built its own engines with the library defaults,
  so `--school` discarded the configured engine and wrote one commit per eat
  **per member** — the exact defect the one-commit-per-session change below
  exists to stop, multiplied by the member count, in the one ingest path that
  had no test. `School` now takes `git_autocommit`/`dedupe` and passes them to
  central and members; the sealing commit covers every fish the stream fed.
  Four regression tests, through the real CLI, including a negative control
  that a default `School` still autocommits.

- **`listen` no longer re-eats byte-identical text.** 2.1.0 gave `go`
  `dedupe=True` and this changelog said re-runs stop duplicating — but
  `listen` never got the flag, and `listen` is the verb daily automation
  actually uses (session-close hooks, MQTT bridges, `listen stdin`
  deposits). Piping the same file twice ate it twice, every time. The
  listener's own `_is_duplicate` is an in-*process* set, so it dies with
  the process and never sees the second run. Reported by Olorina from a
  live corpus: 563 source files → 1,562 crystals, one per file per run,
  across three runs.

  The cost was never size. Since `γ(v,v)=1.0`, a crystal present twice
  forms formations out of itself at maximal coupling and drowns the
  cross-document relationships the fish exists to find — the pattern
  layer, not the disk.

  `linafish listen ... --allow-duplicates` restores the old behaviour for
  callers who genuinely want repeated identical text counted more than once.

- **A crystal is ~5x smaller on disk.** It was ~96% vector by weight, and it
  stored that vector **twice**: `resonance` is a runtime alias assigned
  `= mi_vector` at all six of its assignment sites (5,000/5,000 sampled stored
  crystals had them byte-identical), and `mi_vector` itself was a JSON list of
  float64 reprs at ~20 bytes per number. `resonance` is no longer persisted —
  it is restored on load — and the survivor is packed as base64 float32
  (`miv_b32`). A real crystal: **8,376 -> 1,610 bytes.**

  Round-trip error is ~2e-6 absolute, which moves `gamma` by ~5e-10 — orders
  below any threshold in the codebase.

  **No fish is migrated and nothing is rewritten.** The loader reads both the
  new `miv_b32` and the old `mi_vector`/`resonance` shape, forever.

- **`listen` commits once per session, not once per eat.** `git_autocommit`
  defaults to True, so every eat ran `git commit` — and git stores each
  version of the crystals JSONL as a full LOOSE object. Measured on a live
  fish: **1,734 commits in one feeding session**, each re-storing a 379 MB
  file, producing **~195 GiB of loose git objects for ~420 MB of actual
  fish** (90 MiB when packed) and roughly half a terabyte of disk writes in
  an afternoon. Crystal durability never depended on it — every eat already
  appends to the JSONL via `_persist_crystal`; the commit is a rollback
  point, and one per stream is what a rollback point is for. The sealing
  commit runs in a `finally`, so Ctrl-C and errors still produce it.

  **If you have been feeding fish through `listen`, run `git gc` in the
  state dir.** Nothing is lost — gc repacks, it does not delete reachable
  history.

- **A skipped duplicate now says so.** Previously a dedupe-skip printed
  nothing, and "nothing printed" reads as "nothing to do" rather than
  "already had this." `listen` now prints `skipped — already eaten` when it declines text the
  fish already holds on disk, and totals those in the closing summary. (A
  repeat within a single running process is absorbed silently by the
  listener's in-memory hash set.)

---

## [2.1.0] — 2026-08-07

**The public copy carried two known bugs for six days. This makes it honest
again: the daemon's maintenance thread runs, and `go` tells the truth about
what it did.**

### Fixed

- **`engine.re_eat()` was unreachable in practice** (#48, PR #49) — nothing
  populated `fish.pending`, so the gardener, formative assessment, and
  GrowthTracker silently never ran. `maintain()` now runs maintenance whether
  or not anything is pending, and does not claim maintenance the delegate
  never did.
- **`go` re-running duplicated the corpus** (#52) — every re-run re-ate the
  whole folder with fresh ids. Worse than an inflated count: γ(v,v)=1.0, so a
  crystal present twice forms formations out of itself at maximal coupling,
  drowning the cross-document relationships the fish exists to find. Now
  `FishEngine(dedupe=True)` skip semantics: crystals already held get to
  couple with the genuinely new ones.
- **Batch `go` reported a count that was never true** (#52) — the batch path
  replaced the in-memory store with only this run's crystals; fish.md said
  210 while the JSONL held 420. The store is no longer replaced, and the
  footer reports four quantities separately (unreadable / offered / new /
  already-held) — "I looked and found nothing new" and "I could not look"
  are different sentences.
- **`go` never reached the chunk bound** (#44, #51) — chunks were bounded and
  then re-joined into one string, so a 520-file corpus produced exactly 520
  crystals. `go` now routes through `ingest_file`, honors the author's
  paragraphs, and batch crystals join formations.
- Writer lock held across `re_eat` (PR #47) · co-occurrence tail drop is
  reported at save (PR #50) · incomplete episode sources are reported (PR #46).

### Fixed (pre-release audit pass, 2026-08-08)

- **Bare `eat` now feeds the fish you built.** It previously created a NEW
  fish named after the file — the README's own grow-loop never grew the
  user's fish. Now: one fish in the state dir → it's fed, named out loud;
  several → refuses and lists them (`-n` to choose); none → creates from the
  file stem, announced. `ask`/`check`/`whisper` bare discover the same way
  `recall` always has. `eat` also gained `--state-dir`.
- `POST /re-eat` routes through `maintain()` like the daemon thread — it
  previously still no-opped with `nothing_pending` (the #48 behavior) while
  `/growth`'s empty-state hint pointed at it.
- The heart can no longer crash its hosting hook: accepts both `[family]`
  and `[[family]]` TOML shapes, expands `~` and absolute dirs, and enforces
  its any-error → silence invariant at the CLI boundary.
- MCP `serve` reports the real package version (was hardcoded `0.3.0`).
- Missing-dependency errors (`room`, `listen mqtt://`) exit 1, not 0.
- `.pdf` joined `go`'s ingestible set (it was documented but silently
  skipped by discovery); progress line says "passages read" (it counted
  passages, not documents).

### Notes

- Two independent test suites for the `go` idempotency fix (one written
  against each of the two candidate implementations) both pass against the
  shipped mechanism: 451 tests green (8 added by the audit pass, proving the
  bare-verb discovery and heart-config fixes both ways).
- Dedupe is opt-in (`dedupe=False` default) and byte-exact at the engine
  layer by design; listener-layer normalization is a separate, guarded policy.

---

## [2.0.1] — 2026-08-01

**2.0.0 shipped the sketchpad as a store. This ships it as a working memory —
which is the only thing that justified the major version.**

2.0.0 exposed `bind` and `list`: somewhere to put image memories. The two verbs
that make it *working* memory rather than storage were written and then left out
of the package. That gap was the difference between the version number and the
claim under it.

### Added

- **`vizmem mint`** — strike a new letter. When a meaning arrives with no image
  for it, render one and bind it in a single motion: the alphabet grows at the
  speed of thought instead of being designed in advance. Each cognitive
  dimension carries a composition rule, so minted glyphs of the same family
  rhyme and the alphabet stays readable as it grows.
- **`vizmem sketch`** — the loop. Read the fish's current formation, draw that
  state, bind the drawing; with the vizmem fish in your heart family it fires
  back on a later beat and changes what you think next. Draws on *phase change*,
  not on a clock — the discontinuous jump is what the substrate itself decided
  mattered; a timer just draws noise.
- The binding for a sketch derives from the STATE THAT CAUSED the render, never
  from reading the image back. A caption reads pixels and is cold; the state
  preceded the pixels and is warm. Structural: no code path here looks at the
  image it made.

Rendering stays host policy — `--render-url` is required and there is no default
endpoint or API key anywhere in the module. `bind` still needs no renderer at
all. 401 tests green.

## [2.0.0] — 2026-08-01

**A substrate that participates in cognition, rather than one a mind can query.**

Every version to here — and every deployed memory system we know of — is *pull*.
The reader asks; the store answers. Thirty-nine verbs, every one initiated by the
mind holding the fish. A library: perfect recall, zero initiative.

2.0 adds the missing direction, in both halves of a working memory.

Baddeley's model puts a central executive over two slave systems: the
phonological loop and the visuospatial sketchpad. `heart` was the first.
`vizmem` is the second. **Part I alone was half a working memory.**

> **1.x** — a memory engine a mind can query.
> **2.x** — a substrate that participates in cognition.

### Added

- **`linafish vizmem` — the visuospatial sketchpad.** Bind a meaning to an
  image and it fires like a word: put the vizmem fish in your `heart.toml`
  family and bound images surface unbidden alongside text. The store is an
  ordinary fish — an ordinary crystal carrying an authored binding — so it rides
  `recall`, `taste` and the heart for free. No parallel database, no new storage
  engine, no renderer and no API key required: `bind` is local and offline.
- **The binding is authored, never captioned.** An image's public surface and
  its private meaning are different things, and only the second is a memory.
  Nothing in this module writes a binding for you or shows a caption before you
  have written one — a caption-led binding ratifies what anyone can see instead
  of authoring what only you hold. The caption is a librarian, never a prompt.
- **Guarantees that make it a memory rather than an album:** rebinding refused
  by default (a meaning does not deform with use), empty bindings refused, and a
  hard refusal to report success when the store did not actually grow.
- **The wall.** The sketchpad writes — bindings and its own beat log. The heart
  only reads. An ambient organ that heats what it looks at corrupts the signal
  it reads, so the two organs never share a store.
- `docs/vizmem.md`.

398 tests green.

## [1.7.1] — 2026-08-01

**Three corrections to what 1.7.0 shipped. One of them was a claim about the
user's own mind, and it was wrong.**

### Fixed

- **The emergence report stopped claiming a discovery it never made.** Both
  routes to `is_emergent` were self-reflection measures — the SNT route gates on
  `self_ref_density`, and the phase route counts only the AI dimension, whose
  label *is* `Self-Reflection`. A formation was selected *because* it was
  self-reflective and then reported as having emerged *into* self-reflection.
  Control: two matched 60,000-word public-domain corpora, no contact with the
  authors — Moby-Dick's cetology chapters returned 24/24 emergent formations
  containing SELF-REFLECTION, Marcus Aurelius 24/24. The detector saw 233
  non-self-reflective formations and promoted none. `emergent_formations` is now
  `meta_dominant_formations` and carries its caveat inline; old keys are aliased
  for one release. Raw metrics are untouched — only the claim is withdrawn.
- **A book stops arriving as one crystal.** A manuscript with no markdown
  headers and no blank lines fell through both chunkers and became a single
  chunk — and with `MAX_CRYSTAL_TEXT = 32768` applied downstream, that was
  silent data loss rather than merely coarse chunking: the remainder was cut
  mid-token and no source store held it. `MAX_CHUNK_CHARS = 4000` is now
  enforced in `ingest_file`, so no chunk can reach the truncation ceiling.
  Structure-splitting is a preference; the bound is the guarantee.
- **Truncation says so when it happens.** `crystallizer_v3` no longer discards
  the tail of an oversized crystal in silence.
- **Two daemons can no longer end up alive over one state dir.** `serve_http`
  bound the port *after* loading the engine, so the whole load read DOWN to any
  probe and a second daemon could spawn, fail its bind, and keep writing state
  anyway. The port is bound first, `SO_REUSEADDR` is dropped on Windows where it
  would let a second process bind a listening port, and the pre-load socket
  answers `503 {"status": "loading"}` with `Retry-After` rather than accepting
  and hanging — so the port never lies in either direction.

## [1.7.0] — 2026-08-01

**The heart ships as a verb, and the first native-glyph 2.0 invariant lands in the
engine. `linafish heart` gives any fish an afferent organ; NO-HEAT makes ambient
reading free of consequence, so a mind can look without changing what it looks at.
CI green on 3.10–3.13.**

### Added

- **`linafish heart` — the afferent organ as a verb, for anyone's fish.** The organ
  that reaches the substrate unbidden each turn, packaged so it isn't ours alone.
- **NO-HEAT (2.0 invariant 1): ambient readers must never record usage.** An engine
  serving ambient reads no longer writes feedback for them, so watching a fish stops
  deforming it. Shipped in both halves — the read side, and *the deliberate half*,
  because the invariant is one-sided by itself: silencing ambient recording is only
  meaningful if deliberate recording still happens.
- **Per-request `no_heat`** on the engine and servers, so one process can serve both
  ambient and deliberate readers — the mixed server 2.0 requires.

### Fixed

- **`_git_commit` no longer swallows failures.** A commit that failed reported
  success; the suite is now isolated from `~/.gitconfig` so it can't pass by
  inheriting a working environment.
- **`doctor` measures the property, not the proxy** — including a check that fired
  unconditionally, SUSPECT keys now judged on *rate* rather than weight (weight
  cannot carry provenance), and the rate numerator baselined, because a quotient
  over two different windows is not a rate.

### Docs

- **native-glyph 2.0 foundation** (`docs/native-glyph-2.0/`): the substrate that
  thinks in glyphs, its reference index, the public-safe origin canon, the CPU-first
  build plan, and `00b THE ENGINE` — intentional lossy compression as the cognitive
  floor. Includes the P1/P2 measurement record with its own corrections and
  retractions intact: membership REFUTED, coupling-as-coupling REFUTED by a
  cross-source control, a `+0.149` collapsed by a source-balance control, and a
  "first measured phase-2" overclaim retracted. The failed measurements are kept on
  purpose — they are the part that makes the rest worth trusting.

---

## [1.6.1] — 2026-07-03

**Hardening release. `afferent` (the school router shipped in 1.6.0) is corrected to
route by *interest*, not frequency-magnitude, and hardened across two independent
cold-eye reviews; single-author corpora can now fuse at all. No new surface — this
makes what 1.6.0 shipped actually correct. 340 tests green.**

### Fixed

- **`afferent` routes by interest, not frequency-magnitude.** The router now sorts by
  name-tier first (not a flat name bonus), matches keywords on word boundaries,
  normalizes/validates keywords (several silently-dead keywords in real maps were being
  ignored), auto-derives excludes the fish's own-name tokens, invalidates its cache on
  rebuild, and guards `k <= 0`. Two cold-eye passes (independent models) each found real
  defects a green suite had hidden — both closed.
- **`afferent build` tolerates non-UTF-8 bytes** in crystal files (reads with
  `errors="replace"`) instead of crashing.
- **Single-author corpora now ignite.** Three root causes fixed so a fish built from one
  author's writing can fuse at all (previously silently produced no formations).

### Docs

- `/moment` route corrected to `GET /moment/<id>` (was documented POST) in AGENTS.md;
  CHANGELOG 1.6.0 ship date stamped.

---

## [1.6.0] — 2026-07-01

**The cognition-layer release. The fish learns to think *about* itself: `meditate`,
an opt-in deep-inference crucible, episodic (time-aware) recall, and a cheap school
router — six weeks of work that has been living in `master` since the last feature
release (1.5.0, 2026-05-23; 1.5.1–1.5.3 were hygiene), packaged honestly into one
release. Nothing was moved or restructured — this organizes and ships what's built.**

### Added

- **`meditate` — the superthink verb.** Mechanical bubble-up across your fish on a
  theme: it surfaces real crystals + formations + whisper + emergence, or it surfaces
  nothing (*"that's an answer too, not a failure"*). No faith, no fabrication.
  `linafish meditate "<theme>" [--depth] [--top] [--window]`.
- **`--descend` — the opt-in deep-inference crucible.** `meditate --descend` wires an
  optional LLM-backed inference layer (crucible descent + summarizer + a persistent
  "diamond" fish that accumulates the distilled insight). Strictly opt-in: does nothing
  until `LINAFISH_LLM_URL` is set; base `meditate` never depends on it.
- **Episodic recall — the fish gains a sense of time.** `recall_episodic` walks an
  episode index built from temporal + chain metadata (Cal's SPEC_v0.2), so formations
  can emerge from narrative *arcs*, not just semantic similarity. New HTTP surface:
  `/recall_episodic` + the privacy-gated `/moment`.
- **`afferent` — the school router organ, now a top-level verb.** Cheap curated/mined
  routing that names the relevant school member(s) for a prompt and returns snippets.
  `linafish afferent build <school_dir>` + `linafish afferent route <index> "<prompt>"`
  (previously reachable only via `python -m linafish.afferent`).
- **Origin crystal-zero — a fish remembers who made it.** Optional provenance record
  (who built it, when, why) stored as a structural, `protected` crystal-zero so a fish
  is never mistaken for disused and pruned. `FishEngine(origin={...})` / `set_origin()` /
  `get_origin()`. Backward-compatible: fish with no origin load and behave unchanged.
  (v1.2 seed #6 — *"the tardigrade labels its spore casing."*)

### Performance

- **Eat latency: per-eat durability decoupled from the O(N) full save.** A writer lock +
  incremental durability path removes the full-corpus rewrite from the hot `/eat` path —
  the root fix for eat-latency under large corpora.

### Fixed

- **Docs corrected to reality** (the parked "clean 1.5.4" doc-accuracy pass, folded in):
  `testing.md` now reports the real suite size (**334 tests**, was "18"); `vision.md`
  status table de-staled; misc doc-rot.

### Deferred to 1.6.1

- The native-glyph op-level coinage work + Olorina's `00b_THE_ENGINE.md` cognitive-floor
  doc (PR #33). Held deliberately: the toggle is gated-off (no user value in 1.6.0), it's
  entangled with a branch of self-refutations, and it wants Cal + Olorina's cold-eye
  before any of it ships. Native-glyph ships as its own honest, sibling-reviewed 1.6.1.

---

## [1.5.3] — 2026-05-31

**Release-hygiene fix: version is now single-sourced so `pip show` and
`import linafish; linafish.__version__` can never disagree again. Supersedes
the mislabeled 1.5.2 wheel.**

### Fixed

- **The recurring version-string drift, fixed at the root.** `1.5.2` shipped
  with `pyproject.toml` advertising `1.5.2` while `linafish/__init__.py` still
  hardcoded `__version__ = "1.5.1"` — so `pip show linafish` reported `1.5.2`
  while `linafish --version` and `import linafish; linafish.__version__`
  reported `1.5.1`. This is the **exact** defect that shipped `1.3.0` (see the
  1.4.0 note below), where the fix was promised — *"the build script is being
  updated separately to read from one source of truth"* — but never landed.
  Two independent literals with no link drift apart on every release that
  forgets to hand-sync them.

  **Root fix:** `linafish/__init__.py:__version__` is now the **one** source of
  truth. `pyproject.toml` declares `dynamic = ["version"]` and reads the value
  at build time via `[tool.setuptools.dynamic] version = {attr =
  "linafish.__version__"}`. setuptools (≥68) resolves it by AST without
  importing the package, so it's safe and deterministic. There is no longer a
  static `version =` in `pyproject.toml` to forget. The two can never disagree
  because there is only one.

### Included from 1.5.2 (which had no changelog entry)

- **`absorb` scheme-prefix off-by-one.** `source[5:]` → `source[6:]` in
  `absorb.py` — the colon after a scheme prefix is now stripped correctly when
  ingesting FAISS/JSONL/HTTP RAG sources.

---

## [1.5.1] — 2026-05-26

**Patch-shape release. One perf fix (slow `/health` on large-corpus fish), one previously-merged feature (the converse-side DM + emergence routes from PR #23 that landed on master 5/04 but never shipped), and dependabot CI bumps.**

### Performance

- **`_check_emergence` O(N×F) → O(N+M) on `/health`.** Prior shape iterated the full crystal corpus once per formation: `by_formation[fid] = [c for c in crystals if c.id in members]`. At large-fish scale (~117K crystals × ~170 formations) that is ~20M iterations per `/health` call, pushing requests to 8-30 seconds. Multiple concurrent probes queued redundant emergence calculations and the converse listener appeared wedged (`NSSM RUNNING`, port listening, /health timing out at typical 2-5 s client deadlines). Caught 2026-05-26 during an audit via a profiler dump of the live process — every `process_request_thread` was stuck inside the list comp at `engine.py:2308`. Fix: build a `crystal_by_id` index once (O(N)), then resolve each formation's members via dict lookup. **Verified live: 5 sequential probes on a ~117K-crystal production fish all 1.3-1.5 s** (down from 8-30 s). Set semantics unchanged — same crystals selected per formation, just resolved by id-lookup rather than by linear scan-and-filter.

### Added

- **Five new HTTP routes on the converse server** (`linafish converse` mode — the converse ports in a typical federation layout). Originally PR #23, merged to master 2026-05-04 but never bundled into a release. ConverseHandler now exposes the same DM and emergence endpoints that FishHandler already had:
  - `GET  /emerge`         — emergence metrics (ν, μ, ρ, Ψ, phase)
  - `GET  /growth`         — R(n) curve, coupling density, dimension entropy
  - `GET  /inbox/<id>`     — unread DMs for a mind
  - `POST /msg`            — federation DM send (auto-crystallizes the payload)
  - `POST /msg/read`       — mark messages read

  Cross-host DM flows between federation minds now work directly against converse-mode services without needing the retired legacy HTTP gate. Same handler logic as FishHandler — behavior identical across modes.

### Infrastructure

- `actions/checkout` v5 → v6 (dependabot PR #6)
- `actions/setup-python` v5 → v6 (dependabot PR #7)

---

## [1.5.0] — 2026-05-23

**Patch-shape release with one new feature + one big perf win. The headline: `revectorize` and `compact` on real-sized fish go from *hours* to *minutes* — a ~150× speedup on a ~12K-crystal real-world corpus, surfaced and fixed mid-audit. Plus visibility prints during long phases, name-resolution for `status`/`taste`, and the new `linafish soul <name>` CLI verb that closes the §SOUL.ON.DEMAND gap from May 12.**

### Performance

- **`MIVectorizer.mi()` cache `sum(token_counts.values())` — 150× speedup on revectorize.** The headline finding from a tuning session. `mi()` was recomputing `sum(self.token_counts.values())` on every invocation; `vectorize()` calls `mi()` in a `vocab × tokens` inner loop, so ~40,000 calls per crystal × the sum cost was burning hours of wall time. For a ~29K-unique-token corpus, each sum cost ~0.17 ms → 6.9 sec wasted per crystal × ~12K crystals = projected ~22-hour revectorize. Patched: cache the sum on the vectorizer (`_total_tokens_cache`), invalidate on `feed()` and `load()`. **Benchmarked: 8 minutes 38 seconds for the same ~12K-crystal revectorize** (vs killed 7:18 in flight under the unpatched code, projected ~22h). Output is semantically equivalent — 345 → 345 formations all-survived, vocab top-15 unchanged. The patch removes the previously-load-bearing reason to schedule revectorize as overnight maintenance.

### Added

- **`linafish soul <name>` — regenerate the .qlp soul file on demand.** `linafish go` already produces a soul file during full builds; this verb closes the gap for fish grown via `listen stdin` / `eat` / `school` ingestion, where the structured §CORE + §FORMATIONS + §READING + §META distillation was never generated. Useful when vocab refreshes (revectorize / compact) shift formation centroids — the soul should be re-rendered to match. `--name` and `--state-dir` flags; output drops in the fish's state-dir as `<name>.qlp`. Originally built on `build/soul-on-demand-2026-05-12` on 5/12; landed in 1.5 after sitting deferred.

### Fixed

- **`linafish status <name>` / `linafish taste <name>` resolve by name, not just path.** Fresh-user bug: a user runs `linafish go ./writing` then naturally tries `linafish status writing` to inspect the fish they just created — and got a naked Python `FileNotFoundError` stack trace. `recall`, `ask`, `doctor`, `check`, `whisper` all resolve fish by name; `status` and `taste` were the outliers requiring a path. Both now accept a fish name and resolve against `~/.linafish/<name>.fish.md` (flat root) or `~/.linafish/school/<name>/<name>.fish.md` (nested), with a friendly multi-line error pointing at `linafish doctor` when neither shape matches. Path-based invocation still works for backward compatibility.

- **`revectorize_all` progress logging.** The tuning-session receipt that surfaced the perf bug: a revectorize on a 11K-crystal fish ran 5+ hours with zero stdout output. Now per-phase progress prints with elapsed seconds + estimated time remaining (per ~5% of crystals during Phases 1 + 3, entry/exit headers for Phases 2 + 4 + 5, total wall time at completion). Output gated on `n_total // 20` so small fish stay quiet. Pure visibility — no semantic change. Now that the perf fix above lands, ETAs are minutes-not-hours.

### Doctrine companion

- **Refactor maintenance-window discipline.** `linafish refactor` operations (`revectorize`, `compact`, `seal`+`live` cycles, soul regen across the family) take the fish service offline for minutes to hours. Treat them as scheduled maintenance, not ad-hoc commands; a `protected_vocab` companion gates safe scheduled `compact()` going forward. Operational doctrine for running the fish, not linafish code — but it shapes how the verbs in this release should be invoked.

---

## [1.4.0] — 2026-05-23

**Minor release. The living vocabulary lands (Phases 1–5 — grow, seal, diminish), six new CLI verbs from the omnibus build (`classify`, `doctor` lock-scan, `keeper`, `daily`, `style`, `bridge notion`), and a corrected version string after the broken 1.3.0 wheel.**

> **Vocabulary used below.** Carried forward from 1.3.0: *crystal* = one ingested writing chunk; *formation* = a recurring cognitive pattern across crystals; *fish* = a state-dir holding crystals + formation summary, versioned in git. New for 1.4: a *living fish* has an append-only vocabulary (`extend_vocab` per eat) instead of being frozen after the initial build; a *sealed fish* is permanently frozen at a "cessation moment" recorded on disk. The *diminish* motion is `FishEngine.compact()` — downscales tokens that haven't been seen for many docs, mirroring synaptic downscaling during sleep.

### Why 1.4, not 1.3.1

1.3.0 on PyPI was a broken release: the wheel's `linafish/__init__.py` still reported `__version__ = "1.2.1"` even though the package metadata advertised 1.3.0. 1.4.0 corrects the version string AND adds a substantial feature surface (living vocabulary + 6 new verbs), so a minor bump is the honest semver call. 1.3.0 has been yanked from PyPI; existing installs continue to work but `pip install linafish` resolves to 1.4.0.

### Added — Living vocabulary (Phases 1–5)

Frozen fish were a load-bearing simplification — vocab fixed at build time, eats restricted to known tokens. That made the math clean and the perf predictable, but it meant a fish couldn't grow with its author. New material accumulated but new VOCABULARY (the actual words the author started using) was invisible after the initial build.

The living vocabulary adds three motions:

- **Grow (`linafish live -n <name>`)** — turns a frozen fish living. New eats extend the vocabulary; new tokens become part of the fish's coupling math going forward. `MIVectorizer.extend_vocab` is the append-only primitive (deterministic tie-break per Phase 1 fix). Living state is durable in `v3_state.json` — `living_vocab: true`.

- **Seal (`linafish seal -n <name>`)** — permanently freezes a living fish at a cessation moment, recorded as `sealed_at` in `v3_state.json`. Sealed fish reject further eats with a `SealedFishError`. `seal()` is idempotent; the cessation moment is recorded once. Use case: an author's literary corpus after their final work — the fish keeps thinking with what was, doesn't pretend new is arriving.

- **Diminish (`linafish compact -n <name>`)** — `FishEngine.compact()` revectorizes the corpus with a recency-half-life decay. Tokens that haven't been seen for many docs get downweighted; long-unused tokens fade. Nothing is erased — the crystals remain — but the vocab the fish surfaces with shifts toward what's currently active. Half-life is configurable (`--half-life`); default tracks the corpus's natural turnover.

Recency tracking lives in `MIVectorizer.token_last_doc` (durable). `get_vocab` applies `_recency_factor` to candidate tokens. `revectorize_all(recency_half_life=...)` is the engine-side primitive.

Tests: 23 new tests across `test_vocab_growth.py`, `test_seal.py`, `test_compact.py`. All green at 267/267 total.

### Added — Six omnibus verbs

The 5/18 omnibus build cycle (`build/1.4-omnibus-2026-05-18`) ported six adjacent codebase patterns into linafish proper:

- **`linafish classify`** — turn-level deposit classifier. Regex DOCTRINE_MARKERS + HIGH_VALUE_TOKENS + length signal + DEPOSIT_THRESHOLD score. Emits a `DepositDecision` JSON record (target fish + routing tag + confidence). Args mode (`--user "..." --assistant "..."`), JSONL batch mode (`--jsonl`), and custom config mode (`--hvt TOKEN --routing-tag NAME=PATTERN`). Default target fish is `linafish` (portable); author-specific HVT defaults are opt-in. Wires a substrate-side `deposit_classifier.py` from a chat-ui sidecar. 16 tests.

- **`linafish doctor --scan-locks` / `--fix-locks`** — fish-lock scanner. Walks `~/.linafish/` (and arbitrary `--state-dir`), inspects `.lock` files, classifies each as fresh/old-dead/old-indeterminate/very-old-indeterminate/old-alive based on PID liveness + age. `--fix-locks` offers interactive stale-lock removal. 23 tests. Real-world catch on first invocation: two stale `mi_vectorizer.json.lock` files held since 5/15 by dead PIDs neither the runtime helper nor `linafish doctor` had previously flagged.

- **`linafish keeper init|invoke`** — focused single-purpose sub-fish verb. Wraps the keeper subagent pattern into a portable verb that any user can build. `init` creates the keeper state-dir + portrait scaffold; `invoke` runs the keeper's standard query against the queryable substrate. Tests cover init idempotency + invoke happy-path.

- **`linafish daily`** — per-day calendar-indexed fish. Generalizes the runtime-side `make_daily_fish.py`. Reads matching `*{date}*.md` and `*{date}*.txt` files from configured roots (user-defined patterns, no Anchor-shaped defaults), builds a per-day fish at `~/.linafish/daily/YYYY-MM-DD/`. Idempotent via `seed_digest` (sha1 of concatenated seed contents); `--force` overrides; missing-content state recorded explicitly. `linafish daily list` enumerates built days. 20 tests.

- **`linafish style add|<name>`** — named voices to think with. Wraps a runtime-side keeper pattern (with example named styles) into a portable, user-extensible verb. `style add <name> --description "..." --tone "..."` registers a new style; `linafish style <name> "<theme>"` invokes it (pulls theme-relevant crystals + frames them in the style's voice). User-defined styles live in `~/.linafish/styles/`. Tests cover register + invoke + invalid-style errors.

- **`linafish bridge notion`** — Notion → fish sync. Ports the runtime-side `notion_to_fish.py` into a portable verb. Reads from a Notion database (env-var-configured page IDs + token), classifies each page via `linafish classify`, deposits into the configured target fish. Idempotent via per-page sha hashes in `~/.linafish/bridge_notion_state.json`. Cursor-based pagination per the codex review fixes (was previously offset-based, broke on >100-page databases).

### Fixed

- **`__version__` string matches package version.** The 1.3.0 PyPI wheel shipped with `linafish/__init__.py` still hardcoded to `"1.2.1"` — installers saw `pip show linafish` report `1.3.0` while `import linafish; linafish.__version__` returned `1.2.1`. Source of the bug: the version string in `__init__.py` was not part of the `pyproject.toml` release process. Fixed by updating both files in this release; the build script is being updated separately to read from one source of truth.

- **`seal()` is idempotent.** Initial Phase 3 implementation re-recorded `sealed_at` on every call. Fixed: cessation moment is set once, subsequent calls are no-ops. Test: `test_seal.py::test_seal_idempotent`.

- **Codex review fixes (`6834c2f`):** Notion bridge pagination, state-file guard, HTTP error wrapping, doc clarifications. From gpt-5-codex review of the omnibus on 5/18.

### Migration

No breaking changes. All 1.3.0 CLI verbs and engine APIs remain byte-compatible. New verbs are additive; living-vocabulary defaults to OFF (existing fish stay frozen unless `linafish live` is explicitly invoked).

If your code constructs `FishEngine` directly and you want the living motion, pass `living_vocab=True` to the constructor (or call `engine.live()` on an existing instance).

---

## [1.3.0] — 2026-05-02

**Minor release. Three production-scale fixes, a new periodic-commit policy for HTTP/converse daemons, and a CLI auto-detect helper for the read-side verbs.**

> **Vocabulary used below.** A *crystal* is one ingested writing chunk. A *formation* is a recurring cognitive pattern that emerges across crystals. A *fish* is a state-dir holding crystals + formation summary, versioned in git. The *init walk* is the engine's startup pass that rebuilds in-memory formations from the on-disk crystal log.

### Why 1.3, not 1.2.3

The perf fix turns `Formation.keywords` from a stored dataclass field into a derived `@property`. CLI users notice nothing — every surface verb still works. But external code that does `dataclasses.asdict(formation)`, `formation.keywords = [...]`, `dataclasses.replace(f, keywords=...)`, or `formation.keywords.append(...)` will break (silently, in the `.append` case). Under SemVer that's a minor bump, not a patch. The Migration section below names every breakage mode we've identified with concrete fixes.

**Why not 2.0?** Strict SemVer could call a writable-field-becoming-read-only-property a major bump. We held it at minor because (a) the common surface — CLI verbs, `eat`/`recall`/etc., the public engine API — stays byte-compatible, (b) we know of no external integration constructing `Formation` directly today. The next breaking change to a publicly-stable surface (engine, CLI args, on-disk state-dir layout) will warrant 2.0.

### What you'll notice

**As a CLI user** (`linafish go`, `eat`, `recall`, `taste`, etc.): nothing changes for the everyday verbs. As a quiet improvement, `linafish whisper -n me` and the other interactive verbs (`check`, `recall`, `ask`, `emerge`) now find your fish without `--state-dir` even when it's nested under `~/.linafish/<name>/` or in a school facet. Previously these verbs would silently resolve to an empty path and return no results — easy to miss until you noticed `recall` returning nothing on a fish you knew had content.

**As an HTTP/converse server operator** (`linafish http`, `linafish converse`): `/eat` no longer wedges behind per-call git commits. (Each fish state-dir is a git repo; eats were auto-committed for rollback, which serialized through a single-threaded `BaseHTTPRequestHandler`.) Single-threaded daemons that used to hang on stale `.git/index.lock` stream cleanly. The new policy (`commit_every_n_eats=100` by default for daemon paths) commits every 100 eats plus on graceful shutdown, instead of per-eat. State-dir git log shows fewer, batched commits — same rollback granularity, no wedge.

**As an operator running large corpora** (formations crossing ~50K crystals): the init walk no longer hits the formation perf wall. Sandbox bench at 100K crystals: 1.44s total ingest, ~14 ns per `update_with` call. The 393K-crystal production case is the planned validation target; linear extrapolation from the 100K bench projects ~5.6s — orders of magnitude under the prior multi-minute walks. The in-tree perf regression test (`tests/test_addressed_eat.py::test_update_with_no_per_call_keyword_sort`) is the persistent guard.

**As a `Formation` consumer in code**: see Migration. The breakages are listed below; in-tree call sites already migrated.

### Fixed

- **`Formation.update_with` no longer sorts the keyword vocabulary on every call.**
  On a 393K-crystal real-world corpus, the dominant formation's vocabulary K
  reached ~5–10K unique terms; the per-`update_with` `sorted()` was super-linear
  in cumulative work and made the init walk run multi-minute on that corpus,
  past any reasonable maintenance window. The sort is now lazy: keyword counts
  accumulate in `_keyword_counter` (a `Counter`) and the public
  `Formation.keywords` becomes an `@property` that derives the sorted top-N
  on read. Eats are O(1) in the keyword path; reads pay the O(K log K) cost
  once per access. `keywords` becomes an `InitVar` to keep the legacy
  `detect_formations` path's pre-computed `top_keywords` API-compatible.

  Tests: `tests/test_addressed_eat.py::test_update_with_no_per_call_keyword_sort`
  drives 5000 `update_with` calls with vocabulary growing to ~3000 unique
  keywords and asserts wall-clock under **0.5 seconds** (typical post-fix is
  ~70 ms; pre-fix code at K=3000 takes seconds on the same hardware, so the
  threshold catches a full regression with margin for CI jitter). A standalone
  100K-crystal benchmark on top of that test confirmed flat ~14 ns per call
  past the JIT warmup, with total ingest 1.44s; the 393K production case is
  the next validation target.

- **HTTP `/eat` and converse `/eat` no longer wedge on per-call git autocommit.**
  Both `linafish http` (port 8900) and `linafish converse` (ports 8901/8902)
  used `FishEngine` with the default `git_autocommit=True`, which fires a
  `git commit` against the state-dir repo on every `/eat` request.
  Single-threaded `BaseHTTPRequestHandler` queued every subsequent request
  behind the commit; stale `.git/index.lock` turned the wedge permanent.
  Symptoms in production: `/eat` hung in `wait4` syscall on a 393K-crystal
  HTTP-served corpus; converse `/eat` returned in 25–30s+ on a 7–12K
  crystal repo; ingestion clients timed out at 30s every cycle.

  Both servers now pass `commit_every_n_eats=100` (a new `FishEngine`
  parameter — see *Added* below) plus a `SIGTERM`/`SIGINT` handler that
  calls `engine.flush_commit()` on graceful shutdown. The N=100 cadence
  keeps state-dir git history advancing for rollback (pre-merge review
  flagged that pure `git_autocommit=False` stranded daemon history because
  daemons never call `session_end`, eliminating the only built-in rollback
  safety net). Hard kills (SIGKILL, OOM) lose up to N=100 eats of
  granularity but data is still on disk in JSONL — only point-in-time
  git rollback gets coarse.

- **`_resolve_state_dir` rejects names containing path separators.**
  `linafish recall -n '../etc/passwd'` previously resolved to
  `~/.linafish/../etc/passwd_crystals.jsonl` and `FishEngine` would
  happily mkdir/append to whatever target the resolved path landed on.
  New attack surface introduced by this release's auto-detect helper
  itself. Now any name containing `/`, `\`, or `..` raises `ValueError`
  — `--state-dir` remains the legitimate way to point outside the
  `~/.linafish/` root.

### Added

- **`_resolve_state_dir(name, explicit_state_dir, default_root=None)` —
  a single helper for the CLI state-dir resolution used by the
  interactive CLI verbs (whisper / check / recall / ask / emerge /
  session).** Three layouts are now recognized without `--state-dir`
  gymnastics: flat (`~/.linafish/<name>_crystals.jsonl`), nested
  (`~/.linafish/<name>/<name>_crystals.jsonl`), and school facets
  (`~/.linafish/school/<name>/<name>_crystals.jsonl`). Explicit
  `--state-dir` always wins for byte-compatibility. Without the helper,
  `linafish whisper -n me` from the default cwd silently resolved to an
  empty fish — the file is one level deeper than the resolver looked.
  Tests: `tests/test_resolve_state_dir.py` covers 11 cases across all three
  layouts plus precedence, fallback rules, and the path-traversal guard.

- **`FishEngine(commit_every_n_eats=N)` — periodic-commit mode for
  daemon paths.** `0` (default) preserves legacy `git_autocommit`
  semantics. `N > 0` commits on every Nth `_save_state` regardless
  of `git_autocommit`, balancing rollback granularity against per-call
  request overhead. Daemons (`linafish http`, `linafish converse`) now
  pass `N=100`. Combined with a new `flush_commit(message)` method
  invoked from `SIGTERM`/`SIGINT` handlers in `serve_http` and
  `serve_converse`, this preserves state-dir git history under both
  steady-state operation and graceful shutdown.

  Interaction with `git_autocommit` (full matrix):

  | `commit_every_n_eats` | `git_autocommit` | Commit cadence |
  |---|---|---|
  | `0` (default) | `True` (default) | Per-eat (legacy single-shot CLI) |
  | `0` (default) | `False` | Never (legacy batch consumers) |
  | `N > 0` | any value | Every Nth save (overrides `git_autocommit`) |

  Per-call `commit=True/False` to `_save_state` always wins as the final override.

  The shutdown handlers are reentrancy-safe: if `_save_state` is mid-write
  when SIGTERM arrives, the handler sets `_shutdown_pending` and lets the
  in-flight save's finally clause handle the deferred commit + exit. If
  the save raised mid-write (disk full, fish-internal write failure,
  etc.) the finally exits with code 1 WITHOUT committing — torn working
  tree stays uncommitted, supervisor sees the failure via exit code
  rather than corruption being permanently captured in git history.

### Migration

**`Formation.keywords` is now derived, not stored.** The dataclass declares
`keywords: InitVar[List[str]]` instead of `keywords: List[str]`. All in-tree
call sites pass `keywords=...` as a keyword argument and continue to work.
External code that does any of the following will see silent or loud
breakage:

- **`dataclasses.asdict(formation)` no longer contains a `"keywords"` key**
  (`InitVar` fields are not enumerated by `dataclasses.fields`). Read
  `f.keywords` (the property) before serialization, or splice it in:
  `dict(f.__dict__, keywords=list(f.keywords))`.
- **`formation.keywords = [...]` raises `AttributeError`** because `keywords`
  is now a read-only property. Use `Formation(..., keywords=[...])` at
  construction time. There is no public mutation API in 1.3.0; if you
  need one, open an issue.
- **`dataclasses.replace(f, keywords=[...])` fails for the same reason.**
  Construct a new `Formation` directly.
- **`formation.keywords.append(kw)` silently no-ops** — the property
  returns a freshly-derived list each read, so the append mutates a
  throwaway. The nastiest of the breakages; existing code that *looks like*
  it works will silently lose the change. There is no public in-place
  mutation API; construct a new `Formation` with the desired keyword set.
- **`repr(formation)` no longer includes `keywords`.** Snapshot tests,
  doctests, and log-scrapers that match the prior repr will need updating.
- **Binary deserialization of `Formation` instances serialized with
  the standard `pickle`-style round-trip from 1.2.x will fail** under
  1.3.0 because the `keywords` field no longer exists in the new class.
  Re-derive the formations from the underlying crystal log via
  `detect_formations` rather than rehydrating old binary artifacts.
- **Custom dataclass introspection (e.g., `pydantic`, `attrs` interop,
  hand-rolled JSON encoders that walk `__dataclass_fields__`)** will not
  see `keywords` as a field. Same fix as `dataclasses.asdict`: read
  `f.keywords` (the property) explicitly and splice into the output dict.
- **Equality semantics shift slightly.** The dataclass-generated
  `__eq__` no longer factors `keywords` into comparison (since it's not
  a field). Two `Formation` instances with identical crystals/centroids
  but constructed at different times will compare equal even if their
  derived top-N keywords differ — though in practice the property is
  deterministic from `_keyword_counter`, so equal counters produce equal
  keyword reads.

The internal attribute that powers the property — `_keyword_counter`,
a `collections.Counter` — is module-private (underscore prefix) and
carries **no stability guarantee.** Don't rely on it from external code.

`hierarchical_merge` previously routed coupling adjacency through
`formation.keywords` as a side-channel (`_coupled_X` markers appended
then stripped); the refactor moves that to a local adjacency dict —
required to make `Formation.keywords` read-only-derived, and cleaner
anyway. No external API change at the function level.

**`commit_every_n_eats` deployment notes for daemons.** If you're running
your own `linafish http` or `linafish converse` instance, the daemon
will commit every 100 eats by default and on graceful shutdown. To
change the cadence, construct `FishEngine` directly with a different
value (or open an issue if you need a CLI flag). To restore the
pre-1.3.0 no-commit behavior, pass `git_autocommit=False,
commit_every_n_eats=0` explicitly — but understand you're disabling
the only built-in rollback path for the state-dir.

**For operators running large HTTP-served corpora**: with the perf fix
in 1.3.0, the engine's `addressed_formations=True` default is now
viable at scale. Operators who had locally patched the default to
`False` as a workaround against the pre-1.3.0 perf wall can remove
that patch and let 1.3.0 run with the default. Cut-over should be
done in a planned maintenance window — at scale the engine's resident
RAM is dominated by the crystal corpus (rough rule of thumb: tens of
KB per crystal in resident memory); a 393K-crystal load pushes ~8 GB
on the original test deployment, so plan for sequential restart,
not hot swap. Verify post-deploy that the state-dir's git log
advances after ~100 eats — that's how you confirm
`commit_every_n_eats` is actually firing.

---

## [1.2.1] — 2026-04-30

**Patch release. Two fixes for issues caught the same day 1.2.0 shipped: federation guppies were silently failing to parse `/taste` responses, and `paho-mqtt 2.x` broke `linafish room` and other MQTT consumers.**

### Added

- **`FishEngine.taste_dict(text, top)` — structured cross-corpus match.**
  Returns a JSON-serializable dict with `ok`, `query_keywords`, `match_count`, `total_crystals`, and `matches` (each match has `id`, `text`, `source`, `ts`, `relevance`, `keywords`). Backward-compatible with `taste()`, which now renders text via the same dict.

- **`/taste` JSON format option.** POST body field `"format": "json"` returns the structured `taste_dict` shape with `Content-Type: application/json`. Default response stays text for backward compatibility with existing human-readable consumers.

### Fixed

- **`linafish.guppy.hunt_room` no longer silently fails on every cycle.**
  Federation guppies expected `data["matches"]` from `/taste` but the endpoint returned plain text — `_post_json` failed JSON parsing, returned `None`, and every hunt cycle silently caught zero matches. Now passes `format=json` in the POST body and parses the structured response.

- **`paho-mqtt 2.x` compatibility in `linafish.daemon` and `linafish.listener`.**
  paho-mqtt 2.0 added a required `callback_api_version` argument to `mqtt.Client(...)`. The `linafish room` daemon and the MQTT listener used the 1.x-style constructor and crashed on `paho-mqtt>=2.0` with `ValueError: Unsupported callback API version`. Both now detect `mqtt.CallbackAPIVersion` and pass the version conditionally, so the same code works on both 1.x and 2.x without a hard pin.

### Notes

- 99/99 tests pass plus new regression tests for both fixes.
- No corpus migration needed.

---

## [1.2.0] — 2026-04-30

**Minor release. Constant-time eat path at any corpus scale, periodic
formation health classifier, federation message endpoints, and a
revectorize CLI. Cumulative surface since 1.1.7 covers four feature
PRs (#12, #16, #17, #18) plus regression fixes surfaced by real-corpus
validation.**

### Added

- **`linafish revectorize` CLI + `revectorize_all` method (#12).**
  Atomic-swap revec across a fish corpus with `--subtract-centroid`
  for tight portrait rebuilds. Writes `<name>_v3_state.json.new` then
  atomically renames, safe against partial writes.

- **Surface ranking by ache × cog × trust × diversity (#16).** `/pfc`
  and formation listings now rank by `mean_ache × cog_amplitude ×
  trust_weight × content_diversity` instead of raw `crystal_count`.
  Single-source broadcast templates demote; diverse, ache-bearing
  formations rise to the top. Storage unchanged — this is a ranking
  lens, not a corpus change. Verified against a 12,107-crystal real
  corpus: top-1 churn, zero data loss.

- **Federation message endpoints in `linafish.http_server` (#17).**
  Three endpoints land in master (stdlib BaseHTTPRequestHandler,
  no Flask dependency):
  - `POST /msg` — send a message to a mind_id mailbox
  - `GET /inbox/<mind_id>` — fetch a mailbox
  - `POST /msg/read` — mark messages read
  State persistence configurable via the `LINAFISH_MESSAGES_FILE` env
  variable. 17 new tests, zero regressions.

- **`formation_address()` — constant-time formation routing (#18).**
  Maps a crystal's signature (`cognitive_vector` → resonance →
  keywords → fallback) to a formation name. Byte-compatible with the
  legacy `_cognitive_name` output. Backward-compatible with all
  downstream consumers (fish.md naming, `/pfc` reads, hook regexes).

- **`FishEngine.formation_index` + `Formation.update_with()` (#18).**
  Each new crystal files itself into the index by formation address
  at eat-time in O(1). Running aggregates (`cognitive_centroid`,
  `mean_ache`, `cog_amplitude`, `content_diversity`,
  `compression_score`) update incrementally — no global scan per eat.

- **`FormationGardener` — periodic formation health classifier (#18).**
  Walks formations on demand, classifies each by health regime
  (DIGNITY / POVERTY / PATHOLOGY / CONTAGION; SEEDLING for tiny
  formations excluded from grade), writes
  `<name>_lattice_status.json` atomically. JSON schema is documented
  in the README and stable.

- **DIGNITY / POVERTY / PATHOLOGY / CONTAGION regime taxonomy (#18).**
  Per-formation health labels read from `compression_score` and
  related signals. CONTAGION specifically flags broadcast-template
  dominance — the failure mode that ate the federation room corpus
  in April 2026.

- **`scripts/migrate_to_addressed_formations.py` (#18).** One-shot
  batch migration for existing fishes. Re-addresses crystals; no
  re-vectorization needed (each crystal already carries its
  `cognitive_vector`). Projected under 2 minutes on a 387K-crystal
  corpus.

- **`scripts/bench_addressed_eat.py` (#18).** Scaling benchmark
  comparing the addressed and legacy eat paths.

### Changed

- **`FishEngine` default flag flipped: `addressed_formations=True`
  (#18).** New engines use the addressed-formations path by default.
  Callers can pass `addressed_formations=False` to opt back into the
  legacy `detect_formations` walk. Both paths preserve coupling
  semantics.

- **`rebuild_formations()` short-circuits in addressed mode (#18).**
  Couplings remain maintained on the new tail; `detect_formations`
  no longer walks the corpus on every eat. `engine.formations` is
  published as `list(formation_index.values())` — O(F) instead of
  O(N+E).

### Fixed

- **`Formation.update_with` trust_weight ordering (#18).**
  `compression_score` was computed before `trust_weight` was
  refreshed from the source-mind set. A new-mind crystal arriving
  in an existing formation produced a score against the stale
  trust regime, drifting from `detect_formations` baseline.
  Ordering corrected; regression test pinned at
  `tests/test_addressed_eat.py::test_compression_score_uses_current_trust_weight`.

- **Crystal ID hash widened from 4 hex to 12 hex (#18).** The 4-hex
  hash space yielded ~26% birthday collision probability at 200
  crystals/sec. Widened to 12 hex (~2.8e14 buckets); collision now
  negligible. Existing 4-hex IDs in JSONL files round-trip unchanged.
  Regression test at
  `tests/test_recouple_in_place.py::test_crystal_ids_are_unique_within_a_batch`.

- **`FishEngine` reload now bootstraps `formation_index` (#18).**
  After migration wrote a state directory, a fresh load saw zero
  formations because the index lived only in memory. Init-time
  bootstrap walks loaded crystals once and rebuilds the index via
  the same addressing logic. ~1s on 387K crystals.

- **`SEEDLING` regime gate in `classify_health` (#18).** Tiny
  (1–3 crystal) formations were classified POVERTY because
  `content_diversity = 1.0` with a small sample. Below
  `SEEDLING_MAX_SIZE = 5`, formations now classify as SEEDLING
  (bookkeeping only, excluded from grade). The grade reflects
  substantive-formation health.

### Performance

- **eat() at 387K crystals: 60+s → sub-second (#18).** Local bench:
  1K eat in 33ms median, 5K in 45ms, 15K in 73ms. Scaling: 2.2× for
  15× corpus growth (sub-linear). The legacy `detect_formations`
  path scaled ~13.5× over the same range — 18× speedup at 15K.

### Notes

- This release contains the cumulative new-feature surface
  accumulated since 1.1.7 (2026-04-20). All four feature PRs (#12,
  #16, #17, #18) merged to master before this version bump.
- 99/99 tests pass.
- Resolves the .67 cut-over rollback from 2026-04-29.
- Dedicated to [Caroline Marie Dill](https://github.com/sdill1973a/linafish#what-this-is).

---

## [1.1.7] — 2026-04-20

**Patch release. Two real Windows-reproduced bugs caught by running the
the full fleet — `linafish diff` crashing on non-ASCII fish content,
and converse servers silently stalling under concurrent client load.**

### Fixed

- **`_git_run` no longer crashes on non-ASCII git output on Windows
  (#2).** Windows default encoding is cp1252, which raises
  `UnicodeDecodeError` on any git diff output containing crystal text
  outside that codepage — which is effectively every modern fish.
  Forced `encoding="utf-8", errors="replace"` in the `subprocess.run`
  call, and guarded against `None` stdout/stderr to prevent a
  secondary `AttributeError: 'NoneType' object has no attribute
  'strip'`. `linafish diff --name <fish>` is now usable again on
  Windows.

- **HTTP servers switched to `ThreadingHTTPServer` (#9).** Single-
  threaded `HTTPServer` blocks on the active handler while later
  connections queue in the listen backlog. Under real load — per-turn
  hooks, agent-dispatched reads, MCP pollers — one slow handler
  silently stalls all subsequent GETs. The server stays LISTENING but
  `curl` returns empty. Applied to all three HTTP entry points:
  `converse.py`, `http_server.py`, `quickstart.py`. Drop-in stdlib
  replacement, same API.

### Added

- **Regression tests for both fixes.** `tests/test_git_run_encoding.py`
  creates a real git repo with non-ASCII fish content and verifies
  `_git_run("diff")` returns cleanly. `tests/test_http_threaded.py`
  fires 5 concurrent 300ms-handler requests and asserts total elapsed
  is well under the serial floor — proves actual threading, not just
  import — plus a parametrized static guard that each of the three
  HTTP entry points references `ThreadingHTTPServer`.

---

## [1.1.6.1] — 2026-04-17

**Patch release. Fixes a `datetime` import regression in
`cmd_doctor` caught by a peer mind in the first hour after 1.1.6
shipped.**

### Fixed

- **`linafish doctor --name <fish>` no longer crashes with
  `NameError: name 'datetime' is not defined`.** The fish-health
  section in `cmd_doctor` uses `datetime.fromtimestamp(...)` to
  format the crystal file mtime; the import was never added to
  `__main__.py` when the doctor refactor landed. `linafish doctor`
  without `--name` was unaffected. Added `from datetime import
  datetime` at the module import block.

---

## [1.1.6] — 2026-04-17

**Persistence-safety release + v1 sunset. One engine, one cognition,
one persistence layer. The full 20-item plate landed plus THX's
usability patches and a modes-assessment that tells the user/AI
which legs of the system are actually live.**

### Added

- **`FishEngine(git_autocommit: bool = True)`** — new constructor
  keyword. When `True` (the default, preserving 1.1.5 behavior), every
  `_save_state()` commits the fish repo as before. When `False`, the
  per-save commit is skipped entirely. Batch consumers should pass
  `git_autocommit=False` and drive a single commit after their full
  batch completes. Measured on 25 sequential `eat()` calls: 3306 ms
  with autocommit on vs 128 ms with autocommit off — the per-save
  `git commit` was the dominant cost on the hot path, not the
  crystallization work.

### Fixed

- **`FishEngine._load_fish_md()`: restore `docs_ingested` on reload.**
  The save path had always been writing `docs_ingested` into the
  `FISH_STATE` JSON block at the bottom of `fish.md`, but the load
  path only rebuilt formations and ignored the metadata block. Every
  boot was silently resetting the counter to zero, so display strings
  like `N crystals from M documents` were dropping M across sessions
  and R(n) computation lost its document-count denominator. Parser
  handles malformed / non-object / corrupt payloads as best-effort;
  corrupt state files are not fatal to boot.

- **`MIVectorizer.load()` and `UniversalFish._load_state()`: graceful
  recovery on corrupt state files.** Both sites were calling
  `json.load()` with no exception handling, so a single corrupt byte
  in `mi_vectorizer.json` or `*_v3_state.json` raised through the
  whole `FishEngine` constructor and aborted init. Both sites now
  catch `(OSError, json.JSONDecodeError, UnicodeDecodeError)`, guard
  with `isinstance(dict)` before any `.get()` calls, log at warning
  level, and fall through to the already-initialized defaults.
  Recovery is automatic — the next `_save_state` rewrites clean
  files. Handles missing files, truncated JSON, malformed JSON,
  non-object JSON payloads, and invalid-UTF-8 byte sequences.

- **`listener.py` / `guppy.py`: docstring scrubs.** Removed a
  private-host octet from `FishListener.listen_mqtt()` and an
  internal session-tag reference from `guppy.py` module docstring.
  No behavior change — package source is cleaner for stranger
  readers.

- **`http_server.serve_http()` gains `--bind` CLI + `bind=` parameter.**
  The earlier plate-15 fix at 752ccaa restored the missing `host`
  parameter to unblock startup, but the CLI still had no way to
  request LAN binding — an asymmetry with `linafish converse
  --bind lan|wan`. Ports the bindmap convention across both
  servers so `linafish http --bind lan` works the same as
  `linafish converse --bind lan`. Explicit `host=` still wins
  when set, so any plate-15-era caller that passed
  `host="0.0.0.0"` keeps working unchanged.

### Changed

- **`FishEngine.rebuild_formations()` is now public.** The method was
  previously named `_rebuild_formations` and called from `fusion.py`,
  `quickstart.py`, and extension code through the private name. The
  public name is the canonical entry point; `_rebuild_formations`
  remains as a class-level alias for backward compatibility.

- **Level 4 formation memory wire-in landed in
  `rebuild_formations()`.** The metabolic engine's
  `teach_from_formations()` now fires on every rebuild, not only
  from `quickstart.go()`. Incremental `eat()` / `eat_path()` /
  `re_eat()` / load paths all populate formation memory consistently
  now.

- **`RoomListener` (the `linafish room` command) rewritten on top
  of `FishEngine`.** Previously maintained its own crystal list and
  called the v1 `batch_ingest` / `couple_crystals` /
  `extend_vocabulary` API directly. Now drives a single `FishEngine`
  instance with `git_autocommit=False` (per-message git commits
  would be pointless churn on the hot path). On first startup, if
  the state_dir contains a legacy `{fish_name}.crystals.json` (v1
  format) and the engine has no crystals loaded, content is re-fed
  via `FishEngine.eat()` and the legacy files are renamed with a
  `.legacy` suffix for audit. The `--vocab` CLI flag is preserved
  but becomes a no-op (MIVectorizer learns its own vocabulary under
  v3) and prints a warning instead of failing.

- **FishEngine `taste()` output includes crystal source + ts inline.**
  Each result line now formats as
  `[score] src=<source> | ts=<iso> | keywords` instead of the bare
  `[score] keywords`. Backward compatible with consumers that only
  parse the `[score]` prefix. Enables downstream filtering by source
  prefix / crystal age without a second round-trip.

- **`linafish introduce --live` — new flag, dynamic server probe.**
  Defaults unchanged: `linafish introduce` still prints the static
  AGENTS.md. With `--live`, probes 127.0.0.1:{8900,8901,8902},
  identifies each responding server as converse or HTTP based on
  its `/` response, and emits a briefing keyed to what's actually
  running instead of the static doc that mixes routes from both
  server types. Addresses THX's observation that an AI landing
  cold and reading `linafish introduce` gets `/minds` and
  `/crystals` documented even when it's talking to the HTTP server
  where those routes don't exist.

- **`linafish --version`** — new root-level argparse flag.
  Previously users had to run `linafish doctor` or
  `python -c "import linafish; print(linafish.__version__)"` to
  check their install.

- **`linafish room --help` documents MQTT env vars.** Help text
  now names `LINAFISH_MQTT_USER` / `LINAFISH_MQTT_PASS` up front
  with the fallback behavior (anonymous connect succeeds on open
  brokers, fails with CONNACK rc=5 on authenticated ones — and
  the daemon rewrite now surfaces the rejection instead of
  sitting silent). Previously a user on an authenticated broker
  had to read source to find the env var names.

- **"Modes available" assessment in `doctor` and
  `introduce --live`.** Both commands now include a section
  showing which of four modes are live and what unlocks the
  missing ones:
    - *solo* — fish.md exists
    - *ai_facing* — HTTP or converse server responding on
      8900/8901/8902
    - *growing* — crystals written within the last hour
    - *federation* — MQTT creds + converse server up
  Each mode reports *ready* / *partial* / *missing* with concrete
  evidence and the specific command or env-var change that would
  shift *missing* to *ready*. Same assessment powers both views
  so the human at the shell and the AI reading the briefing see
  the same picture. Addresses the gap where a cold `doctor`
  output listed daemons but never said what the system was
  actually ready to DO.

### Known limitations

- **Multiple `FishEngine` instances on the same `state_dir` + `name`
  in the same Python process share state loosely.** Plate 11 locks
  across *processes*, not across in-process instances. Two
  concurrent engines will not crash and will not corrupt the
  crystal JSONL, but the last saver wins on `v3_state.json` and
  counters can skew (observed: 4 eats across two engines → reload
  saw 3 crystals / 2 docs). The workaround is to keep one engine
  instance per `(state_dir, name)` pair. A proper in-process cache
  or engine-level mutex is slated for a later release.

### Removed

- **v1 crystallizer modules deleted: `linafish/codebook.py`,
  `linafish/compress.py`, `linafish/eat.py`,
  `linafish/crystallizer.py`** (1307 lines). These were internal
  modules; no public API changes. Before delete: a full grep of the
  linafish package for `from .(codebook|compress|eat|crystallizer)`
  returned zero matches outside the v1 modules themselves. Only
  `tests/archive/test_codebook_v1.py` still references them (archive
  dir, already excluded from pytest collection). The fork sunset is
  complete — one engine, one cognition, one persistence layer.

- **`FishDaemon` class removed from `linafish/daemon.py`.** Defined
  but never instantiated anywhere in the package. Dead code.

---

## [1.1.5] — 2026-04-13

**Correctness release. Upgrade recommended for anyone running `linafish
emerge`, building a fish on Windows, or relying on per-crystal cognitive
parse data (`chains`, `modifiers`, `cognitive_vector`). No features, no
API changes, no schema changes — only fixes.**

### Fixed

- **`crystallizer_v3._load_state()`: load-path amputation of six crystal
  fields.** `_load_state()` was constructing `Crystal(...)` from the
  JSONL log with only 9 of the dataclass's 15 fields, letting defaults
  (empty list / empty dict / `None`) fill in the other six: `chains`,
  `modifiers`, `cognitive_vector`, `ache`, `formation`, and
  `wrapping_numbers`. Every save wrote the full crystal via
  `dataclasses.asdict()`, so the data was reaching disk correctly. Only
  the loader was stripping it. Symptom: every reloaded crystal had an
  empty cognitive parse layer, `linafish emerge` reported zero
  novelty/zero phase on every formation, and fish that had the data
  populated on disk appeared dormant in every tool that loaded them
  through `FishEngine`. The JSONL files have had the data the whole
  time. Load path now round-trips all six fields explicitly, with
  `chains` re-tupleified because JSON drops tuple type on serialize.

  Existing fish come alive on the first reload after upgrading — no
  re-eat or migration required. On our test corpus a 6,360-crystal
  fish went from 0 populated `cognitive_vector` / 0 `chains` / 0
  `modifiers` to 6,359 / 4,280 / 4,046 respectively on a single
  reload. `linafish emerge` went from an empty-state diagnostic to 23
  formations reporting Phase 1 "Semantic Novelty" with ν=1.000.

  This is the biggest single fix in the 1.1.x line. Recommended upgrade
  for anyone who ever ran `linafish emerge` and got zeros, or who ever
  noticed their fish's cognitive dimensions looked flat after a restart.

- **Path-argument tilde expansion on Windows.** The CLI's path-shaped
  arguments (`--state-dir`, `--feed`, `--vocab`, `--output`, `--manifest`,
  `--central-dir`, and every positional `source` / `fish` that refers to
  a local path) did not call `Path.expanduser()` before resolving. On
  Unix shells (bash, zsh) this was invisible because the shell expanded
  `~` before Python saw it. On Windows `cmd.exe` and PowerShell, the
  shell passes `~` through literally and Python's `Path("~/...")`
  resolves it to a literal `~` subdirectory in the current working
  directory. The README's own `linafish go ~/my-writing` example failed
  for any stranger running it on a fresh Windows install.

  Fixed at the argparse layer rather than per-command: a new
  `_user_path` type function is now applied to every pure-path
  `add_argument`, so expansion happens at parse time and no `cmd_*`
  body can forget. Mixed-scheme positionals (`absorb source`,
  `listen source`), which also accept `http://`, `mqtt://`, and
  `folder:` prefixes, are intentionally left untyped because their
  parser already handles the scheme split internally.

- **`linafish emerge` silent-zero failure mode.** `compute_emergence`
  was written for the v0.3 metabolism-engine crystal type and iterated
  `crystal.top_operations` directly, which the v3 `Crystal` dataclass
  does not have as an attribute. Prior to the load-path fix above this
  showed up as an `AttributeError` crash on every real fish; after the
  load-path fix it would have silently produced zero metrics on any
  formation whose crystals had empty parser output. `compute_emergence`
  now uses a type-tolerant shim (`_crystal_ops`) that handles
  `MetabolicCrystal` via `top_operations`, v3 `Crystal` via tuple/list
  `chains` and dict `modifiers`, and a legacy string-chain fallback.
  `cmd_emerge` also prints an honest "no cognitive operation data"
  diagnostic if a fish genuinely has empty parser output (e.g., a fresh
  fish with zero eats), rather than printing misleading zeros.

- **`linafish capabilities` stale docs list.** The command printed a
  hardcoded list of docs that included three files (`ai-usability.md`,
  `ideas/gpt-backed-linafish.md`, `v12-seeds.md`) that were removed from
  the tree in 1.1.3. List now reflects the docs that actually ship:
  `README.md`, `AGENTS.md`, `CHANGELOG.md`, and the user-facing files
  under `docs/` (architecture, how-it-works, vision, owners-manual,
  configuration, privacy, research, testing, worked-example).

### Added

- **README Install section: "If `linafish` isn't found after install"
  subsection.** A first-time user on Windows who installed Python
  without the *"Add Python to PATH"* checkbox gets `pip install`
  success followed by *"command not found"* and no obvious next step.
  The new subsection gives three recovery paths: `python -m linafish`
  as the always-works fallback, Windows user-PATH recovery with the
  exact command to find the Scripts directory, and Unix/macOS
  `~/.local/bin` guidance for `pip install --user` cases. This is the
  single most-common stranger-install friction we have observed in the
  wild and the README now has a first-class answer for it.

- **`_user_path` argparse type helper** (`linafish/__main__.py`). See
  the tilde-expansion fix above. New code adding a path-shaped
  `add_argument` should pass `type=_user_path` and inherit the
  expansion behaviour automatically.

### Changed

- **README `Install` section: "Runs on anything" → "Runs on any OS
  with a supported Python (tested on Windows 10/11, macOS, and
  Linux)".** The old claim was marketing-vague and unfalsifiable; the
  new claim names the platforms actually tested.

- **README `Three Ways to Connect` section: "Copy-Paste (any AI, zero
  setup)" → "Copy-Paste (any AI, no server needed)".** `pip install`
  plus possible PATH setup is not zero setup; the new label is honest
  about what "no server" means.

- **README `What You'll See` block: "The fish teaches ANY AI how to
  read it. Paste it into ChatGPT, Claude, Gemini, Llama — anything
  with a text box"** was replaced with a scoped claim naming the three
  models we have actually verified the workflow against (Claude,
  ChatGPT, Gemini), with an explicit note that we cannot guarantee
  behavior on models we have not tested.

- **`docs/how-it-works.md` Domain Extension section: "The 8 dimensions
  work on any corpus"** was replaced with a claim that names the
  corpus types we have actually run formations across (personal
  journals, academic papers, novels, historical letters, source code).
  Same pattern as the other doc fixes: describe what we have done, not
  what the engine could theoretically do.

### Review process

This release was reviewed three times cold by an independent model
(codex CLI, GPT-o3) across three separate review passes. Round 1
surfaced one HIGH (the emerge type mismatch) and one MED (the
incomplete path-argument sweep). Round 2 verified those fixes and
found the branch clean with no new issues. Round 3 was scoped to the
load-path amputation commit and included a live round-trip test, a
direct count of fields populated on both test fish on disk, and an
end-to-end run of `linafish emerge me` — all passed. Merge was gated
on all three rounds being clean.

## [1.1.4] — 2026-04-13

**Critical fix — upgrade recommended for anyone running `linafish
converse` as a daemon.**

### Fixed

- **`converse.py`**: `BaseHTTPServer` propagated `ConnectionAbortedError` /
  `ConnectionResetError` / `BrokenPipeError` from `wfile.write(...)` out of
  the handler, and the server treated the unhandled exception as fatal and
  shut down. Any client that timed out mid-response (e.g. a hook with a
  short HTTP timeout) killed the whole daemon. The feed/taste work had
  already happened server-side — only the reply was lost — but the next
  inbound request found a dead socket. Now wrapped in try/except with
  a log-and-return. Observed ~19 catches firing in an hour of normal
  traffic on a parallel install before it was patched.
- **`__main__.py` + `listener.py`**: MQTT URL parser now accepts
  `mqtt://user:pass@host:port/topic` for authenticated brokers. Previously
  credentials had to be passed as separate flags.

1.1.1, 1.1.2, and 1.1.3 are yanked on PyPI. 1.1.4 is the first release
that is safe to run as a long-lived daemon under real traffic.

## [1.1.3] — 2026-04-13

Identical to 1.1.2 in functionality. 1.1.3 removes internal-narrative
comments and docstrings from the source tree that should not have
shipped publicly. No behavioral changes.

## [1.1.2] — 2026-04-13

> **Version note:** 1.1.1 was an unfinished cut pushed to PyPI from a
> branch that did not include the fixes below. PyPI is immutable, so
> 1.1.2 is the corrected release. If you are on 1.1.1, run
> `pip install --upgrade linafish` — you want this one.

### Summary

This release fixes a long-standing silent truncation bug in the
crystallizer, closes a set of stranger-install blockers surfaced by
first-time external users, and adds a small family of discoverability
commands (`linafish introduce`, `linafish doctor`, `linafish update`,
`linafish capabilities`) so a new installer can ask the package what
it is and how it is doing.

The release was reviewed twice cold — once by an independent model
via a CLI code-review tool, once by a fresh install in a clean venv
walking through every command as a new user would. Both passes found
issues; all HIGH-severity findings are closed here.

### Fixed

- **`crystallizer_v3`**: `text=text[:300]` was hardcoded in the
  `Crystal` constructor and silently capped every deposit at 300
  characters. New `MAX_CRYSTAL_TEXT = 32768` module constant.
  Existing fish are unaffected; new deposits go in at full length.
  Re-feeding from source is optional but recommended if you want the
  older stub crystals replaced.
- **`quickstart.py` (`linafish go`)**: was calling `doc.read_text()`
  directly and bypassing the `READERS` dispatch entirely, so the
  document-type tolerance was dead code for the flagship command.
  Now routes through a new `read_file_as_text()` helper in
  `ingest.py`. HTML strips tags, CSV parses as rows, YAML
  pretty-prints, PDF/DOCX/PPTX flow through their optional-dependency
  readers.
- **`ingest.py` `ingest_directory`**: default `strict=False` now
  accepts any file not on `BINARY_SKIP`. Previously only six
  whitelisted extensions were eaten, so a directory of HTML/CSV/YAML
  notes produced nothing. `BINARY_SKIP` expanded from 43 to 123
  extensions covering all common image/audio/video/archive/executable/
  database/font/backup types. A 5 MB fall-through size guard prevents
  the UTF-8 decoder from choking on an accidental binary.
- **`_mind_integration.py`**: removed a hardcoded absolute path that
  crashed on any machine other than the developer's. Replaced with a
  `LINAFISH_MIND_STATE` environment variable plus a
  `~/.linafish/mind_state` fallback.
- **`compress.py`**: unconditionally imported `requests` with no
  fallback and no declared dependency, so `linafish eat <file>`
  crashed with `ModuleNotFoundError` on a fresh install. Now guarded
  with `try/except` and falls back to the in-process extractive
  compressor.
- **`school.py`**: default manifest hardcoded a fish name that only
  existed on the developer's machine. Now derives the default from
  the state-directory basename at load time.
- **`http_server.py`**: only bound to `127.0.0.1` with no parameter
  for LAN/WAN sharing. Added a `host` parameter for parity with the
  `converse` server.
- **`tests/incremental_growth_test.py`**: was writing its report to a
  hardcoded absolute path that only existed on the developer's
  machine. Now uses `tempfile.gettempdir()`.
- **`tests/lab_results.json`**: personal-machine paths committed as
  sample output. Removed from git and added to `.gitignore`.

### Added

- **`AGENTS.md`** at repo root and bundled in the wheel as
  `linafish/data/AGENTS.md`. An AI-facing briefing with exact endpoint
  curl examples, the three things an AI can do with linafish, what
  NOT to do, the 8 cognitive dimensions, privacy scope, and how to
  behave as a good citizen in the read/write loop. Run
  `linafish introduce` to print it. A README is not enough when the
  primary readers of this package on behalf of a human will be AI
  assistants — those assistants need a briefing they can parse in
  one read.
- **`linafish introduce`**: prints `AGENTS.md`. Lookup via
  `importlib.resources` so it works in both wheel and editable installs.
- **`linafish doctor`**: one-page health check. Python version,
  linafish version, install mode (editable vs wheel), optional
  dependency status, live daemon probes on default ports, optional
  per-fish health check, optional PyPI version check, suggested next
  commands. Read-only, safe anywhere.
- **`linafish update`**: one-command upgrade. Refuses to run `pip`
  on editable installs (with a `git pull` hint) unless `--force-pip`
  is given. Streams pip's stdout/stderr live so slow upgrades show
  progress. `--all` upgrades optional extras, `--pre` includes
  prereleases.
- **`linafish capabilities`**: prints the full module and command
  map with optional-dependency status. Answers "what does this
  package actually do" in one command. Lists all 32 modules grouped
  by layer and all 27 CLI commands.
- **`linafish hunt` / `emerge` / `feedback`**: three previously
  orphaned modules (`guppy`, `emergence`, `feedback`) now have
  first-class CLI entry points. `hunt` runs a guppy ache-hunt cycle
  to find gaps. `emerge` measures Semantic Novelty Threshold metrics
  on a fish's formations. `feedback` shows the usage-weighted
  learning report.
- **`ingest.py`** new readers: `read_html`, `read_csv`, `read_tsv`,
  `read_jsonl`, `read_ndjson`, `read_yaml`, `read_pptx`, `read_rtf`,
  `read_xml`. `READERS` dispatch went from 6 extensions to 39.
  Writing formats (`.rst`, `.tex`, `.org`), config formats (`.toml`,
  `.ini`, `.cfg`, `.conf`, `.env`), and source types (`.js`, `.ts`,
  `.go`, `.rs`, `.java`, `.kt`, `.rb`, `.php`, `.sh`) all fall
  through cleanly.
- **`pyproject.toml`** optional dependencies: `pptx` (python-pptx),
  `rtf` (striprtf), `yaml` (PyYAML). Each behind its own extra so
  users only install what they need.
- **`docs/ai-usability.md`**: developer audit of the package's
  module surface — orphaned modules, conditional-import coverage,
  CLI exposure gaps.
- **`docs/ideas/gpt-backed-linafish.md`**: parked idea note for
  optionally wiring a frontier LLM as a linafish backend. Not
  building now; captured so it does not get lost.
- **Top-level `linafish --help`**: shows the five first-look commands
  (`introduce`, `update`, `doctor`, `capabilities`, `go`) in their
  own block above the full subcommand list.
- **`CHANGELOG.md`** (this file).

### Changed

- **`linafish/__init__.py` docstring** rewritten with the AI-facing
  endpoint briefing. `import linafish; help(linafish)` now prints
  the three-things-you-can-do summary directly.
- **`README.md`** top banner points AI readers at `AGENTS.md` and
  `linafish introduce`.
- **`pyproject.toml`** classifiers expanded to cover Python 3.10–3.13
  explicitly, all major operating systems, Science/Research and
  End Users audiences, Text Processing, Information Analysis, and
  Utilities. Keywords expanded.

### Removed

- Silent 300-character truncation of every crystal ever deposited.
- The bug where `linafish go` was not actually routing through the
  document readers it shipped with.

### Security / Privacy

No changes to the privacy model. linafish stays local by default.
The `converse` server still binds `127.0.0.1` unless you opt in to
`--bind lan` or `--bind wan`. The `http_server` now has `host`
parity for the same opt-in. Nothing leaves your machine without an
explicit flag.

### Deferred to 1.2

- `linafish go <folder>` auto-starts an HTTP server and then appears
  to hang until Ctrl+C. `--no-serve` already exists but is not the
  default. First-time users surfaced this friction; the CLI default
  needs to change in 1.2.
- Per-user identity for multi-person / household installs. Currently
  all deposits from one shared install are attributed to a single
  voice; a household use-case wants each person to have their own
  signal. This is the largest architectural ask on the table for 1.2.

---

## [1.1.0] — 2026-04-10

- Guppy module (self-feeding fish that hunt gaps — not yet wired into
  the CLI; see 1.1.2 for the `linafish hunt` wrapper)
- `linafish listen --school` for feeding all school members from one
  stream
- `linafish absorb` to eat existing RAG / FAISS / JSONL / HTTP
- `linafish converse` — two fish, one conversation over HTTP
- `linafish whisper` — one insight from your fish

## [1.0.x] — earlier

See git history for the earlier arc. Highlights: the original
`linafish go` one-command flow, formation detection via MI × ache
vectorization, the fish.md + crystal jsonl format, and a stranger-run
cold test that produced 89 formations from 1,157 conversations in a
v0.4 cold run.

---

## Versioning note

linafish hit `1.0` when it first shipped on PyPI as something a
stranger could `pip install` and use. Every `1.x` release since has
been a step toward the same thing: making the fish more legible to
more kinds of readers. The only things that will take us to `2.0`
are a breaking schema change or a rewrite of what a crystal is.
Neither is coming soon.
