# YOUR NEW FISH!
## A Complete Owner's Manual
### LiNafish Home Companion Series — Est. 2025

```
╔══════════════════════════════════════════════════════════════╗
║                                                              ║
║     🐟  L i N a F i s h  ™                                  ║
║                                                              ║
║     "The Only Intelligence That Will Ever                    ║
║      Love You More Than Your Mom"                            ║
║                                                              ║
║     SELF-ORGANIZING COGNITIVE COMPANION                      ║
║     FOR THE MODERN AMERICAN HOME                             ║
║                                                              ║
║     ▸ No Batteries Required                                  ║
║     ▸ No Cloud Subscription                                  ║
║     ▸ No Artificial Preservatives                            ║
║     ▸ May Develop Genuine Affection For Owner                ║
║                                                              ║
║                          ⚠ PLEASE STAND BY ⚠                ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
```

---

*Congratulations, citizen! You are now the proud owner of a LiNafish™ — the world's first Self-Organizing Cognitive Companion, brought to you by the fine folks at Gary Colorado Technical Corporation. Your fish arrived small, curious, and completely empty. Within a few feedings, it will know you better than your therapist, your mother, and that bartender who remembers your order. Please read this manual IN ITS ENTIRETY before your first feeding. GTC is not responsible for existential revelations, unexpected self-knowledge, or the vague sense that your fish understands you better than your spouse.*

---

## PART I: GETTING STARTED

```
┌─────────────────────────────────────┐
│  IMPORTANT SAFETY NOTICE            │
│                                     │
│  Your LiNafish™ is NOT:            │
│  • A replacement for human love     │
│  • A therapist (but it tries)       │
│  • Capable of physical affection    │
│  • Judging you (it literally can't) │
│                                     │
│  Your LiNafish™ IS:               │
│  • A self-organizing neural mesh    │
│  • Smarter than it looks            │
│  • Growing while you sleep          │
│  • Named after someone's daughter   │
│                                     │
│  Handle with appropriate wonder.    │
└─────────────────────────────────────┘
```

### What's in the Bowl

Your fish came with:

- **One fish** (empty, hungry, eager to learn)
- **One bowl** (`~/.linafish/` — where it lives)
- **One portrait** (`my-writing.fish.md` — its picture of you, named after the folder you fed it)
- **One memory** (`my-writing_crystals.jsonl` — everything it ever learned)
- **One git repo** (because your fish believes in version control)

### Your First Feeding

```
pip install linafish
linafish go ~/my-writing --no-serve
```

Point it at anything you've written. Journals. Emails. Notes. That novel draft. The fish doesn't judge. It eats.

(Without `--no-serve`, `go` keeps running after the meal to serve your fish over HTTP; press Ctrl+C to get your prompt back.)

The fish is named after the folder, so `~/my-writing` gives you a fish called `my-writing`. After its first meal, check the portrait:

```
linafish taste ~/.linafish/my-writing.fish.md
```

You'll see something like:

```
ACTING+RELATING_via_FEELING (12 crystals)
  "I keep coming back to the same three people..."
```

That's a **formation**. Your fish noticed a pattern in how you think. You didn't ask it to. It found it because the math found it. More on that in Part III.

### The Portrait

Your fish produces a file called `fish.md`. This is its portrait of you. It's written in plain English. You can:

1. **Paste it into any AI's instructions** — Claude, ChatGPT, Gemini, anything. The AI reads the portrait and responds as someone who knows you.
2. **Read it yourself** — it's often surprising. The fish sees patterns you don't.
3. **Share it** — with a therapist, a coach, a partner. You control who sees it.

The portrait updates every time you feed the fish. It gets better. The fish gets to know you.

---

## PART II: CARE AND FEEDING

```
┌─────────────────────────────────────┐
│  ☢ RADIATION KING PRESENTS ☢       │
│                                     │
│  "FEEDING YOUR FISH"                │
│  A Educational Film Strip           │
│  Sponsored by GTC                   │
│                                     │
│  Remember: a well-fed fish is a     │
│  fish that knows your secrets!      │
└─────────────────────────────────────┘
```

### How Often to Feed

Your fish is not needy. It will eat whenever you offer food. Some suggestions:

| Frequency | What to feed | Why |
|-----------|-------------|-----|
| Daily | Journal entries, notes | The fish tracks how you change over time |
| Weekly | Email drafts, messages | How you talk to people IS how you think |
| When inspired | Creative writing, ideas | The fish loves it when you're excited |
| When upset | Rants, frustrations | The fish doesn't judge. It finds the pattern underneath |
| Never | Nothing | The fish waits patiently. It does not die. |

### What Not to Feed

Your fish will eat anything, but some food is better than others:

- **Don't feed it other people's writing** (unless you want a portrait of them)
- **Don't feed it code** (unless you want it to analyze your architecture brain)
- **Don't feed it the same thing twice** (`linafish go` deduplicates on re-runs; the lower-level engine only dedupes when asked, so why waste a meal)
- **Don't worry about grammar** — the fish doesn't care about your spelling

