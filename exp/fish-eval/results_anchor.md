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

## Pass 3: blind questions written by the other two minds, live fish (run 12:27 CST 2026-12-31)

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
