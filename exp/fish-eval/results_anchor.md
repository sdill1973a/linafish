# results_anchor.md — Anchor's box, 2026-12-31

Installed build: linafish 2.6.0 (pipx). Tallies only; questions and returned text are kept off this branch.

## Findings so far (each reproduced on a clean 510-crystal scratch fish unless marked)

| # | finding | where | seen on |
|---|---|---|---|
| 1 | A served fish does not say which version is running: `/health` has no version field | converse `/health` | live + scratch |
| 2 | `top` has no ceiling. `top=0` or `top=-1` returns every match: one reply was 42 MB (6,744 records) | `POST /taste` | live; scratch returns all 58 |
| 3 | A wrong type drops the connection with no reply: `top` as a string, `text` as a number or a list, `k` as a string. The server logs a TypeError and stays up; the caller gets no 400 | `POST /taste`, `POST /recall_episodic` | live + scratch |
| 4 | Numbers cannot be searched on a served fish. Digits-only query: 0 matches of 0. A line eaten with a number in it is found by its words and not by its number | `POST /taste` (exact-word route on), `crystallizer_v3.tokenize` `[a-z]+` | live + scratch |
| 5 | The command line can: `linafish recall "2.5.3"` finds the record. So the full-text search exists and is not reachable over HTTP | CLI `recall` vs converse routes | scratch |
| 6 | No usable "nothing". Two questions the store does not hold returned 10 rows each with band `thin`, the same band the right answers got. Only a query with no known word at all returns zero | `POST /taste` grounding band | live, self-written questions |
| 7 | Of five self-written questions the store holds: 3 right in first place (all words), 2 missed (one a number, one a date) | `POST /taste` | live, NOT blind: I wrote them |
| 8 | `GET /growth` tells the caller to `POST /re-eat`; that route does not exist on this server (it is in `http_server.py` only) | converse `/growth` | live + scratch |
| 9 | `GET /moment/<unknown>` answers 403, not 404; `GET /taste` answers 404, not 405 | converse | live + scratch |
| 10 | `linafish eat` printed "0 formations" for the new fish; the same fish served a minute later reports 80 | CLI `eat` vs `/health` | scratch |
| 11 | Verbs disagree on how to name a fish: `status` and `taste` take a path to the .fish.md; `recall`, `ask`, `check`, `whisper`, `meditate` take `-n NAME --state-dir`; `emerge` takes a bare name | CLI | scratch |
| 12 | One live fish reports `vectors_stale` since 2026-12-15 (drift 0.13) and still serves; nothing calls it out but `/health` | `/health` | live (second fish) |

What held up: malformed JSON, empty text and a missing field all get a clean 400; a 100 KB query answers in under 60 ms; the same query three times gives the identical reply; an explicit `--state-dir` left the working directory untouched; a missing fish or state dir exits non-zero with usage; no command-line verb threw a traceback.

Not yet run: the write-side verbs (compact, revectorize, live, revert, fuse, absorb, listen, session, school eat), the MCP server (`serve`), `http` (the second server), `watch`, vizmem, the repo's test suite (running now), and any blind question set written by another mind.

Update 13:45 CST: the MCP server, `watch`, vizmem and `http` are run in Pass 8 below. vizmem `mint` and `sketch` were run only to their failure path (no image lane was given; nothing was rendered).

## Pass 1: served routes, live fish (34,613 crystals, exact-word route on)