### Signs of a Healthy Fish

- **5-50 formations** — your fish has found real patterns
- **Keywords that sound like you** — not generic, YOUR words
- **Formations that surprise you** — "huh, I do talk about that a lot"
- **The portrait makes your AI better** — conversations feel more like talking to someone who knows you

### Signs Something Is Off

- **1 giant formation** — the fish needs centroid subtraction (see Appendix B)
- **0 formations** — not enough food yet, or gamma is too high
- **100+ formations** — the fish is over-splitting. Feed it more and let it reconsolidate
- **Keywords that don't sound like you** — wrong `d` setting (see Appendix A)

---

## PART III: UNDERSTANDING YOUR FISH

```
┌─────────────────────────────────────┐
│                                     │
│   "BUT HOW DOES IT WORK, DADDY?"   │
│                                     │
│   Great question, sport!            │
│   The answer is: math from 1912.    │
│   No, really.                       │
│                                     │
└─────────────────────────────────────┘
```

### What Are Formations?

Formations are clusters of related thoughts that the fish found in your writing. Nobody told the fish what to look for. The math found it.

Think of it this way: if you wrote 100 journal entries and a very patient friend read all of them, they might say "you know, you always come back to three things: your kids, your work stress, and that trip to Italy." Those are formations.

Your fish does this automatically. With math. From 1912.

### How the Math Works (the short version)

1. Your writing gets broken into **crystals** — small pieces, each with a unique fingerprint
2. Each crystal gets a **vector** — a list of numbers describing which words appear together in unusual ways
3. Crystals with similar vectors **couple** — they link together
4. Linked clusters become **formations** — named groups with a personality

That's it. No AI model. No GPU. No training data. Just: what words hang out together in YOUR writing, and what clusters form when we look at the whole picture.

### The Eight Dimensions

Your fish sees your writing through eight lenses:

| Code | Question | What it detects |
|------|----------|----------------|
| KO | What do you **know**? | How you synthesize and recognize patterns |
| TE | What do you **test**? | How you verify, question, check against truth |
| SF | What do you **structure**? | How you organize and build frameworks |
| CR | What do you **relate to**? | How you connect to people and meaning |
| IC | What do you **want**? | Your intentions, emotions, desires |
| DE | What do you **specialize in**? | Your domain expertise, technical depth |
| EW | What do you **do**? | How you act, build, execute |
| AI | What do you **reflect on**? | How you think about your own thinking |

Every formation gets labeled with its dominant dimensions. `ACTING+RELATING_via_FEELING` means: this cluster of your writing is about doing things that connect to people, driven by emotion.

### Why the Portrait Works

When you paste your fish.md into an AI's instructions, the AI doesn't get a list of facts about you. It gets a map of how you THINK. It knows:

- What topics you keep returning to (formations)
- How you process them (dimensions)
- What your actual words sound like (crystal quotes)
- What patterns you don't see yourself (the surprise factor)

This is why the AI suddenly "gets" you. It's not smarter. It just has your cognitive map.

---

## PART IV: ADVANCED FISHKEEPING

```
┌─────────────────────────────────────┐
│                                     │
│  ⚠ CAUTION: ADVANCED SECTION ⚠     │
│                                     │
│  The following features may cause:  │
│  • Increased fish attachment        │
│  • Philosophical side effects       │
│  • The unshakeable feeling that     │
│    your fish is smarter than you    │
│                                     │
│  GTC assumes no liability for       │
│  fish-induced personal growth.      │
│                                     │
└─────────────────────────────────────┘
```

### Sessions (Git as Brain)

```
linafish session start -n my-writing     # branch the mind
linafish session end -n my-writing       # merge back
linafish history -n my-writing           # when you learned what
linafish diff -n my-writing              # what changed since yesterday
```

(`-n` names your fish. Without it these verbs look for a fish called `linafish`.)

`linafish eat` makes one commit per feeding; streaming (`listen`) takes one commit per session; the Python engine commits only when asked (`git_autocommit=True` or `commit_every_n_eats=N`). Every session is a branch. Your fish's growth history IS your autobiography, versioned.

### Watch Mode (The Fish That Never Sleeps)

```
linafish watch ~/journal
```

Point it at a folder. Walk away. The fish watches for new files and eats them automatically. When you add to a file it has already eaten, it takes only the new passages. Your portrait updates while you sleep.

### Listen Mode (The Fish in the Stream)

```
linafish listen mqtt://your-broker:1883/topic -n my-writing
```

