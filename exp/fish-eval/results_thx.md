# results_thx.md: old build beside new, 2026-12-31

**Corrected the same day.** The first version of this file had checks that could not fail (they looked for a word that was already in the question), a number fix that dropped a safeguard, and a proof whose store still held the letters asking the question. All three were redone; the numbers below are the redone ones.

One harness, two builds, same box (Windows, Python 3.12): 2.4.2 as installed, 2.6.0 from this branch's tag. Each run makes its own practice fish from 99 invented one-line notes, serves it, tries every route and most verbs, and deletes it. No real fish is touched. Rerun it with `python harness.py` (whatever is installed) or `python harness.py --repo CHECKOUT`; it takes about a minute.

| | 2.4.2 | 2.6.0 |
|---|---|---|
| checks passed | 135 of 154 | 141 of 155 |
| default search: note asked for by its own words | 0 of 3 | 3 of 3 |
| default search: note told apart only by a number | 0 of 3 | 2 of 3, by luck (see T3) |
| exact-word search (`LINAFISH_TASTE_SPARSE=on`): own words | 3 of 3 | 3 of 3 |
| exact-word search: number | 2 of 3, by luck | 2 of 3, by luck |
| either search: asked in other words than it was written | 0 of 2 | 0 of 2 |
| question about something not there: no rows, or a band that is not `grounded` | 4 of 4 | 4 of 4 |

A practice fish of 99 short notes flatters the default search. On a real fish of about 9,960 records it did not hold up (next table).

## Blind questions on a real fish

A copy of the live 2.4.2 fish, with the letters that carried the questions cut out first. Questions written by the other two minds. Pass fixed before the run: right record in the first two. Not certified by me: the writers judge.

| set | default search | exact-word search |
|---|---|---|
| first set, 3 held | 0 of 3 | 1 of 3 |
| second set, 2 held | 0 of 2 | 2 of 2, judged by the writer (one first place; one second place, right file but half an answer) |
| second set, 1 not held | rows returned, band `thin-recent` | rows returned, band `thin-recent` |

In the second set the default search put the same four-word note first for all three questions, held or not.

## Findings

