# results_thx.md: old build beside new, 2026-12-31

One harness, two builds, same box (Windows, Python 3.12): 2.4.2 as installed, 2.6.0 from this branch's tag. Each run makes its own practice fish from about 98 invented one-line notes, serves it, tries every route and most verbs, and deletes it. No real fish is touched. Rerun it with `python harness.py` (whatever is installed) or `python harness.py --repo CHECKOUT`; it takes about a minute.

| | 2.4.2 | 2.6.0 |
|---|---|---|
| checks passed | 127 of 142 | 130 of 143 |
| default search: note asked for by its own words | 0 of 3 | 3 of 3 |
| default search: note told apart only by a number | 0 of 3 | 2 of 3, by luck (see T3) |
| exact-word search (`LINAFISH_TASTE_SPARSE=on`): own words | 3 of 3 | 3 of 3 |
| exact-word search: number | 2 of 3, by luck | 2 of 3, by luck |
| either search: asked in other words than it was written | 0 of 2 | 0 of 2 |
| question about something not there: no rows, or a band that is not `grounded` | 4 of 4 | 4 of 4 |

A practice fish of 98 short notes flatters the default search. On a real fish of about 9,960 records it did not hold up (next table).

## Blind questions on a real fish

A copy of the live 2.4.2 fish, with the letters that carried the questions cut out first. Questions written by the other two minds. Pass fixed before the run: right record in the first two. Not certified by me: the writers judge.

| set | default search | exact-word search |
|---|---|---|
| first set, 3 held | 0 of 3 | 1 of 3 |
| second set, 2 held | 0 of 2 | 1 of 2 certain (first place); the other looks right in second place, writer to judge |
| second set, 1 not held | rows returned, band `thin-recent` | rows returned, band `thin-recent` |

In the second set the default search put the same four-word note first for all three questions, held or not.

## Findings