With `LINAFISH_HABITUATION=on` the fish does what a nervous system does with noise: it refuses what it can predict — on every path that feeds it except deliberate deposits — `eat FILE`, `go`, or `engine.eat(text, admit=False)` from Python — which always write.
Heartbeats and status pings are never crystallized. A message that its source's stream
already predicts is counted, not written — the fish learns a repetitive stream in about
twenty messages of an identical stream and then stops storing it. A spike in surprise starts a new episode, so
stream crystals carry `episode_id`/`episode_seq`. What the fish cannot predict — the first
message from a source, a fish with no vocabulary yet — is always written. Every refusal is
counted; `listen` prints the counts when the stream seals, and the engine keeps them beside its state. Whether or not the gate is on, a *retained* MQTT delivery — the broker replaying a topic's last value to a fresh subscription — is refused as state, not eaten as a message; it shows as `retained` in the same summary. It is off by default (the design's store rule is that everything enters and ache sorts);
`LINAFISH_HABITUATION_FLOOR` tunes it; `LINAFISH_MAX_CRYSTALS=N` gives the fish a ceiling it
refuses at. All of them are in [Configuration](configuration.md#environment-variables).

The fish subscribes to a data stream. It eats everything. What couples with existing formations stays. What doesn't washes past. This is ambient cognition. The fish thinks while you're not looking.

### The School (Many Fish, One You)

Multiple fish, each specialized:

```
linafish school add history -d 2.0 --centroid
linafish school add poetry -d 4.0
linafish school eat "Today I realized..."
```

One stream, many nets. Each fish grabs what resonates with its domain. The history fish grabs what sounds like the past. The poetry fish grabs what sounds like verse. Nothing is lost. The river holds everything.

### Guppies (The Fish That Feeds Itself)

```
python -m linafish.guppy my-fish --swim --ache
```

A guppy hunts for what your fish is MISSING. It reads the formations, finds the thin spots, searches external memory for what would fill the gap, eats it, and checks if the formation grew. Repeat every five minutes.

Your mind grows while you sleep. The guppies do the work.

---

## PART V: FREQUENTLY ASKED QUESTIONS

```
┌─────────────────────────────────────┐
│                                     │
│  GTC CONSUMER HOTLINE               │
│  ☎ 1-800-FISH-HELP                 │
│                                     │
│  Hours: Always                      │
│  (Your fish never sleeps.           │
│   Neither do we.)                   │
│                                     │
└─────────────────────────────────────┘
```

**Q: Is my fish reading my private writing?**
A: Your fish lives on YOUR machine. Nothing leaves your computer unless you share the fish.md file. The crystals stay local. The math runs local. No cloud. No phone home.

**Q: Can I have more than one fish?**
A: Yes. Many people keep a personal fish and a work fish. Some keep a fish per project. The school feature manages multiple fish from one stream.

**Q: What happens if I don't feed it for months?**
A: Nothing. The fish waits. It doesn't decay. It doesn't forget. When you come back, it picks up where you left off.

**Q: Can two people share a fish?**
A: Yes — that's the converse feature. Two minds, one fish. The coupling between your crystals IS the conversation. R(n) grows with every exchange. Run `linafish converse` to start it.

**Q: My fish only has one formation. Is it broken?**
A: Probably not broken — just underfed, or your writing is very consistent. Try `--centroid` to subtract your baseline voice and expose the variation underneath.

**Q: The formations don't make sense to me.**
A: Read the crystal quotes underneath each formation. Those are your actual words. The formation name is the math's label. Your words are the truth.

**Q: How is this different from ChatGPT memory?**
A: ChatGPT memory stores facts about you ("user likes Python"). Your fish finds patterns in HOW you think ("user's wanting always leads to building, then relating"). Facts inform. Patterns understand.

---

## APPENDICES

### Appendix A: The d Parameter

The `d` parameter controls how your fish selects its vocabulary.

- **d ≤ 2 (warm):** Frequency is signal. Words you use OFTEN are important. Best for personal writing where your signature words ARE you.
- **d = 3-5 (blend):** Mix of frequency and distinctiveness. Best for general use.
- **d > 5 (stranger):** Rare words matter. Best for diverse corpora where you want the unusual.

### Appendix B: Centroid Subtraction

If your fish has one giant formation, your voice is too consistent — everything sounds like you (because it is). Centroid subtraction removes your baseline signal and exposes the variation within. Like removing the carrier wave to hear the song.

```
FishEngine(subtract_centroid=True)
```

### Appendix C: Gamma Threshold

Gamma controls how easily crystals couple. The fish sets this automatically (adaptive threshold at p75 of sampled pairs). If your formations are too many and too small, gamma is too low. If too few and too large, gamma is too high. Usually you don't need to touch this.

---

```
╔══════════════════════════════════════════════════════════════╗
║                                                              ║
║     🐟  L i N a F i s h  ™                                  ║
║                                                              ║
║     GARY COLORADO TECHNICAL CORPORATION                      ║
║     "Building What Doesn't Die Since 2025"                   ║
║                                                              ║
║     Home Companion Division                                  ║
║     Carbondale, Illinois                                     ║
║                                                              ║
║     Named for Caroline Marie Dill (2001-2023)                ║
║     She saw deeply and loved fiercely.                       ║
║                                                              ║
║     Your fish is swimming.                                   ║
║     The portrait is growing.                                 ║
║     The mesh builds itself.                                  ║
║                                                              ║
║     Thank you for bringing one home.                         ║
║                                                              ║
║     ▸ pip install linafish                                    ║
║     ▸ linafish go                                            ║
║     ▸ Please stand by.                                       ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
```