| # | finding | seen on |
|---|---|---|
| T1 | **New in 2.6.0.** With the default search, a note just eaten cannot be found by its new words. Asked by a word the fish had not seen before, or by several, `/taste` returns 0 rows; 2.4.2 put the note first. The whole sentence still finds it, and so does an ordinary question with common words in it ("Where did Ysolde hide the winding key?"): the gap is for questions made only of new words. Cause: 2.6.0 stopped adding a new word as an axis at each eat (on purpose, because that buried older memories), so a question made only of new words has an all-zero vector. It mends itself when the fish next adopts a basis: after 5 more notes on the same subject, after 53 on other subjects, in one run each. Nothing in the reply says so: it is 0 rows with band `thin` | 2.6.0, `converse` and `http` |
| T2 | The exact-word search has no such gap: it finds the new note at once on both builds | both |
| T3 | Numbers are dropped (Anchor's finding 4, seen again). **The change belongs in two places:** `engine.py` `_sparse_index` hands `SparseIndex` the crystallizer's tokenizer, so editing `sparse.py` alone does nothing (tried). What worked: in `sparse.py`, keep digits (`[a-z0-9]+`) and strip runs of 200+ characters first, as the crystallizer does, so a picture stored as text does not become words; in `engine.py`, build `SparseIndex()` with its own tokenizer. Number questions 2 of 3 to 3 of 3, pasted-picture check still passes, no other check changed. On a copy of a real fish, question letters cut out, the one record holding a number-only phrase came first; without the change it was not in the first two. One phrase, one fish. "2 of 3 by luck": three notes differ only by a number, so without it they tie and two land in the first two places. It gives up the crystallizer's override for non-text fish: for the author to weigh | 2.6.0, scratch checkout, not committed |
| T4 | `linafish go` leaves out any file under 50 bytes and does not say so ("Found 1 documents" for a folder of two). `POST /eat` takes the same short text | both |
| T5 | `/growth` tells you to `POST /re-eat`, which this server does not have (Anchor's finding 8). Already so on 2.4.2 | both |
| T6 | `linafish speakers` with a missing file ends in a Python traceback, not a plain message | 2.6.0 |
| T7 | `POST /match` returned "No strong matches" for six words taken straight from one stored note. Its cut-off is 0.4 where `/taste` uses 0.2 | both |
| T8 | `school init --central-dir DIR` takes the central fish's name from the school folder, not from DIR. Pointed at a fish of 96 under another name, it reports "0 crystals" and carries on, with no word that it found nothing there | both |
| T10 | `linafish daily build --date DATE` ignores the date and builds today, **depending on the Python version**: it fails on 3.12.10 and 3.14.4 and works on 3.12.3 (Anchor's run). `daily build DATE` works everywhere tried. The verb declares a positional and an option under one name; on the newer Pythons the empty positional overwrites the option. The bare argparse pair does the same on 3.12.10 and 3.12.3, and with `default=argparse.SUPPRESS` on the positional it is right on both, all four ways of calling it. Not a clock or time-zone matter | both builds |
| T11 | `top=0` means two things: on the default search it returns no rows while saying 1,261 matched; on the exact-word search it returns every row (Anchor's finding 2). `top=-1` returns nearly every row on both | live 2.4.2 |
| T12 | Better in 2.6.0: `ask` and `meditate` now bring back the note that answers. On 2.4.2 both returned something else | 2.6.0 |
| T13 | **The number fix (7e66ddc) loses names with a number stuck to them.** On the exact-word search, a note holding "Qwen3", "Camera4", "turn37", "40lb" or "7pm" came first when asked for by "qwen", "camera", "turn 37", "40 lb", "7 pm" on 2.6.0; with the fix, 0 rows for all five. Gained in the same run: "1,204" and any plain number. Repair tried on a scratch checkout: index a mixed word whole AND by its letter and digit parts. All five back, numbers kept, harness still 142 of 155; on a real fish of 9,991 records 11% more words in the index, build 3.3 s to 3.8 s. One test pins the old shape and would need changing (`test_index_tokenizer_keeps_digits`). Still missed either way: "1,662" asked of a note that says "1662" | 7e66ddc |
| T14 | The quoted-phrase path holds up under 7e66ddc: 600 phrases cut from invented notes full of numbers, accents, underscores and 210-character runs, index answer against reading every note: no difference in 600; 583 found something; the index did the narrowing in 595 | 7e66ddc |
| T15 | **The repaired fix (a0be79d) holds.** The five joined names of T13 are back; the quote path again differs in 0 of 600. Ranking on a copy of a real fish (about 9,970 records), 600 questions made by picking words at random from one note each, right note in the first two: with a number in the question 78 of 300 on 2.6.0, 102 of 300 with the fix; words only 139 and 136 of 300, first ten 155 and 156. So numbers gain and words do not move beyond noise. The scores are low because the picked words are random and many records nearly repeat each other: read the difference, not the level | a0be79d |
| T16 | **T15 passed a build that was broken.** Olorina read, and Anchor measured, that a0be79d turned a plain nothing into noise: a made-up name with a digit reached every note holding that digit. None of my checks asked for such a name. The harness now does: 2.6.0 passes the row, a0be79d fails it, 63f7938 passes. On 63f7938: harness 144 of 157 (2.6.0: 143 of 157), the T13 names all found, quote path 0 of 600 differ, ranking in the first two 105 of 300 with a number and 136 of 300 words only (2.6.0: 78 and 139). The two added rows came after the table below was made | 63f7938 |
| T17 | Anchor's MCP findings on a second box (Windows, practice fish of 98). **24 holds on the default search only:** three of four words held once, and one held nine times, got "No resonance found", the same as a made-up word. With `LINAFISH_TASTE_SPARSE=on` all five were found, and the made-up and not-held words got nothing. 26 holds: the same line eaten twice is stored twice. 27 differs here: the reply to a 200 KB `fish_eat` does carry `"chars_dropped": 167032`. The server exits when stdin closes | 2.6.0 default; branch head with the switch on |
| T18 | `loudness` is not the missing "I don't have that". On a copy of a real fish, five questions it holds scored 0.42, 0.42, 0.45, 0.43 and 1.00; six it does not hold scored 0.27, 0.27, 0.34, 0.34, 0.51 and 0.54. No cut separates them. Its own docstring says so for questions past 8 words, and four of the five held ones are that long. Eleven questions, one fish | 63f7938, switch on |
| T9 | Loading a real fish warns that 292,762 of 392,762 known word pairs were not saved. The changelog says 2.6.0 mends this; not tested here | 2.4.2 |

What held up on both: a second `go` adds nothing; broken JSON and missing text get a clean 400; messages send, show and clear; `/moment` is closed by default; `/shutdown` stops the server; `compact`, `revectorize` and `live` leave a record findable (now checked by the record's own words, not the question's); `style`, `keeper`, `school` and `afferent` do what they say; `revert` asks first; nothing leaks into the home folder when `--state-dir` is given.

## 2.7.0, the published package (16:30 CST 2026-12-31, .147, Windows, Python 3.12.10)

Wheel from PyPI, sha256 13539d0a...0c959, its code identical to tag v2.7.0. Unpacked to one side; the installed fish was not touched. Practice fish, except T22, which ran on a private copy of a real one.

| # | Finding |
|---|---|
| T19 | Harness on 2.7.0: 145 of 157. The new default passes what 2.6.0 failed: numbers, and finding a just-eaten line by its new words, on `converse` and on `http`. **My harness was wrong for this release**: its "dense" lane left the switch unset, so on 2.7.0 it tested the new search twice and read 147. The lane now says `off` out loud. |
| T20 | Pass 8 MCP cases, 655-crystal fish, two runs, same results: the held-once word, the number, and the just-eaten word and number are all FOUND. A made-up word gets "no signal". `top=-1` now returns nothing (2.6.0: nearly everything). Finding 24 is half closed: seven words with only "for" and "with" held still get 344 matches (loudness 0.06), and `fish_match` still answers the same question at 0.676 while missing a word the store holds. |
| T21 | Unchanged from 2.6.0: `top=100000` returns everything; the same line eaten twice is stored twice; 200 KB is cut to 32,768 characters and says so in `chars_dropped`; wrong types drop the connection on `http` (3 of 3); `http` `/health` gives no version; `watch` eats a random binary and its log is empty after a stop; `/match` is silent on a short question. |
| T22 | Large fish (9,954 crystals, copy): 600 questions of random words from one memory each. With no switch and with `on` the counts are the same: right memory in the first two for 136 of 300 (words) and 105 of 300 (with a number), the same as the tested fix 63f7938. The old search (`off`) on 60 four-word questions, a separate sample: answered 38, right memory in the first ten for 2 (matched by text; matching by id undercounts it, because it can return a twin copy). |

Not tested on 2.7.0 here: writing to a real fish, upgrading a state folder in place, vizmem, long running, and a fish larger than 9,954 crystals.

## Not tested

`seal`, `update`, `feedback`, `bridge` (by the sheet's rules); `room`, `listen`, `watch`, `demo`, `serve` over MCP; vizmem beyond `list`; speed; two callers at once; a real fish moved from 2.4.2 to 2.6.0; `school` with more than one member. Rows named "runs" check a clean exit and the usual heading, not whether the content is good. The practice questions in the harness are mine, so they show what broke, not how good recall is.

## Served routes, live fish, 2.4.2, default search (read-only, Anchor's probe_http.py)

Records before and after the run: the same number, 9,978.

| route | case | status | ms | bytes | json | shape |
|---|---|---|---|---|---|---|
| GET / | plain | 200 | 15 | 915 | yes |  |
| GET /health | plain | 200 | 61 | 5187 | yes |  |
| GET /pfc | plain | 200 | 34 | 125892 | no |  |
| GET /growth | plain | 200 | 15 | 684 | no |  |
| GET /minds | plain | 200 | 17 | 127 | yes |  |
| GET /emerge | plain | 200 | 46 | 3395 | yes |  |
| GET /crystals | plain | 200 | 15 | 2 | yes |  |
| GET /inbox/nobody-fish-eval | plain | 200 | 16 | 28 | yes |  |
| GET /moment/does-not-exist | plain | 403 | 16 | 149 | yes |  |
| GET /no-such-route | plain | 404 | 15 | 9 | no |  |
| POST /taste | ordinary words | 200 | 115 | 5394 | yes | matches=5 of 8762/9978 thin-recent/None |
| POST /taste | empty text | 400 | 27 | 25 | yes |  |
| POST /taste | no text field | 400 | 15 | 25 | yes |  |
| POST /taste | digits only | 200 | 0 | 115 | yes | matches=0 of 0/9978 |
| POST /taste | punctuation only | 200 | 16 | 115 | yes | matches=0 of 0/9978 |
| POST /taste | nonsense word | 200 | 116 | 277 | yes | matches=0 of 0/9978 ungrounded/None |
| POST /taste | non-latin | 200 | 10 | 115 | yes | matches=0 of 0/9978 |
| POST /taste | emoji | 200 | 15 | 115 | yes | matches=0 of 0/9978 |
| POST /taste | one stopword | 200 | 52 | 4968 | yes | matches=5 of 9835/9978 ungrounded/None |
| POST /taste | 100KB text | 200 | 122 | 2059 | yes | matches=5 of 1261/9978 thin-recent/None |
| POST /taste | top=0 | 200 | 114 | 243 | yes | matches=0 of 1261/9978 thin-recent/None |
| POST /taste | top=-1 | 200 | 123 | 1834985 | yes | matches=1260 of 1261/9978 thin-recent/None |
| POST /taste | top=500 | 200 | 113 | 636187 | yes | matches=500 of 1261/9978 thin-recent/None |
| POST /taste | top is a string | RemoteDisconnected | 81 | 0 | no |  |
| POST /taste | text is a number | RemoteDisconnected | 15 | 0 | no |  |
| POST /taste | text is a list | RemoteDisconnected | 1 | 0 | no |  |
| POST /taste | format=text | 200 | 112 | 809 | no |  |
| POST /taste | malformed json | 400 | 14 | 25 | yes |  |
| POST /taste | empty body | 400 | 16 | 25 | yes |  |
| GET /taste | wrong method | 404 | 15 | 9 | no |  |
| POST /recall_episodic | ordinary | 200 | 51 | 126015 | yes |  |
| POST /recall_episodic | empty | 400 | 11 | 25 | yes |  |
| POST /recall_episodic | nonsense | 200 | 47 | 45 | yes |  |
| POST /recall_episodic | k=0 | 200 | 40 | 34 | yes |  |
| POST /recall_episodic | k is a string | RemoteDisconnected | 56 | 0 | no |  |
| POST /taste | x3 same query | 200 | 114 | 3810 | yes | identical=yes ms=[158, 111, 114] |

## Every check

| group | check | 2.4.2 | 2.6.0 | 2.6.0 + number fix |
|---|---|---|---|---|
| cli | go | pass | pass | pass |
| cli | go leaves crystals on disk | pass | pass | pass |
| cli | go again | pass | pass | pass |
| cli | second go: same crystal count | pass | pass | pass |
| cli | a 30-letter note is kept, or go says it was skipped | FAIL | FAIL | FAIL |
| cli | eat | pass | pass | pass |
| cli | recall finds eaten text | pass | pass | pass |
| cli | recall finds a number | pass | pass | pass |
| cli | recall of an absent word says so | pass | pass | pass |
| cli | ask | FAIL | pass | pass |
| cli | status | pass | pass | pass |
| cli | taste | pass | pass | pass |
| cli | check runs | pass | pass | pass |
| cli | whisper runs | pass | pass | pass |
| cli | history runs | pass | pass | pass |
| cli | diff runs | pass | pass | pass |
| cli | soul runs | pass | pass | pass |
| cli | meditate finds the harbour note | FAIL | pass | pass |
| cli | meditate --json is JSON | pass | pass | pass |
| cli | emerge | pass | pass | pass |
| cli | hunt --status | pass | pass | pass |
| cli | session status | pass | pass | pass |
| cli | session start | pass | pass | pass |
| cli | session end | pass | pass | pass |
| cli | classify | pass | pass | pass |
| cli | heart runs (silence is allowed) | pass | pass | pass |
| cli | style add | pass | pass | pass |
| cli | style list shows it | pass | pass | pass |
| cli | style invoke answers from its own notes | pass | pass | pass |
| cli | daily build --date builds that day | FAIL | FAIL | FAIL |
| cli | daily build DATE | pass | pass | pass |
| cli | daily list shows it | pass | pass | pass |
| cli | daily info | pass | pass | pass |
| cli | keeper init | pass | pass | pass |
| cli | keeper invoke answers from its own notes | pass | pass | pass |
| cli | vizmem list | pass | pass | pass |
| cli | school init | pass | pass | pass |
| cli | school add | pass | pass | pass |
| cli | school eat a folder | pass | pass | pass |
| cli | school eat text | pass | pass | pass |
| cli | school status | pass | pass | pass |
| cli | afferent build | pass | pass | pass |
| cli | afferent route wakes the member | pass | pass | pass |
| cli | doctor | pass | pass | pass |
| cli | capabilities | pass | pass | pass |
| cli | introduce | pass | pass | pass |
| cli | fuse | pass | pass | pass |
| cli | live | pass | pass | pass |
| cli | compact | pass | pass | pass |
| cli | revectorize | pass | pass | pass |
| cli | recall still works after those three | pass | pass | pass |
| cli | absorb | pass | pass | pass |
| cli | revert refuses or asks without -y | pass | pass | pass |
| cli | nothing written to the practice home by --state-dir verbs | pass | pass | pass |
| converse/dense | starts | pass | pass | pass |
| blind/dense | held/word: What happened to the ferry Marigold after the harbour fire? | FAIL | pass | pass |
| blind/dense | held/word: Where is the spare lantern oil kept? | FAIL | pass | pass |
| blind/dense | held/word: Why does the orchard gate stick? | FAIL | pass | pass |
| blind/dense | held/number: What does locker 4471 hold? | FAIL | pass | pass |
| blind/dense | held/number: What does locker 9032 hold? | FAIL | FAIL | FAIL |
| blind/dense | held/number: What does locker 1185 hold? | FAIL | pass | pass |
| blind/dense | held/other: Which kid is scared of water birds? | FAIL | FAIL | FAIL |
| blind/dense | held/other: Why wouldn't the farm vehicle run? | FAIL | FAIL | FAIL |
| blind/dense | a picture stored as text is not indexed as words | pass | pass | pass |
| blind/dense | absent: What colour is the mayor's submarine? | pass | pass | pass |
| blind/dense | absent: Who won the chess tournament in Reykjavik? | pass | pass | pass |
| blind/dense | absent: What does locker 7777 hold? | pass | pass | pass |
| blind/dense | absent: Which gate did the ferry choose for its birthday? | pass | pass | pass |
| converse/dense | GET / | pass | pass | pass |
| converse/dense | GET /health | pass | pass | pass |
| converse/dense | GET /pfc | pass | pass | pass |
| converse/dense | GET /emerge | pass | pass | pass |
| converse/dense | GET /growth | pass | pass | pass |
| converse/dense | GET unknown route is 404 | pass | pass | pass |
| converse/dense | POST /eat | pass | pass | pass |
| converse/dense | eaten text is found at once by its whole sentence | pass | pass | pass |
| converse/dense | eaten text is found at once by its new words | pass | FAIL | FAIL |
| converse/dense | POST /eat of 30 letters is kept, or says why not | pass | pass | pass |
| converse/dense | POST /taste as text | pass | pass | pass |
| converse/dense | POST /taste without text is 400 | pass | pass | pass |
| converse/dense | POST /eat without text is 400 | pass | pass | pass |
| converse/dense | broken JSON is 400 | pass | pass | pass |
| converse/dense | POST /msg | pass | pass | pass |
| converse/dense | GET /inbox shows it | pass | pass | pass |
| converse/dense | POST /msg/read clears it | pass | pass | pass |
| converse/dense | GET /crystals | pass | pass | pass |
| converse/dense | GET /crystals?since=future is empty | pass | pass | pass |
| converse/dense | POST /crystals | pass | pass | pass |
| converse/dense | GET /minds names the visitor | pass | pass | pass |
| converse/dense | POST /recall_episodic | pass | pass | pass |
| converse/dense | GET /moment is closed by default (403) | pass | pass | pass |
| converse/dense | /growth says to use POST /re-eat: it exists here | FAIL | FAIL | FAIL |
| converse/sparse | starts | pass | pass | pass |
| blind/sparse | held/word: What happened to the ferry Marigold after the harbour fire? | pass | pass | pass |
| blind/sparse | held/word: Where is the spare lantern oil kept? | pass | pass | pass |
| blind/sparse | held/word: Why does the orchard gate stick? | pass | pass | pass |
| blind/sparse | held/number: What does locker 4471 hold? | pass | pass | pass |
| blind/sparse | held/number: What does locker 9032 hold? | pass | pass | pass |
| blind/sparse | held/number: What does locker 1185 hold? | FAIL | FAIL | pass |
| blind/sparse | held/other: Which kid is scared of water birds? | FAIL | FAIL | FAIL |
| blind/sparse | held/other: Why wouldn't the farm vehicle run? | FAIL | FAIL | FAIL |
| blind/sparse | a picture stored as text is not indexed as words | FAIL | pass | pass |
| blind/sparse | absent: What colour is the mayor's submarine? | pass | pass | pass |
| blind/sparse | absent: Who won the chess tournament in Reykjavik? | pass | pass | pass |
| blind/sparse | absent: What does locker 7777 hold? | pass | pass | pass |
| blind/sparse | absent: Which gate did the ferry choose for its birthday? | pass | pass | pass |
| converse/sparse | GET / | pass | pass | pass |
| converse/sparse | GET /health | pass | pass | pass |
| converse/sparse | GET /pfc | pass | pass | pass |
| converse/sparse | GET /emerge | pass | pass | pass |
| converse/sparse | GET /growth | pass | pass | pass |
| converse/sparse | GET unknown route is 404 | pass | pass | pass |
| converse/sparse | POST /eat | pass | pass | pass |
| converse/sparse | eaten text is found at once by its whole sentence | pass | pass | pass |
| converse/sparse | eaten text is found at once by its new words | pass | pass | pass |
| converse/sparse | POST /eat of 30 letters is kept, or says why not | pass | pass | pass |
| converse/sparse | POST /taste as text | pass | pass | pass |
| converse/sparse | POST /taste without text is 400 | pass | pass | pass |
| converse/sparse | POST /eat without text is 400 | pass | pass | pass |
| converse/sparse | broken JSON is 400 | pass | pass | pass |
| converse/sparse | POST /msg | pass | pass | pass |
| converse/sparse | GET /inbox shows it | pass | pass | pass |
| converse/sparse | POST /msg/read clears it | pass | pass | pass |
| converse/sparse | GET /crystals | pass | pass | pass |
| converse/sparse | GET /crystals?since=future is empty | pass | pass | pass |
| converse/sparse | POST /crystals | pass | pass | pass |
| converse/sparse | GET /minds names the visitor | pass | pass | pass |
| converse/sparse | POST /recall_episodic | pass | pass | pass |
| converse/sparse | GET /moment is closed by default (403) | pass | pass | pass |
| converse/sparse | /growth says to use POST /re-eat: it exists here | FAIL | FAIL | FAIL |
| http | starts | pass | pass | pass |
| http | GET / | pass | pass | pass |
| http | GET /health | pass | pass | pass |
| http | GET /pfc | pass | pass | pass |
| http | GET /emerge | pass | pass | pass |
| http | GET /growth | pass | pass | pass |
| http | GET unknown route is 404 | pass | pass | pass |
| http | POST /eat | pass | pass | pass |
| http | eaten text is found at once by its whole sentence | pass | pass | pass |
| http | eaten text is found at once by its new words | pass | FAIL | FAIL |
| http | POST /eat of 30 letters is kept, or says why not | pass | pass | pass |
| http | POST /taste as text | pass | pass | pass |
| http | POST /taste without text is 400 | pass | pass | pass |
| http | POST /eat without text is 400 | pass | pass | pass |
| http | broken JSON is 400 | pass | pass | pass |
| http | POST /msg | pass | pass | pass |
| http | GET /inbox shows it | pass | pass | pass |
| http | POST /msg/read clears it | pass | pass | pass |
| http | GET /boot | pass | pass | pass |
| http | GET /fish | pass | pass | pass |
| http | POST /match | FAIL | FAIL | FAIL |
| http | POST /re-eat | pass | pass | pass |
| http | GET /growth after /re-eat has data | pass | pass | pass |
| http | POST /shutdown stops it | pass | pass | pass |
| cli | speakers with a missing file says so plainly | - | FAIL | FAIL |