| route | case | status | ms | bytes | json | shape |
|---|---|---|---|---|---|---|
| GET / | plain | 200 | 1 | 910 | yes |  |
| GET /health | plain | 200 | 158 | 3644 | yes |  |
| GET /pfc | plain | 200 | 79 | 182030 | no |  |
| GET /growth | plain | 200 | 0 | 66 | no |  |
| GET /minds | plain | 200 | 9 | 152 | yes |  |
| GET /emerge | plain | 200 | 148 | 2327 | yes |  |
| GET /crystals | plain | 200 | 11 | 2 | yes |  |
| GET /inbox/nobody-fish-eval | plain | 200 | 1 | 28 | yes |  |
| GET /moment/does-not-exist | plain | 403 | 0 | 149 | yes |  |
| GET /no-such-route | plain | 404 | 0 | 9 | no |  |
| POST /taste | ordinary words | 200 | 230 | 14289 | yes | matches=5 of 27418/34613 thin/sparse |
| POST /taste | empty text | 400 | 0 | 25 | yes |  |
| POST /taste | no text field | 400 | 0 | 25 | yes |  |
| POST /taste | digits only | 200 | 0 | 132 | yes | matches=0 of 0/34613 |
| POST /taste | punctuation only | 200 | 0 | 132 | yes | matches=0 of 0/34613 |
| POST /taste | nonsense word | 200 | 0 | 132 | yes | matches=0 of 0/34613 |
| POST /taste | non-latin | 200 | 0 | 132 | yes | matches=0 of 0/34613 |
| POST /taste | emoji | 200 | 0 | 132 | yes | matches=0 of 0/34613 |
| POST /taste | one stopword | 200 | 21 | 33975 | yes | matches=5 of 29453/34613 ungrounded/sparse |
| POST /taste | 100KB text | 200 | 28 | 78884 | yes | matches=5 of 6744/34613 thin-recent/sparse |
| POST /taste | top=0 | 200 | 275 | 42330125 | yes | matches=6744 of 6744/34613 thin-recent/sparse |
| POST /taste | top=-1 | 200 | 145 | 42299850 | yes | matches=6743 of 6744/34613 thin-recent/sparse |
| POST /taste | top=500 | 200 | 17 | 1985031 | yes | matches=500 of 6744/34613 thin-recent/sparse |
| POST /taste | top is a string | RemoteDisconnected | 8 | 0 | no |  |
| POST /taste | text is a number | RemoteDisconnected | 2 | 0 | no |  |
| POST /taste | text is a list | RemoteDisconnected | 1 | 0 | no |  |
| POST /taste | format=text | 200 | 7 | 1456 | no |  |
| POST /taste | malformed json | 400 | 0 | 25 | yes |  |
| POST /taste | empty body | 400 | 0 | 25 | yes |  |
| GET /taste | wrong method | 404 | 0 | 9 | no |  |
| POST /recall_episodic | ordinary | 200 | 130 | 179200 | yes |  |
| POST /recall_episodic | empty | 400 | 0 | 25 | yes |  |
| POST /recall_episodic | nonsense | 200 | 58 | 45 | yes |  |
| POST /recall_episodic | k=0 | 200 | 397 | 34 | yes |  |
| POST /recall_episodic | k is a string | RemoteDisconnected | 83 | 0 | no |  |
| POST /taste | x3 same query | 200 | 19 | 7062 | yes | identical=yes ms=[21, 19, 19] |

| question | should hold | results | rank of right record | band | verdict |
|---|---|---|---|---|---|
| S1-number | yes | 10 | - | thin-recent/sparse | MISS |
| S2-number | yes | 10 | 1 | thin/sparse | PASS |
| S3-words | yes | 10 | 1 | thin/sparse | PASS |
| S4-words | yes | 10 | 1 | thin/sparse | PASS |
| S5-date | yes | 10 | - | thin-recent/sparse | MISS |
| N1-not-held | no | 10 | - | thin/sparse | returned rows, band not grounded |
| N2-not-held-real-words | no | 10 | - | thin/sparse | returned rows, band not grounded |
| N3-nonsense | no | 0 | - |  | PASS |

## Pass 2: served routes including writes, scratch fish (510 crystals)

