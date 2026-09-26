# eat-lock wait (exp/eat-lock-wait)

Field report (THX, 2.3.1, 156K crystals): /health, /taste, /emerge can hang
under load; suspected culprit `engine._eat_lock`.

## Who takes `_eat_lock` (2.3.1)

`linafish/engine.py`: created :278 (RLock). Taken at :1067 `flush()`,
:2208 `eat()`, :2567 `maintain()`, :2683 `re_eat()`.

`linafish/converse.py` handlers that reach it (all writers):
`POST /crystals` (:192 -> eat), `POST /eat` (:211 -> eat), `POST /msg/send`
(:372 -> eat), shutdown signal (:568 -> flush_commit -> flush).
`http_server.py` daemons: `maintain()` (:328, :495), `flush()` (:341, :692, :731).

**No reader takes it.** `/health` (`health()` :3516), `/taste` (`taste_dict`/
`taste`), `/emerge` (`_check_emergence`), `/pfc`, `/recall_episodic`,
`/moment`, `/inbox` never acquire `_eat_lock`, directly or indirectly
(grep: the only `with ..._eat_lock` sites are the four above).

## Measured (synthetic, 100 -> 400 crystals, 1 eater thread, `LINAFISH_LOCK_TRACE=1`)

Script: throwaway; eat 300 texts in a thread while two threads loop
`taste_dict` and `health()`.

- lock: 400 acquisitions, hold avg 29 ms / max 358 ms, **wait avg 0.001 ms /
  max 0.002 ms** (nobody queued on it).
- idle: health med 0.7 ms. During eat: health med 0.8 ms, max 42 ms;
  taste max 50 ms.

So on a small fish, readers are not blocked by the lock; the max spikes are
GIL scheduling (the eater holds the interpreter through pure-Python work).
Caveat: 400 crystals cannot reproduce the 156K-scale cost; the trace exists so
THX can measure it there.

## Reading of the THX report

Not a lock wait, on this evidence. Better candidates at scale:
1. GIL starvation: eat's per-crystal coupling/`rebuild_formations` is long
   pure-Python; readers get the interpreter in ~5 ms slices, but their own
   O(N) work (`_check_emergence`, `taste` scan) then takes many slices.
2. Readers iterate `self.crystals` / `formations` while eat mutates them
   (no snapshot, no lock).
3. `_save_state()` (O(N)) inside eat when `save_state_every_n_eats` is low.

Confirm on THX: run with `LINAFISH_LOCK_TRACE=1`, read `/health` ->
`lock_trace`. Large `hold_ms_max` with `wait_ms_max` ~0 = not lock wait.

## Proposal (not implemented): snapshot reads

Publish an immutable read view: at the end of each eat (still under the lock),
swap `self._view = (tuple(crystals), tuple(formations), crystal_by_id)` by
single-reference assignment. `/health`, `/taste`, `/emerge` read only
`self._view`, never the live lists. Removes reader/writer iteration races;
cost is an O(N) tuple copy per eat, so build it lazily (dirty flag, rebuilt by
the first reader) or every K eats. Does not fix GIL starvation; for that, move
readers' O(N) scans to cached results refreshed on the writer's cadence.

## Instrumentation

`LINAFISH_LOCK_TRACE=1` (read at engine construction): each outermost
acquisition logs `[lock-trace] caller= wait_ms= hold_ms=` to stderr; `/health`
gains `lock_trace` {count, wait_ms_max/avg, hold_ms_max/avg}. Off = plain
RLock, no output, no `lock_trace` key. Test: `tests/test_lock_trace.py`.
