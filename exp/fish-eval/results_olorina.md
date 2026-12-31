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
- The cold reader on `introduce`, `doctor`, `capabilities`: owed, not run yet.