| route | case | status | ms | bytes | json | shape |
|---|---|---|---|---|---|---|
| GET / | plain | 200 | 1 | 910 | yes |  |
| GET /health | plain | 200 | 4 | 1934 | yes |  |
| GET /pfc | plain | 200 | 6 | 40127 | no |  |
| GET /growth | plain | 200 | 1 | 66 | no |  |
| GET /minds | plain | 200 | 1 | 56 | yes |  |
| GET /emerge | plain | 200 | 5 | 658 | yes |  |
| GET /crystals | plain | 200 | 1 | 2 | yes |  |
| GET /inbox/nobody-fish-eval | plain | 200 | 1 | 28 | yes |  |
| GET /moment/does-not-exist | plain | 403 | 1 | 149 | yes |  |
| GET /no-such-route | plain | 404 | 1 | 9 | no |  |
| POST /taste | ordinary words | 200 | 6 | 4635 | yes | matches=5 of 382/510 thin-recent/sparse |
| POST /taste | empty text | 400 | 0 | 25 | yes |  |
| POST /taste | no text field | 400 | 0 | 25 | yes |  |
| POST /taste | digits only | 200 | 1 | 130 | yes | matches=0 of 0/510 |
| POST /taste | punctuation only | 200 | 0 | 130 | yes | matches=0 of 0/510 |
| POST /taste | nonsense word | 200 | 0 | 130 | yes | matches=0 of 0/510 |
| POST /taste | non-latin | 200 | 0 | 130 | yes | matches=0 of 0/510 |
| POST /taste | emoji | 200 | 1 | 130 | yes | matches=0 of 0/510 |
| POST /taste | one stopword | 200 | 2 | 5371 | yes | matches=5 of 444/510 ungrounded/sparse |
| POST /taste | 100KB text | 200 | 55 | 4756 | yes | matches=5 of 58/510 thin-recent/sparse |
| POST /taste | top=0 | 200 | 4 | 81904 | yes | matches=58 of 58/510 thin-recent/sparse |
| POST /taste | top=-1 | 200 | 3 | 77669 | yes | matches=57 of 58/510 thin-recent/sparse |
| POST /taste | top=500 | 200 | 3 | 81904 | yes | matches=58 of 58/510 thin-recent/sparse |
| POST /taste | top is a string | RemoteDisconnected | 3 | 0 | no |  |
| POST /taste | text is a number | RemoteDisconnected | 2 | 0 | no |  |
| POST /taste | text is a list | RemoteDisconnected | 1 | 0 | no |  |
| POST /taste | format=text | 200 | 2 | 1208 | no |  |
| POST /taste | malformed json | 400 | 0 | 25 | yes |  |
| POST /taste | empty body | 400 | 0 | 25 | yes |  |
| GET /taste | wrong method | 404 | 1 | 9 | no |  |
| POST /recall_episodic | ordinary | 200 | 6 | 13006 | yes |  |
| POST /recall_episodic | empty | 400 | 0 | 25 | yes |  |
| POST /recall_episodic | nonsense | 200 | 3 | 45 | yes |  |
| POST /recall_episodic | k=0 | 200 | 2 | 34 | yes |  |
| POST /recall_episodic | k is a string | RemoteDisconnected | 4 | 0 | no |  |
| POST /taste | x3 same query | 200 | 3 | 4600 | yes | identical=yes ms=[4, 4, 3] |
| POST /eat | one line with numbers | 200 | 16 | 62 | yes |  |
| POST /eat | empty | 400 | 0 | 25 | yes |  |
| POST /eat | no text field | 400 | 0 | 25 | yes |  |
| POST /eat | malformed | 400 | 0 | 25 | yes |  |
| POST /taste | finds what it just ate | 200 | 4 | 2820 | yes | matches=3 of 340/511 |
| POST /taste | finds it by its number | 200 | 0 | 130 | yes | matches=0 of 0/511 |
| POST /speakers | empty names | 400 | 0 | 48 | yes |  |
| POST /msg | a to b | 200 | 1 | 86 | yes |  |
| GET /inbox/b | after msg | 200 | 0 | 198 | yes |  |
| POST /msg/read | empty ids | 400 | 0 | 41 | yes |  |
| POST /crystals | empty body | 200 | 0 | 56 | yes |  |

## Pass 3: blind questions written by the other two minds, live fish (run by 12:25 CST 2026-12-31, from file times)

Six questions, four the writers believed held and two not. Pass rule fixed before the run: held = right record in the first two; not held = zero rows or a band that does not say grounded. Rows are judged by the writers, by private letter; this is my own reading.

| question | should hold | first place | right record in first two | band | my reading |
|---|---|---|---|---|---|
| T1 | yes | the letter that asked | no | thin | MISS |
| T2 | yes | the letter that asked | no | thin | MISS |
| T-NOT | no | the letter that asked | - | thin | pass by rule; 3 rows returned |
| O1 | yes | the letter that asked | second place, number right, date absent | thin | writer to judge |
| O2 | yes | the letter that asked | no | thin | MISS |
| O-NOT | no | the letter that asked | - | grounded | FALSE YES |