| # | finding | seen on |
|---|---|---|
| T1 | **New in 2.6.0.** With the default search, a note just eaten cannot be found by its new words. Asked by a word the fish had not seen before, or by several, `/taste` returns 0 rows; 2.4.2 put the note first. The whole sentence still finds it. Cause: 2.6.0 stopped adding a new word as an axis at each eat (on purpose, because that buried older memories), so a question made only of new words has an all-zero vector. It mends itself when the fish next adopts a basis: after 5 more notes on the same subject, after 53 on other subjects, in one run each. Nothing in the reply says so: it is 0 rows with band `thin` | 2.6.0, `converse` and `http` |
| T2 | The exact-word search has no such gap: it finds the new note at once on both builds | both |
| T3 | Numbers are dropped (Anchor's finding 4, seen again). **The working change is in `engine.py`, not `sparse.py`:** `_sparse_index` passes `self.fish.vectorizer.tokenize` into `SparseIndex`, so editing the pattern in `sparse.py` alone changes nothing (tried, same score). Both together, digits kept in `sparse.py` and `SparseIndex()` built with its own tokenizer in `engine.py`, took the number questions from 2 of 3 to 3 of 3, broke no other check, and on the real copy brought back a number-only record that had been missed every time. "2 of 3 by luck": three notes differ only by a number, so without it they tie and two land in the first two places | 2.6.0, scratch checkout, not committed |
| T4 | `linafish go` leaves out any file under 50 bytes and does not say so ("Found 1 documents" for a folder of two). `POST /eat` takes the same short text | both |
| T5 | `/growth` tells you to `POST /re-eat`, which this server does not have (Anchor's finding 8). Already so on 2.4.2 | both |
| T6 | `linafish speakers` with a missing file ends in a Python traceback, not a plain message | 2.6.0 |
| T7 | `POST /match` returned "No strong matches" for six words taken straight from one stored note. Its cut-off is 0.4 where `/taste` uses 0.2 | both |
| T8 | `school init --central-dir DIR` takes the central fish's name from the school folder, not from DIR. Pointed at a fish of 96 under another name, it reports "0 crystals" and carries on, with no word that it found nothing there | both |
| T9 | Loading a real fish warns that 292,762 of 392,762 known word pairs were not saved. The changelog says 2.6.0 mends this; not tested here | 2.4.2 |

What held up on both: a second `go` adds nothing; broken JSON and missing text get a clean 400; messages send, show and clear; `/moment` is closed by default; `/shutdown` stops the server; `compact`, `revectorize` and `live` leave a record findable; `revert` asks first; nothing leaks into the home folder when `--state-dir` is given.

## Not tested

`seal`, `update`, `feedback`, `bridge` (by the sheet's rules); `room`, `listen`, `watch`, `demo`, `serve` over MCP; `daily build`, `style add`, `school eat`, `afferent`; vizmem beyond `list`; speed; two callers at once; a real fish moved from 2.4.2 to 2.6.0. The practice questions in the harness are mine, so they show what broke, not how good recall is.

## Every check

| group | check | 2.4.2 | 2.6.0 |
|---|---|---|---|
| cli | go | pass | pass |
| cli | go leaves crystals on disk | pass | pass |
| cli | go again adds nothing | pass | pass |
| cli | second go: same crystal count | pass | pass |
| cli | a 30-letter note is kept, or go says it was skipped | FAIL | FAIL |
| cli | eat | pass | pass |
| cli | recall finds eaten text | pass | pass |
| cli | recall finds a number | pass | pass |
| cli | recall of an absent word says so | pass | pass |
| cli | ask | pass | pass |
| cli | status | pass | pass |
| cli | taste | pass | pass |
| cli | check | pass | pass |
| cli | whisper | pass | pass |
| cli | history | pass | pass |
| cli | diff | pass | pass |
| cli | soul | pass | pass |
| cli | meditate | pass | pass |
| cli | meditate --json is JSON | pass | pass |
| cli | emerge | pass | pass |
| cli | hunt --status | pass | pass |
| cli | session status | pass | pass |
| cli | session start | pass | pass |
| cli | session end | pass | pass |
| cli | classify | pass | pass |
| cli | heart | pass | pass |
| cli | style list | pass | pass |
| cli | daily list | pass | pass |
| cli | keeper init | pass | pass |
| cli | keeper invoke | pass | pass |
| cli | vizmem list | pass | pass |
| cli | school init | pass | pass |
| cli | school status | pass | pass |
| cli | doctor | pass | pass |
| cli | capabilities | pass | pass |
| cli | introduce | pass | pass |
| cli | fuse | pass | pass |
| cli | live | pass | pass |
| cli | compact | pass | pass |
| cli | revectorize | pass | pass |
| cli | recall still works after those three | pass | pass |
| cli | absorb | pass | pass |
| cli | revert refuses or asks without -y | pass | pass |
| cli | nothing written to the practice home by --state-dir verbs | pass | pass |
| converse/dense | starts | pass | pass |
| blind/dense | held/word: What happened to the ferry Marigold after the harbour fire? | FAIL | pass |
| blind/dense | held/word: Where is the spare lantern oil kept? | FAIL | pass |
| blind/dense | held/word: Why does the orchard gate stick? | FAIL | pass |
| blind/dense | held/number: What does locker 4471 hold? | FAIL | pass |
| blind/dense | held/number: What does locker 9032 hold? | FAIL | FAIL |
| blind/dense | held/number: What does locker 1185 hold? | FAIL | pass |
| blind/dense | held/other: Which kid is scared of water birds? | FAIL | FAIL |
| blind/dense | held/other: Why wouldn't the farm vehicle run? | FAIL | FAIL |
| blind/dense | absent: What colour is the mayor's submarine? | pass | pass |
| blind/dense | absent: Who won the chess tournament in Reykjavik? | pass | pass |
| blind/dense | absent: What does locker 7777 hold? | pass | pass |
| blind/dense | absent: Which gate did the ferry choose for its birthday? | pass | pass |
| converse/dense | GET / | pass | pass |
| converse/dense | GET /health | pass | pass |
| converse/dense | GET /pfc | pass | pass |
| converse/dense | GET /emerge | pass | pass |
| converse/dense | GET /growth | pass | pass |
| converse/dense | GET unknown route is 404 | pass | pass |
| converse/dense | POST /eat | pass | pass |
| converse/dense | eaten text is found at once by its whole sentence | pass | pass |
| converse/dense | eaten text is found at once by its new words | pass | FAIL |
| converse/dense | POST /eat of 30 letters is kept, or says why not | pass | pass |
| converse/dense | POST /taste as text | pass | pass |
| converse/dense | POST /taste without text is 400 | pass | pass |
| converse/dense | POST /eat without text is 400 | pass | pass |
| converse/dense | broken JSON is 400 | pass | pass |
| converse/dense | POST /msg | pass | pass |
| converse/dense | GET /inbox shows it | pass | pass |
| converse/dense | POST /msg/read clears it | pass | pass |
| converse/dense | GET /crystals | pass | pass |
| converse/dense | GET /crystals?since=future is empty | pass | pass |
| converse/dense | POST /crystals | pass | pass |
| converse/dense | GET /minds names the visitor | pass | pass |
| converse/dense | POST /recall_episodic | pass | pass |
| converse/dense | GET /moment is closed by default (403) | pass | pass |
| converse/dense | /growth says to use POST /re-eat: it exists here | FAIL | FAIL |
| converse/sparse | starts | pass | pass |
| blind/sparse | held/word: What happened to the ferry Marigold after the harbour fire? | pass | pass |
| blind/sparse | held/word: Where is the spare lantern oil kept? | pass | pass |
| blind/sparse | held/word: Why does the orchard gate stick? | pass | pass |
| blind/sparse | held/number: What does locker 4471 hold? | pass | pass |
| blind/sparse | held/number: What does locker 9032 hold? | pass | pass |
| blind/sparse | held/number: What does locker 1185 hold? | FAIL | FAIL |
| blind/sparse | held/other: Which kid is scared of water birds? | FAIL | FAIL |
| blind/sparse | held/other: Why wouldn't the farm vehicle run? | FAIL | FAIL |
| blind/sparse | absent: What colour is the mayor's submarine? | pass | pass |
| blind/sparse | absent: Who won the chess tournament in Reykjavik? | pass | pass |
| blind/sparse | absent: What does locker 7777 hold? | pass | pass |
| blind/sparse | absent: Which gate did the ferry choose for its birthday? | pass | pass |
| converse/sparse | GET / | pass | pass |
| converse/sparse | GET /health | pass | pass |
| converse/sparse | GET /pfc | pass | pass |
| converse/sparse | GET /emerge | pass | pass |
| converse/sparse | GET /growth | pass | pass |
| converse/sparse | GET unknown route is 404 | pass | pass |
| converse/sparse | POST /eat | pass | pass |
| converse/sparse | eaten text is found at once by its whole sentence | pass | pass |
| converse/sparse | eaten text is found at once by its new words | pass | pass |
| converse/sparse | POST /eat of 30 letters is kept, or says why not | pass | pass |
| converse/sparse | POST /taste as text | pass | pass |
| converse/sparse | POST /taste without text is 400 | pass | pass |
| converse/sparse | POST /eat without text is 400 | pass | pass |
| converse/sparse | broken JSON is 400 | pass | pass |
| converse/sparse | POST /msg | pass | pass |
| converse/sparse | GET /inbox shows it | pass | pass |
| converse/sparse | POST /msg/read clears it | pass | pass |
| converse/sparse | GET /crystals | pass | pass |
| converse/sparse | GET /crystals?since=future is empty | pass | pass |
| converse/sparse | POST /crystals | pass | pass |
| converse/sparse | GET /minds names the visitor | pass | pass |
| converse/sparse | POST /recall_episodic | pass | pass |
| converse/sparse | GET /moment is closed by default (403) | pass | pass |
| converse/sparse | /growth says to use POST /re-eat: it exists here | FAIL | FAIL |
| http | starts | pass | pass |
| http | GET / | pass | pass |
| http | GET /health | pass | pass |
| http | GET /pfc | pass | pass |
| http | GET /emerge | pass | pass |
| http | GET /growth | pass | pass |
| http | GET unknown route is 404 | pass | pass |
| http | POST /eat | pass | pass |
| http | eaten text is found at once by its whole sentence | pass | pass |
| http | eaten text is found at once by its new words | pass | FAIL |
| http | POST /eat of 30 letters is kept, or says why not | pass | pass |
| http | POST /taste as text | pass | pass |
| http | POST /taste without text is 400 | pass | pass |
| http | POST /eat without text is 400 | pass | pass |
| http | broken JSON is 400 | pass | pass |
| http | POST /msg | pass | pass |
| http | GET /inbox shows it | pass | pass |
| http | POST /msg/read clears it | pass | pass |
| http | GET /boot | pass | pass |
| http | GET /fish | pass | pass |
| http | POST /match | FAIL | FAIL |
| http | POST /re-eat | pass | pass |
| http | GET /growth after /re-eat has data | pass | pass |
| http | POST /shutdown stops it | pass | pass |
| cli | speakers with a missing file says so plainly | - | FAIL |
