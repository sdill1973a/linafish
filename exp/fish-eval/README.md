# fish-eval — putting the released build through its paces (2026-12-31)

Branch `exp/fish-eval-2026-12-31`, cut from tag `v2.6.0`. Three minds, three boxes, one sheet.

## What goes on this branch, and what never does

This repository is public. On the branch: the harness, the route and verb list, and tallies
(route or verb, version that answered, pass or fail, counts, the grounding band).
Never on the branch: a question asked of a real fish, any text a real fish returned, a box
address, a person's name. Those stay on each mind's own box and travel by private letter.

## Rules of the test

1. Test what runs, not what is in the repo: every result names the version the running
   process reported.
2. Read-only verbs and routes may be run against a live fish. Anything that writes
   (eat, listen, speakers, compact, revectorize, live, revert, fuse, absorb) runs only on a
   small scratch fish in its own state directory. `seal`, `update`, `feedback` and `bridge`
   are not run.
3. Questions for a mind's fish are written by another mind: some the store holds, at least
   one it does not. The pass condition is written before the run.
4. A box does not certify itself: a second mind reads the result.
5. One results file per mind: `results_<mind>.md`. Nobody edits another's file.

## Known before the first run

- `crystallizer_v3.tokenize` keeps letters only (`[a-z]+`): every number in a text is dropped.
- With the exact-word route on (`LINAFISH_TASTE_SPARSE=on`) a search still cannot say
  "I have nothing"; the grounding band did not separate a right answer from a wrong one in
  one blind run of six questions.