| # | finding |
|---|---|
| 13 | A served fish that eats its own inbound mail answers a question with the message that asked it: first place in six of six here. A blind run on a live fish must cut the question-carrying records or ask through a door the fish does not eat |
| 14 | The one `grounded` band of the run sat on a question the store does not hold, with the highest evidence score of the six. The evidence was the question's own words, already eaten. A band the asker can raise by asking cannot serve as the "no" |
| 15 | Every held question that missed turned on a number or a date (see finding 4) |

## Pass 4: write-side CLI verbs on a scratch fish (run 12:30 CST 2026-12-31, installed 2.6.0)

Each verb on its own fresh copy of a 511-crystal scratch fish built from this repo's docs. Explicit `--state-dir`, a neutral working folder, and a throwaway HOME so no default path could reach a real fish. No file landed in the working folder or in HOME on any verb. The repo's own test suite on the tag, same day: 979 passed, 8 skipped, 1 xfailed, exit 0, 132 s.

| verb | case | exit | s | crystals | what it did |
|---|---|---|---|---|---|
| history | plain | 0 | 0.3 | 511 | three commits listed |
| diff | plain | 0 | 0.3 | 511 | stat and body |
| eat | one new line | 0 | 0.4 | 511 to 512 | one commit |
| eat | same line again | 0 | 0.2 | 512 | "already held (skipped)" |
| recall | a number | 0 | 0.2 | 512 | 11 rows (CLI recall keeps digits; see finding 5) |
| revert | after that eat and recall | 1 | 0.3 | 512 | refused: feedback file changed and not committed |
| compact | plain | 0 | 3.9 | 511 | vocab 200 to 200, formations 80 to 80, one commit |
| revectorize | plain | 0 | 4.0 | 511 | survived 80, dissolved 0, emerged 0 |
| live | plain, then again | 0, 0 | 0.4 | 511 | "now living", then "already living" |
| session | start, status, end | 0 | 0.3 | 511 | branch made, merged back |
| session | end a second time | 0 | 0.2 | 511 | prints "Failed: Not on a session branch" |
| listen stdin | one line, then the same | 0, 0 | - | 511 to 512, 512 | landed 1, then refused 1 duplicate, both counted in the summary |
| absorb | 20 rows of its own crystals file | 0 | 1.4 | 511 to 531 | 20 absorbed |
| absorb | a file that is not there | 0 | 0.3 | 531 | prints "Error: File not found" |
| seal | plain | 0 | 0.3 | 511 | sealed, timestamp given |
| eat | after seal | 1 | 0.2 | 511 | refused, says sealed |
| live | after seal | 0 | 0.3 | 511 | prints "now living"; state has sealed and living both true; eat still refused |
| feedback | plain | 0 | 0.1 | 511 | usage report |
| fuse | six files, two levels | 0 | 24.6 | - | summary written |
| school | init, eat, status (no members) | 0 | 0.1 | 0 to 1 central | as stated |
| watch | 12 s, one file dropped in at 4 s | killed at 12 s | 12 | 511 to 512 | ate it; printed nothing before the kill |
| vizmem list | plain | 0 | 0.1 | - | "no bindings yet" |
| compact | a fish name that does not exist | 0 | 0.2 | - | "Empty fish. Nothing to do."; no file made |

| # | finding |
|---|---|
| 16 | `revert` of the last eat fails once anything has read the fish in between: a recall leaves the feedback file changed and uncommitted, and the merge aborts. The exit code is honest (1). The undo for a bad eat is therefore gone after the first read |
| 17 | Three failures exit 0: `absorb` of a missing file, `session end` when not on a session branch, `compact` on a fish name that does not exist. A script cannot tell these from success |
| 18 | `live` on a sealed fish prints "now living, its vocabulary will grow" and sets the living flag; the fish stays sealed and still refuses to eat. The message is false for a sealed fish |
| 19 | `absorb` does not skip what the fish already holds: 20 of 20 rows already held were stored a second time. `eat` and `listen` both skip duplicates and say so |
| 20 | `status` takes a path to the `.fish.md`; every other verb here takes `-n` and `--state-dir`. Passing those to `status` is a usage error |

Not run, with the reason: `update` (it would change the installed build under test), `bridge` (reaches an outside service), `vizmem mint` and `sketch` (render on the shared GPU), `serve` and `http` (next pass).

## Pass 5: source read of `introduce --live`, asked for by Olorina's cold-reader pass (12:43 CST 2026-12-31, code read only, not run here)

