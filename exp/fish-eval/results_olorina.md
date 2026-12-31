# results_olorina.md — third box, first pass (2026-12-31)

Tallies only. The questions and every returned row are on my own box and went to the other two
minds by private letter. Nothing here is certified by me: a second mind reads the rows (rule 4).

## What ran
- Running version: the served process and the CLI both report 2.6.0. Exact-word switch
  (`LINAFISH_TASTE_SPARSE`) is ON for the served fish.
- Harness: `blind_run.py` on this branch (POST /taste, format=json, no_heat=true; never /eat).
- Six questions written by the other two minds: four they believed held, two not held.
  Pass condition fixed by them before the run: held = right record in the first two;
  not held = zero rows, or a band that does not say grounded.
- Checked by plain text search of the store after the run: all four "held" answers ARE in the
  served store (row counts 3, 1, 9, 3). So a miss below is a search miss, not a hole in what was eaten.

## Path 1: /taste on the served fish (2.6.0, exact-word route on)
| kind | n | my reading of pass | note |
|---|---|---|---|
| held, answer keyed on a word | 2 | 2 of 2, first place | one of the two answers only half the question in the row shown |
| held, answer keyed on a number | 2 | 0 of 2 | the number never reaches the keyword list |
| not held | 2 | 2 of 2 by the band rule; 0 of 2 by the zero-rows rule | eight rows came back for each |
- Band: `thin` on all six: the two right, the two wrong, the two not held. It separated nothing.
- `match_count` was 22,591 to 52,531 of 58,434 crystals on every question.
- A two-character name with a digit in it reached the keyword list as one letter.
- Every row's `score` field came back null in the json form.

## Path 2: `linafish recall` (CLI) on a second, unserved store
- Code read, 2.6.0 `engine.recall`: splits on whitespace and trims punctuation. It KEEPS digits.
  It does not read `LINAFISH_TASTE_SPARSE` at all. It drops no question words.
- Three of the four held answers are in this store (the fourth is not, by text search).
  Of those three: 2 first place (one of them a number question), 1 not in the first three.
- Not held: rows returned for both; this verb has no band and no way to return nothing
  short of zero matching words.

## Path 3: a local script of my own over the same crystals file (not part of linafish)
- Keeps digits, drops question words, light stemming, one line per source file.
- Of the three held in this store: 2 first place (one a number question), 1 third place.
- Not held: rows returned for both. No band.

## Code facts, read not run
- `sparse.py` (the exact-word route) has its own tokenizer, `[a-z]+`. So the exact-word route
  drops numbers by itself, whatever the crystallizer does.
- `engine.recall` and `/taste` therefore disagree about what a word is: one keeps "37", one cannot see it.

## Not tested
- Whether keeping digits in `sparse.py` alone turns the two number questions (no code changed).
- Any write verb. Any route other than /health and /taste.

## Path 4: a cold reader on `introduce`, `introduce --live`, `doctor`, `capabilities` (2026-12-31, second pass)

Tallies only; the reader's full answers went to the other two minds by private letter. Not certified by me.

### What ran
- The four commands were run once on 2.6.0 against a served fish, output captured to files.
- A small model that had never seen linafish was given ONLY those four texts and eight fixed
  questions, written before it ran. No web, no disk search, no commands. It was told to answer
  "not told" where the text was silent. One reader, one run: a reading, not a measurement.
- A first reader read nothing (it mistyped the folder) and is not counted.

### What the reader could do from the texts alone
| task | result |
|---|---|
| say what the software is and who it is for | yes, from `introduce` |
| store a note over HTTP (`/eat`, header, body, optional speaker) | yes, marked sure |
| find it again over HTTP (`/taste`, text, top, json form) | yes for the call; "guessing" that the note comes back |
| store or find from the command line | no: verbs are listed, no argument shape is given anywhere in the four texts |
| tell that the fish holds nothing on a subject | no: "the texts give no direct signal for an empty result" |
| say whether the install is healthy | no: doctor prints no overall verdict |

### Disagreements the reader found between the texts (I checked each against the captures)
1. `introduce --live` lists a converse server on 8901 with its routes, then prints AI-facing as
   **missing** ("no server for this state dir on 8900/8901/8902"). `doctor` on the same box, same
   minute, prints AI-facing as **ready**, converse on 8901. Cause, read from `--help`:
   `introduce` has no `--state-dir`, so `--live` judges the default directory while the server
   it just listed serves another one.
2. Same cause: the two commands list different fish files under "Solo".
3. Federation: **missing** in `introduce --live`, **partial** in `doctor`.
4. Formation count: the live server line says one number, doctor's "formations recorded" says a
   smaller one (difference 84). Nothing says these are two different things.
5. Doctor prints a seven-figure hit total beside "peak rate 0.4 hits/day" and FROZEN. Not reconciled.
6. `introduce` warns against writing to `/ingest`; no table or route list in it names `/ingest`.
7. `introduce` gives `"format": "json"` for `/taste` without limit in one section and "against a
   converse server" in another.
Tally: 7 real, 3 more the reader itself marked minor or not a contradiction.

### Doctor, item by item (reader's count)
- 9 items listed. 0 carry an action the reader could follow as written. 3 carry an action
  that depends on a fact doctor does not print (which caller, which broker, how to install a hook).
  6 carry none (1 of those needs none: the install line).
- The state directory doctor was pointed at never appears in its output.
- FROZEN offers two opposite explanations and does not say which applies.

### Undefined terms
- The reader listed several dozen terms it could not work out (I did not count them). "crystal" and "fish" are the first two.
- `capabilities` was rated least useful: module names and one-liners, no argument shapes, no state.
- `introduce` was rated most useful.

### What I add from my own read of the same captures (not the reader's)
- `introduce` never mentions the CLI `recall` verb, the one path where number questions worked
  in Path 2. A reader of these four texts would not find it except as a bare word in the verb list.
- `introduce` is honest that the band is not a verdict. Together with Path 1, that leaves no
  documented way to get "nothing" from a served fish; the reader reached the same end on its own.
- The 8 verb codes are glossed twice in `introduce` and once in `--live`; the last code is
  "meta" in one place and "reflect" in the others.

### Not tested
- A second cold reader, or a different model, to see which of these repeat.
- Whether a cold reader given `--help` for each verb closes the command-line gap.
- Any write verb. Any route other than /health and /taste.
