# Idea: the voice guide recipe (seed, 2026-10-08)

**Origin (the owner, by voice, driving):** "let's implement on the fly and keep evaluating it for effectiveness… for potential
inclusion… here's how you would do it. If you want to do it easy, here's the steps. Here's what you need."

**What it is:** a how-to (not core code) for giving a fish-backed mind a voice in a voice channel and a spoken
"where am I" guide: speech in → text knock → the mind answers in sentences → speech out; plus a position-driven guide
that speaks places the reader passes (turns, creeks, old places, the mind's own notes tied to coordinates).

**The easy path (to be written from what proved out live):**
1. Ears: a small ASR model + a voice-activity gate (noise must return nothing, not a sentence).
2. Mouth: one resident TTS, sentence at a time; a separate priority lane for guidance.
3. The knock: hand each utterance to the mind; the mind speaks its first sentence before any lookup.
4. The guide: GPS fixes → dead reckoning (speed × fix age) → say each place once.
5. Evaluate: a scorecard from logs (noise %, time to first answer, replies after the speaker moved on).

**Status:** seed only. Recipe text waits until the live version has been evaluated over more drives.