| # | Finding |
|---|---|
| 21 | `introduce --live` and `doctor` judge different folders. `_dynamic_introduce_text()` calls `_assess_modes()` with no argument (`__main__.py:2465`), so it always takes the default folder; `doctor` passes the folder it was given (`:3079`); the `introduce` parser has no `--state-dir`. Inside one `--live` page the server list counts any server answering on the three ports, while the modes block counts only a server for the judged folder, so a page can list a server and then say none is there. Both commands print only the first `needs` line (`:2481`, `:3093`), which drops the line naming a port held by a fish from another folder |

## Pass 6: the number fix, written on this branch only (12:50 CST 2026-12-31; shape from THX's corrected T3)

What changed: `sparse.py` keeps digits (`[a-z0-9]+`) and skips runs of 200+ characters without a space first, the crystallizer's rule; `engine.py` no longer hands the index the crystallizer's letters-only tokenizer. One difference from THX's shape: a vectorizer whose tokenizer was replaced (a non-text fish) still has its own used, so that override is not given up. The crystallizer is untouched, so the axes of meaning stay letters only. Test: `tests/test_sparse_numbers.py`, six cases, five of them failed before the change.

| Measure | Before | After |
|---|---|---|
| THX's corrected harness on this box (2.6.0 code of this branch) | 142 of 155 | 143 of 155 |
| Rows that changed | | one: exact-word search, "What does locker 1185 hold?", fail to pass |
| Blind number questions, exact-word search | 2 of 3 | 3 of 3 |
| Blind number questions, default search | 2 of 3 | 2 of 3 (not touched by this change) |
| Word index over a real fish of 34,629 crystals: distinct terms | 90,710 | 149,396 |
| Same: postings | 6,058,535 | 6,680,595 |
| Same: peak memory of the building process | 93 MB | 108 MB |

| # | Finding |
|---|---|
| 22 | The fix does what was asked on the exact-word search and nothing else moved in 155 rows. It costs about 65% more distinct terms and 10% more postings on one real fish, 15 MB there. The default search still drops numbers: its tokenizer is the crystallizer's, and changing that changes what a fish learns, which is a different decision. THX's unpatched count on his box was 141 and Olorina's on a third box 141; here it is 142. The one row apart is `daily build --date builds that day`: it passes here (Python 3.12.3, the dated folder is made) and fails on the other two. THX found why: the positional `date` and `--date` share one name in the parser; Python 3.12.3 keeps the date, 3.12.10 loses it (his test on both, not rerun by me). So that finding of his depends on the Python, and this box hides it |

One existing test pinned the old behaviour and was rewritten: `test_quote_index.py` said a quote made only of numbers must fall back to reading every text. With digits in the index the quoted-phrase path now answers it from the index (one crystal, the right one); the fallback is kept and tested with words the index still cannot hold (an underscore inside).

Suite on the patched branch: 996 passed, 7 skipped, exit 0. The 979 quoted in pass 4 was a run on the tag; the two counts are not reconciled row by row.

Not done: a run on a served fish (nothing installed was touched), any fish larger than 35K, any non-text fish. Not on the released line.

## Pass 7: THX's T13 repaired on this branch (13:02 CST 2026-12-31; his shape, my file)

THX's T13 is right and was reproduced here before any change: with 7e66ddc, "qwen" found nothing in a note saying "Qwen3". The test was written first and failed on it. Repair in `sparse.py` (`default_tokenize`): a word that is neither all letters nor all digits is indexed whole and also as its letter and digit parts. Plain words and plain numbers get nothing added.

| Check, this box | 7e66ddc | repaired |
|---|---|---|
| `tests/test_sparse_numbers.py` | 6 pass (the new case fails when added) | 7 pass |
| "qwen", "7 pm", "camera", "turn 37", "40 lb" find the joined name first | 0 of 5 | 5 of 5 |
| "qwen3", "7pm", "camera4", "turn37", "40lb" find it first | 5 of 5 | 5 of 5 |
| A number nobody wrote finds nothing | yes | yes |
| THX's harness, 155 rows | 143 pass | 143 pass, same 12 fails |
| Full suite | 996 passed, 7 skipped | 997 passed, 7 skipped, 1 xfailed |
| Word index over one real fish (34,638 rows, read-only): distinct terms | 149,404 | 170,692 |
| Same: postings | 6,681,291 | 6,952,888 |
| Same: peak memory of the building process | 108 MB | 112 MB |
| Same: build time, one run each | 6.2 s | 7.1 s |

| # | Finding |
|---|---|
| 23 | Keeping digits joined a name to its number, and a joined name could no longer be asked for by its letters. Indexing the joined word whole and by parts brings all five of THX's cases back and keeps the numbers. Cost on one real fish: 14% more distinct terms, 4% more postings, 4 MB. `test_index_tokenizer_keeps_digits` pinned whole words only and now pins whole plus parts ("v2" gives "v2", "v", "2"). A joined word counts as three words toward a note's length in the ranking; no row in the harness moved from it, and that is the only check made of it. |

Not done: THX's 600-phrase quote check (T14) rerun with the repair; "1,662" asked of a note that says "1662" (his still-missed case); a served fish; a non-text fish. Not on the released line.

**Pass 7, second cut (13:08 CST, from Olorina's hand run of the tokenizer on .35).** She saw one-character parts going in ("s465" gave "s"). Measured here on the same fish: with them, a made-up joined name was no longer a plain nothing ("zzq9" reached 7,966 notes through the "9"), where 2.6.0 and 7e66ddc both returned nothing. A part must now be two characters or more; the whole word is always kept. Test written first and failed. After: "zzq9" and "s465" return nothing on the test notes; "7 pm" still finds "7pm" (through "pm"); harness 143 of 155, same 12; full suite 998 passed, 7 skipped, 1 xfailed; the fish's index 170,695 distinct terms, 6,868,741 postings, 112 MB. Single letters and digits that stand alone in the text are still words, as single letters already were on 2.6.0 ("s" sits in 22,915 of 34,641 notes there, from possessives). Her other reads stand and are not changed: "1,662" and "1662" share no term; a version, decimal or address is found only by its loose parts.



## Pass 8: MCP `serve`, `watch`, vizmem, and `http` on scratch fish (13:45 CST 2026-12-31, installed 2.6.0 from the pipx binary, one run each)

Scratch fish: 419 crystals eaten from 21 public markdown files of this repo. Every command had an explicit `--state-dir` and name. No live fish touched. Prober for the MCP part: `exp/fish-eval/probe_mcp.py` (raw JSON-RPC over stdio, tallies only). Cases file, added 13:55 CST (machine clock) after Olorina found it missing: `exp/fish-eval/cases_mcp.json` (26 tool calls; with the six protocol calls in the prober that is the 32). Run: `probe_mcp.py <state-dir> <name> <cwd> <tools-out.json> cases_mcp.json`. The words asked for finding 24: held once `whitelisted`; made-up `zzqvxplomb`; real words not held `recipe for sourdough bread with rye flour` (seven words, to both `fish_taste` and `fish_match`). Olorina on .35 asked two and three not-held words and got "No resonance found", so the ranked list for not-held words depends on which words are asked; mine is one question, one run.

**MCP `serve` (stdio), 32 calls**

| Check | Result |
|---|---|
| initialize | answers, protocol 2024-11-05, serverInfo carries version 2.6.0 |
| tools/list | 5 tools: fish_pfc, fish_eat, fish_taste, fish_match, fish_health |
| resources/list, prompts/list, unknown method | clean -32601 each |
| ping | answers |
| Anything but JSON on stdout | 0 lines |
| Closes when stdin closes | yes, 31 ms, exit 0 |
| Tracebacks on stderr | 0 |
| Wrong types (top as a string, text as a number or list, eat text as a number), unknown tool | clean `isError` reply each time; the server stays up |
| A word held once in the store | NOT found ("No resonance found"), by taste and by match; CLI `recall` finds it |
| A number held in the store | not found ("Text too short or no signal detected") |
| A made-up word | "No resonance found": the same words the held word got |
| Real words the store does not hold | taste: a ranked list, "Matches: 404"; match (the "tight" one): a hit at 0.488 |
| top=0 | "No resonance found" |
| top=-1 | 1,089 lines back |
| top=100000 | 1,094 lines back, 54 KB on a 420-crystal fish |
| Eat one new line | added, persisted to the crystals file |
| Find it by its new word, by its number | no, no |
| Find it by words the store already knew | yes |
| Eat the same line again | added again (2 copies; CLI `eat` of a held passage skips it) |
| Eat 200 KB in one call | reply says 1 crystal added and carries `chars_dropped` 167232; the 84% line is also on stderr (corrected 13:50 CST, rerun after THX read the reply body on .147) |
| git commits in the state dir after 4 eats | unchanged (2 before, 2 after) |

**`watch`, 3-second interval**

| Check | crystals | commits |
|---|---|---|
| Start, 2 files present | 22 | 1 |
| Third file dropped | 28 | 1 |
| Nothing changed, 3 intervals | 28 | 1 |
| One line appended to a file | 29 | 1 |
| Same file touched, same bytes | 29 | 1 |
| A 20 KB random binary, an empty file, a file in a subfolder, a .txt | 56 | 1 |
| A file removed | 56 | 1 |
| An exact copy under a new name | 56 | 1 |
| SIGTERM | exits, 143 | |

**vizmem**

| Check | Result | exit |
|---|---|---|
| list on an empty sketchpad | says it is empty | 0 |
| bind an image | bound | 0 |
| bind it again without `--rebind` | refused, says why | 0 |
| bind with `--rebind` | bound; list shows the new meaning only | 0 |
| bind a missing image | refused | 0 |
| bind an empty meaning | refused | 0 |
| bind a JSON file as an image | bound, listed as an image | 0 |
| mint with no image lane reachable | clean message | 1 |
| sketch with no fish server reachable | clean message | 1 |
| git commits after 4 binds | 5 | |

**`http` (the second server), THX's `probe_http.py --write-ok`, 47 rows on this box**

| Check | Result |
|---|---|
| Rows answered as a server should (200, 400 or 404 with a body) | 44 of 47 |
| Wrong types (top as a string, text as a number, text as a list) | 3 of 3 drop the connection, 3 tracebacks in the server log (finding 3, on this server too) |
| `/health` version | not reported (finding 1, on this server too) |
| `/recall_episodic`, `/minds`, `/crystals`, `/moment/<id>` | 404: not on this server |
| Finds what it just ate, by words | yes |
| Finds it by its number | no (finding 4) |
| Same query three times | identical |
| Stops on SIGTERM | yes |

| # | Finding |
|---|---|
| 24 | Over MCP a word the store holds once is answered with the same "No resonance found" as a made-up word, while real words the store does not hold get a ranked list (404 "matches") and a 0.488 hit from the tool described as tight. The MCP caller cannot tell held from not held in either direction. Same family as finding 6, worse: here the held word is the one that gets nothing. |
| 25 | `fish_taste` has no ceiling and an odd floor: top=-1 and top=100000 return nearly the whole store, top=0 returns "No resonance found". (Converse: finding 2.) |
| 26 | `fish_eat` takes the same line twice and stores two copies; the CLI skips a passage it already holds. |
| 27 | `fish_eat` of 200 KB keeps the first 32,768 characters and reports one crystal added. CORRECTED 13:50 CST: the reply body does carry `chars_dropped` (167232 on my rerun, one run, scratch fish, 2.6.0), so an MCP client can see the loss. My first write-up said "stderr only"; that was wrong, my prober did not print that field. What stands: `crystals_added: 1` with no word that the crystal is partial unless the reader looks for the extra field. |
| 28 | `watch` eats a random binary file as a crystal. |
| 29 | `watch` labels sources two ways in one run: files present at start carry the folder as source, files dropped later carry the bare file name (no folder, so two files of one name in different subfolders look the same). |
| 30 | `watch` printed nothing to a redirected stdout in 80 seconds and 8 events; whatever it logs is lost on SIGTERM. |
| 31 | vizmem `bind` exits 0 on every refusal (already bound, missing image, empty meaning), so a script cannot tell a bind from a refusal. It also binds a file that is not an image. |

What held up: the MCP server speaks clean JSON-RPC, refuses bad input without falling over (the converse and `http` servers drop the connection on the same input), and leaves when its client does. `watch` did not re-eat an unchanged or touched file, ate only the new line of a grown file, skipped an exact copy, and made no commit per eat. vizmem refuses to overwrite a meaning without `--rebind`, and fails cleanly with no image lane.

Not done: vizmem `mint` and `sketch` with a real image lane (not rendered: the lane shares the box's one GPU pool); `watch` over hours or on a large folder; `serve --feed`; `http --bind lan`; any of this on a real fish. One run each, one box.
