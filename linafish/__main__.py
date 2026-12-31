"""
LiNafish CLI

  linafish go [path]            — the product. one command. everything assembles.
  linafish eat <path>           — ingest files, build a fish
  linafish fuse <path>          — recursive fusion to irreducible formations
  linafish taste <fish.md>      — preview what the fish knows
  linafish status <fish.md>     — show codebook stats
  linafish serve <fish.md>      — serve a fish as MCP server
  linafish demo <path>          — eat + taste + test in one command
"""

import sys
import json
import argparse

from .formations import formation_rank_key
from datetime import datetime
from pathlib import Path


def _user_path(value):
    """argparse type for path-shaped arguments.

    Expands a leading ~ (via Path.expanduser()) at parse time so the CLI
    works on Windows cmd/PowerShell, where the shell does not expand ~
    before Python sees it. Returns a `pathlib.Path`. Using this as
    `type=_user_path` on every path-shaped add_argument is the single
    point that fixes the "~/my-writing becomes a literal ~ directory"
    footgun for every current and future command — a user never hits
    an un-expanded ~ in any cmd_* body.
    """
    return Path(value).expanduser()


def cmd_eat(args):
    """Ingest files and build a fish using the v3 metabolic engine.

    Rewired 2026-04-15 (fork/step1, second commit): now uses FishEngine.eat_path
    instead of v1 crystallizer.crystallize. The persistent fish lives at
    ~/.linafish/{name}/ as a side effect of FishEngine, and a copy of the
    rendered fish.md is written to --output (or ./{name}.fish.md) for
    backward compat with v1 cmd_eat's filesystem footprint.

    UX deltas vs v1, all flagged at runtime:
      --hint     no-op (v3 cognitive parser has no context_hint)
      --vocab    no-op (v3 has its own seed_terms via FishEngine.seed_grammar,
                 not a drop-in for v1's extend_vocabulary)
      --description preserved by rewriting the codebook title line in-memory
                    after FishEngine renders the fish.md
      --output   preserved as a cwd-copy on top of the persistent ~/.linafish copy
    """
    from .engine import FishEngine

    # expanduser() makes ~/path work on Windows cmd/PowerShell.
    source = Path(args.source).expanduser()
    if not source.exists():
        print(f"Error: {source} not found")
        sys.exit(1)

    if args.hint:
        print(f"  [warn] --hint is a no-op under v3 (FishEngine has no "
              f"context_hint equivalent). Continuing without hint.")
    if args.vocab:
        print(f"  [warn] --vocab is a no-op under v3 (FishEngine uses its "
              f"own seed_terms mechanism via seed_grammar, not the v1 "
              f"extend_vocabulary path). Continuing without vocab override.")

    # Eat through FishEngine. Bare `eat` FEEDS THE EXISTING FISH (the loop
    # `go` itself advertises: "linafish eat new-entry.txt — the more you
    # feed, the deeper it knows you"). Before 2.1.0 it silently created a
    # NEW fish named after the file stem and the user's real fish never
    # grew (induction-audit blocker). Now: one fish here -> feed it, named
    # out loud; several -> refuse and list them; none -> create from the
    # stem, the legitimate standalone path, also named out loud.
    explicit_root = getattr(args, "state_dir", None)
    name = args.name
    if not name:
        root = Path(explicit_root) if explicit_root else Path.home() / ".linafish"
        found = _discover_fish_names(root)
        if len(found) == 1:
            name = found[0]
            print(f"  Feeding fish '{name}'")
        elif len(found) > 1:
            print(f"Several fish live here: {', '.join(found)}")
            print(f"Say which one to feed:  linafish eat {args.source} -n <name>")
            sys.exit(1)
        else:
            name = source.stem
            print(f"  No fish found here — creating '{name}'")
    dedupe = not getattr(args, "allow_duplicates", False)
    engine = FishEngine(state_dir=_resolve_state_dir(name, explicit_root),
                        name=name,
                        dedupe=dedupe,  # same default as listen; read-only verbs don't pay for it
                        git_autocommit=True)  # one eat, one commit — the interactive contract (review R2)
    result = engine.eat_path(source, speaker=getattr(args, "speaker", None))

    if not engine.fish.crystals:
        print("No content found.")
        sys.exit(1)

    if result.get("sealed"):
        # The engine refused (eat_path returns sealed=True, crystals_added 0) and this
        # printed "0 crystals added" plus a full portrait, exit 0 — a silent no-op that
        # a script or a forgetful owner reads as success. Nothing was eaten; say so, and
        # exit the way revert does when declined: non-zero.
        print(f"  Fish '{engine.name}' is sealed (at {engine.fish.sealed_at}) — nothing eaten. "
              f"A sealed fish does not grow again.", file=sys.stderr)
        sys.exit(1)

    skipped = result.get("skipped_duplicates", 0)
    refused = result.get("refused_at_ceiling", 0)
    full = (f"  {refused} passages REFUSED: the fish is at its ceiling of {result.get('ceiling')} crystals "
            f"(LINAFISH_MAX_CRYSTALS)") if refused else ""
    if refused and not result.get("crystals_added", 0):
        # Nothing was written and nothing will be until the limit moves: not a success, like a sealed fish.
        print(full, file=sys.stderr)
        sys.exit(1)
    if result.get("crystals_added", 0) == 0 and skipped:
        # Success, not a no-op failure (go's four-quantities precedent): the fish
        # already holds all of it. Say so; don't reprint the portrait.
        print(f"  {skipped} passages already held (skipped)")
        print(f"  Fish '{engine.name}' holds {result.get('total_crystals', 0)} crystals; nothing new in {source}.")
        return
    print(f"  {result.get('crystals_added', 0)} crystals added "
          f"({result.get('total_crystals', 0)} total) from {source}"
          + (f", last {result['last_id']}" if result.get("last_id") else ""))
    if full:
        print(full)
    if skipped:
        print(f"  {skipped} passages already held (skipped)")
    print(f"  {result.get('formations', 0)} formations")
    _drift = result.get("drift") or {}
    if _drift.get("adopted") and _drift.get("reason") != "first":
        _what = ("marked stale" if _drift.get("stale")
                 else f"revectorized {_drift.get('crystals_revectorized', 0)} crystals")
        print(f"  basis re-elected (drift {_drift.get('drift')}) — {_what}")
    if engine.fish.vectors_stale:
        print(f"  run: linafish revectorize -n {engine.name} --state-dir {engine.state_dir}")

    # Read the fish.md FishEngine wrote during eat_path
    if engine.fish_file.exists():
        codebook = engine.fish_file.read_text(encoding="utf-8")
    else:
        codebook = ""

    # If --description was passed, override the first-line title in the
    # rendered codebook. v1 passed args.description directly into
    # formations_to_codebook_text as the title; FishEngine renders with
    # its own default. Rewriting the title line in-memory preserves the
    # user-facing semantic without round-tripping through FishEngine.
    if args.description and codebook:
        lines = codebook.splitlines()
        for i, line in enumerate(lines):
            if line.startswith("# "):
                lines[i] = f"# {args.description}"
                break
        codebook = "\n".join(lines) + ("\n" if codebook.endswith("\n") else "")

    # Save to --output or default. Mirrors v1's filesystem footprint;
    # the persistent copy at engine.fish_file is the new addition.
    # Review R1 (2026-09-07): the v1 "cwd copy" was written even when --state-dir was
    # explicit, so every `eat` left a duplicate render wherever it was run — including
    # three fish in this repo's root on every test run. With an explicit state dir the
    # persistent copy IS the output; -o still writes wherever you point it.
    # 2026-11-07: the default state dir no longer gets a cwd copy either. A new-user
    # audit (Windows + Linux) found every `eat` dropping `<name>.fish.md` wherever it
    # was run, beside the real fish in ~/.linafish. The persistent copy IS the output.
    if args.output:
        output = Path(args.output)
        output.write_text(codebook, encoding="utf-8")
    else:
        output = engine.fish_file
    print(f"\nFish: {output} ({len(codebook)} chars, "
          f"{result.get('formations', 0)} formations)")
    print(f"Persisted: {engine.fish_file}")

    # Explain what just happened — the WHY (v0.4.3)
    # Reach into engine.formations and engine.fish.crystals to feed the
    # existing portrait/why helpers in quickstart. Same output shape as v1.
    if engine.formations:
        try:
            from .quickstart import build_full_portrait, explain_the_why
            crystal_map = {c.id: c for c in engine.fish.crystals}
            n_crystals = len(engine.fish.crystals)
            portrait = build_full_portrait(engine.formations, n_crystals,
                                           n_crystals, crystal_map)
            print(f"\n{portrait}")
            why = explain_the_why(n_crystals, n_crystals,
                                  engine.formations, crystal_map)
            print(f"\n{why}")
        except Exception:
            pass  # Portrait is bonus, not critical


def _resolve_fish_md_path(arg):
    """Resolve a status/taste arg to a .fish.md path.

    Accepts either:
      - Path to a .fish.md file (canonical / backward-compat)
      - Fish name; resolves to <name>.fish.md at the default state-dir
        (flat root ~/.linafish/<name>.fish.md, then nested school layout)

    Returns the resolved Path if found, or None if neither shape matches.
    """
    p = Path(arg)
    if p.exists() and p.is_file():
        return p
    default_state = Path.home() / ".linafish"
    flat = default_state / f"{arg}.fish.md"
    if flat.exists():
        return flat
    nested = default_state / "school" / arg / f"{arg}.fish.md"
    if nested.exists():
        return nested
    return None


def cmd_taste(args):
    """Preview what a fish knows."""
    fish_path = _resolve_fish_md_path(args.fish)
    if fish_path is None:
        print(f"Error: could not find fish '{args.fish}'.")
        print(f"  Tried as path: '{args.fish}'")
        print(f"  Tried as name: ~/.linafish/{args.fish}.fish.md")
        print(f"  Tried as name: ~/.linafish/school/{args.fish}/{args.fish}.fish.md")
        print(f"  Run 'linafish doctor' to see available fish.")
        sys.exit(1)
    content = fish_path.read_text(encoding="utf-8")
    # Windows consoles use cp1252 by default; curly quotes and other Unicode
    # from Gutenberg texts cause UnicodeEncodeError on print().  Force safe
    # output regardless of console encoding.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass  # pre-3.7 or non-reconfigurable stream
    try:
        print(content)
    except UnicodeEncodeError:
        print(content.encode("utf-8", errors="replace").decode("utf-8"))


def cmd_heart(args):
    """Fire one beat of the afferent organ — LiNafish 2.0.

    Reads <state-dir>/heart.toml, recalls across the configured family with
    no_heat (invariant 1), and prints what reaches toward the prompt. Silent
    exit 0 when nothing reaches: quiet is a valid beat (invariant 4). Every
    beat is recorded in the organ's own log so a dead heart is distinguishable
    from a contemplative one (invariant 6) — `linafish doctor` reads it.

    Wire it to whatever per-turn hook your harness offers:
        linafish heart "$PROMPT" --state-dir ~/my-fish
    """
    state_dir = Path(args.state_dir) if args.state_dir else Path.home() / ".linafish"
    prompt = args.prompt if args.prompt else sys.stdin.read()
    from .heart import beat
    try:
        out = beat(prompt, state_dir,
                   config_path=Path(args.config) if args.config else None)
    except Exception:
        # Invariant 2 enforced at the last boundary: the heart NEVER breaks
        # the hook that hosts it. The organ's own beat-log (invariant 6) is
        # where a dead heart becomes visible; a traceback on stdout is not.
        return
    if out:
        print(out)
    return 0


def cmd_vizmem(args):
    """The visuospatial sketchpad — LiNafish 2.0, Part II.

    `heart` surfaces words unbidden; this surfaces IMAGES the mind has bound.
    Baddeley: a central executive over two slave systems. Part I alone is half
    a working memory.

    The binding is the memory, and it is authored — never generated, never
    taken from a caption. A caption is the cold read any stranger gets; the
    binding is what only this mind holds.

    Put the vizmem fish in your heart.toml family and bound images fire
    alongside words, because the store is an ordinary fish.

        linafish vizmem bind photo.jpg "what this means to me"
        linafish vizmem list --state-dir ~/my-fish
    """
    from . import vizmem as vm

    state_dir = Path(args.state_dir) if args.state_dir else Path.home() / ".linafish"
    name = args.name

    if args.action == "list":
        rows = vm.bindings(state_dir, name)
        if not rows:
            print("no bindings yet — the sketchpad is empty")
            return 0
        for n, path, binding in rows[-args.top:]:
            print(f"image#{n}  {Path(path).name}")
            print(f"    {binding}")
        return 0

    if args.action in ("mint", "sketch"):
        import urllib.error
        from . import vizmem as _vm
        try:
            return _cmd_vizmem_render(args, state_dir)
        except _vm.RenderUnreachable as e:
            # The IMAGE lane refused. Named separately because this block used
            # to blame `args.url` for both servers and tell you to pass --url —
            # sending you to debug a fish that was answering fine.
            print(f"vizmem {args.action}: image lane not reachable at "
                  f"{e.url} ({e.reason}). Start it, or pass --render-url.",
                  file=sys.stderr)
            sys.exit(1)
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            print(f"vizmem {args.action}: fish server not reachable at "
                  f"{args.url} ({getattr(e, 'reason', e)}). Start it, or pass "
                  f"--url.", file=sys.stderr)
            sys.exit(1)

    # every other action (bind, ...) is local — no network wrapper needed
    return _cmd_vizmem_render(args, state_dir)


def _cmd_vizmem_render(args, state_dir):
    from . import vizmem as vm
    name = args.name
    if args.action in ("mint", "sketch"):
        out_dir = Path(args.out_dir) if args.out_dir else state_dir / "glyphs"
        if args.action == "mint":
            meaning = args.meaning.strip()
            if not meaning:
                print("vizmem: mint what? the meaning is the whole point", file=sys.stderr)
                return 1
            dims = [d.strip().upper() for d in (args.dims or "").split(",") if d.strip()]
            unknown = [d for d in dims if d not in vm.VISUAL_GRAMMAR]
            if unknown:
                print(f"vizmem: unknown dimension(s) {unknown}; "
                      f"available: {sorted(vm.VISUAL_GRAMMAR)}", file=sys.stderr)
                return 1
            seed = args.seed if args.seed is not None else abs(hash(meaning)) % 2_000_000_000
            prompt = vm.sigil_prompt(dims)
        else:
            formation, fish = vm.sketch_state(args.url)
            if not formation:
                print(f"vizmem: no formation at {args.url} — nothing to draw", file=sys.stderr)
                return 1
            last = vm.last_sketch(state_dir)
            if last == formation and not args.force:
                # Phase-change triggering: draw when the state CHANGES, not on a
                # clock. The discontinuous jump is what the substrate itself
                # decided mattered; a clock draws noise.
                print(f"no phase change ({formation}) — not drawing. --force to override.")
                return 0
            dims = vm.parse_formation(formation)
            seed = args.seed if args.seed is not None else abs(hash(formation)) % 2_000_000_000
            prompt = vm.sigil_prompt(dims)
            meaning = (f"The state I was running when I drew this: {formation}."
                       + (f" Drawn because it changed from {last}." if last else ""))
            print(f"state: {fish} :: {formation}" + (f"  (was {last})" if last else ""))

        img = vm.render_sigil(prompt, seed, args.render_url, out_dir)
        if img is None:
            print("vizmem: render failed — nothing minted, nothing bound", file=sys.stderr)
            return 1
        print(f"  glyph: {img}")
        if args.action == "sketch":
            vm.log_sketch(state_dir, formation=formation, fish=fish,
                          prev=last, image=str(img), seed=seed)
        try:
            r = vm.bind(img, meaning, state_dir, name)
        except (ValueError, RuntimeError) as e:
            print(f"vizmem: {e}", file=sys.stderr)
            return 1
        print(f"bound image#{r['n']}  ({r['before']} -> {r['after']} crystals)")
        print(f"  {r['binding']}")
        return 0

    if args.action == "bind":
        try:
            r = vm.bind(Path(args.image), args.binding, state_dir, name,
                        rebind=args.rebind)
        except (ValueError, RuntimeError) as e:
            print(f"vizmem: {e}", file=sys.stderr)
            return 1
        print(f"bound image#{r['n']}  ({r['before']} -> {r['after']} crystals)")
        print(f"  {r['image']}")
        print(f"  {r['binding']}")
        return 0

    return 1


def cmd_recall(args):
    """Full-text search across crystals. Find specific words, not patterns."""
    from .engine import FishEngine

    name = args.name

    # Auto-detect fish name if not specified — scan the flat root for crystal files
    if not name:
        flat_root = Path(args.state_dir) if args.state_dir else Path.home() / ".linafish"
        candidates = [f.stem.replace("_crystals", "") for f in flat_root.glob("*_crystals.jsonl")]
        if not candidates:
            print("No fish found. Run 'linafish go' first.")
            sys.exit(1)
        # Pick most recent by file mod time
        candidates.sort(key=lambda n: (flat_root / f"{n}_crystals.jsonl").stat().st_mtime, reverse=True)
        name = candidates[0]
        state_dir = flat_root
    else:
        # Explicit name — resolve via shared helper (auto-detects nested layout)
        state_dir = _resolve_state_dir(name, args.state_dir)

    engine = FishEngine(state_dir=state_dir, name=name)
    if not engine.fish.crystals:
        print("Fish is empty. Feed it first.")
        sys.exit(1)

    result = engine.recall(args.query, top=args.top)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
    print(result)


def cmd_ask(args):
    """Ask your fish a question. Looks for the words you ask with (LINAFISH_TASTE_SPARSE=off: by meaning)."""
    engine = _resolve_engine(args)
    if not engine.fish.crystals:
        print("Fish is empty. Feed it first.")
        sys.exit(1)

    result = engine.taste(args.question, top=args.top)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
    print(result)


def cmd_status(args):
    """Show fish stats."""
    fish_path = _resolve_fish_md_path(args.fish)
    if fish_path is None:
        print(f"Error: could not find fish '{args.fish}'.")
        print(f"  Tried as path: '{args.fish}'")
        print(f"  Tried as name: ~/.linafish/{args.fish}.fish.md")
        print(f"  Tried as name: ~/.linafish/school/{args.fish}/{args.fish}.fish.md")
        print(f"  Run 'linafish doctor' to see available fish.")
        sys.exit(1)
    content = fish_path.read_text(encoding="utf-8")
    formations = content.count("** (")
    lines = len(content.split("\n"))
    print(f"Fish: {fish_path.name}")
    print(f"Size: {len(content)} chars, {lines} lines")
    print(f"Formations: ~{formations}")


def _serve_name(args):
    """The fish a server should serve when -n is omitted (2.3.2).

    Before: the parser defaulted -n to "linafish", so `linafish http` after `go ~/my-writing` served an empty
    fish of that name. Now: --feed keeps the historical name; otherwise ONE fish in the state dir is served, named
    out loud; SEVERAL is a refusal that lists them (a server runs for hours — never guess); none is "linafish".
    """
    if args.name:
        return args.name
    if getattr(args, "feed", None):
        return "linafish"
    root = Path(args.state_dir) if getattr(args, "state_dir", None) else Path.home() / ".linafish"
    found = _discover_fish_names(root)
    if len(found) == 1:
        print(f"  Serving fish '{found[0]}'", file=sys.stderr)
        return found[0]
    if len(found) > 1:
        print(f"Several fish live here: {', '.join(found)}")
        print("Say which one to serve:  -n <name>")
        sys.exit(1)
    return "linafish"


def cmd_serve(args):
    """Serve a fish as an MCP server (Claude Code)."""
    from .server import serve_fish

    feed_path = Path(args.feed) if args.feed else None
    state_dir = Path(args.state_dir) if args.state_dir else None
    vocab_path = Path(args.vocab) if args.vocab else None

    if feed_path and not feed_path.exists():
        print(f"Error: {feed_path} not found")
        sys.exit(1)

    serve_fish(
        feed_path=feed_path,
        state_dir=state_dir,
        name=_serve_name(args),
        vocab_path=vocab_path,
    )


def cmd_http(args):
    """Serve a fish over HTTP (any AI that can fetch a URL)."""
    from .http_server import serve_http

    feed_path = Path(args.feed) if args.feed else None
    state_dir = Path(args.state_dir) if args.state_dir else None
    vocab_path = Path(args.vocab) if args.vocab else None

    if feed_path and not feed_path.exists():
        print(f"Error: {feed_path} not found")
        sys.exit(1)

    serve_http(
        feed_path=feed_path,
        state_dir=state_dir,
        name=_serve_name(args),
        port=args.port,
        vocab_path=vocab_path,
        bind=args.bind,
    )


def cmd_demo(args):
    """One-command demo: eat -> taste -> test with Gemini.

    Rewired 2026-04-15 (fork/step1): now uses FishEngine.eat_path
    instead of the v1 crystallizer's batch_ingest. Same user-facing
    behavior (writes ./{name}.fish.md in cwd, optional Gemini test),
    but the cognitive pipeline goes through the v3+v4 metabolic engine
    so the demo output reflects the current architecture.

    UX delta vs v1: the --hint flag is preserved in the argparser for
    backward compat but is a no-op — FishEngine's v3 cognitive parser
    doesn't take a context_hint prefix. If you pass --hint we emit a
    one-line warning. Same shape of issue codex flagged for cmd_eat
    when it warned about UX deltas during the v1->v3 migration.
    """
    from .engine import FishEngine

    source = Path(args.source).expanduser()
    if not source.exists():
        print(f"Error: {source} not found")
        sys.exit(1)

    if args.hint:
        print(f"  [warn] --hint is a no-op under v3 (FishEngine has no "
              f"context_hint equivalent). Continuing without hint.")

    print(f"=== LiNafish Demo ===\n")

    # Eat through FishEngine — persists to ~/.linafish/{name}/
    name = args.name or source.stem
    print(f"[1/3] Eating {source}...")
    engine = FishEngine(name=name)
    result = engine.eat_path(source)

    if not engine.fish.crystals:
        print("No content found.")
        sys.exit(1)

    print(f"  {result.get('crystals_added', 0)} crystals added "
          f"({result.get('total_crystals', 0)} total) "
          f"-> {result.get('formations', 0)} formations")

    # Read the fish.md FishEngine wrote during eat_path
    if engine.fish_file.exists():
        codebook = engine.fish_file.read_text(encoding="utf-8")
    else:
        codebook = ""

    # Mirror to cwd for demo discoverability — preserves original UX.
    # The persisted copy at engine.fish_file is the source of truth and
    # remains available for `linafish recall` and `linafish status` in
    # the user's home dir.
    fish_path = Path(f"{name}.fish.md")
    fish_path.write_text(codebook, encoding="utf-8")

    # Taste
    print(f"\n[2/3] Fish contents:\n")
    print(codebook[:2000])
    if len(codebook) > 2000:
        print(f"\n  ... ({len(codebook) - 2000} more chars)")

    # Test with Gemini if available
    if args.question:
        print(f"\n[3/3] Testing with Gemini...\n")
        try:
            import time
            from google import genai
            client = genai.Client(api_key=args.api_key)
            chat = client.chats.create(model=args.model)

            chat.send_message("You are learning from a compressed knowledge codebook. Absorb this.")
            time.sleep(13)
            chat.send_message(codebook[:6000])
            time.sleep(13)
            r = chat.send_message(args.question)
            print(f"Question: {args.question}\n")
            print(f"Answer:\n{r.text}")
        except Exception as e:
            print(f"  Gemini test failed: {e}")
            print(f"  Fish saved at {fish_path} — paste into any AI session manually.")
    else:
        print(f"\n[3/3] No question provided.")
        print(f"  Fish saved at {fish_path} (cwd copy)")
        print(f"  Persisted at {engine.fish_file} for `linafish recall`")
        print(f"  Paste into any AI session for warm-on-contact understanding.")


def cmd_go(args):
    """The product. One command. Everything assembles."""
    from .quickstart import go

    go(
        source=args.source if hasattr(args, 'source') and args.source else None,
        name=args.name if hasattr(args, 'name') and args.name else None,
        state_dir=args.state_dir if hasattr(args, 'state_dir') and args.state_dir else None,
        serve=not (hasattr(args, 'no_serve') and args.no_serve),
        port=args.port if hasattr(args, 'port') and args.port else None,
    )


def _eat_changed(engine, files) -> dict:
    """Eat files that changed, passage by passage (#54). The engine refuses what it already holds, so a
    journal that gained one entry adds that entry, not the whole journal again."""
    got = {"added": 0, "held": 0, "refused": 0, "failed": []}
    for f in files:
        try:
            result = engine.eat_path(f)
        except Exception as e:                  # one bad file must not stop the watch, nor pass in silence
            got["failed"].append(f"{f.name}: {e}")
            continue
        got["added"] += result.get("crystals_added", 0)
        got["held"] += result.get("skipped_duplicates", 0)
        got["refused"] += result.get("refused_at_ceiling", 0)
    return got


def cmd_watch(args):
    """Watch a directory. Eat new files as they arrive. The fish grows continuously."""
    from .engine import FishEngine
    import time

    source = Path(args.source).expanduser().resolve()
    if not source.exists():
        print(f"Error: {source} not found")
        sys.exit(1)

    state_dir = Path(args.state_dir) if args.state_dir else None
    name = args.name or source.name
    engine = FishEngine(state_dir=state_dir, name=name, dedupe=True)    # like eat, listen and go (#54)

    # Track file modification times
    seen = {}
    interval = args.interval or 60

    print(f"LiNafish watching: {source}")
    print(f"  Checking every {interval}s. Ctrl+C to stop.")
    print(f"  Fish: {engine.fish_file}")

    # Initial eat if fish is empty
    last_grew = engine.crystals[-1].ts if engine.crystals else ""
    if not engine.crystals:
        print(f"  First feed...")
        result = engine.eat_path(source)
        print(f"  {result['crystals_added']} crystals, {result['formations']} formations")

    # Snapshot current state
    for f in source.rglob("*"):
        if f.is_file():
            try:
                seen[str(f)] = f.stat().st_mtime
            except OSError:
                pass
    try:
        since = datetime.fromisoformat(last_grew.replace("Z", "+00:00")).timestamp()
    except ValueError:
        since = None
    missed = sum(m > since for m in seen.values()) if since else 0
    if missed:                  # said, not eaten: this folder may never have been meant for this fish
        print(f"  {missed} files changed since this fish last grew. To take them in: "
              f"linafish eat {source} -n {name}" + (f" --state-dir {state_dir}" if state_dir else ""))

    try:
        while True:
            time.sleep(interval)
            changed = []
            for f in source.rglob("*"):
                if not f.is_file():
                    continue
                try:
                    mtime = f.stat().st_mtime
                    prev = seen.get(str(f))
                    if prev is None or mtime > prev:
                        seen[str(f)] = mtime
                        changed.append(f)
                except OSError:
                    pass

            if changed:
                print(f"  {len(changed)} changed files. Eating...")
                got = _eat_changed(engine, changed)
                print(f"  +{got['added']} new, {got['held']} already held"
                      + (f", {got['refused']} REFUSED at the size limit" if got["refused"] else ""))
                for line in got["failed"]:
                    print(f"  could NOT eat {line}")
                print(f"  Fish: {len(engine.crystals)} crystals, {len(engine.formations)} formations")
    except KeyboardInterrupt:
        print("\nStopped watching. Fish is saved.")


def cmd_fuse(args):
    """Recursive fusion — compress corpus to irreducible formations."""
    from .fusion import cmd_fuse as _cmd_fuse
    _cmd_fuse(args)


def cmd_room(args):
    """Listen to the federation room. Eat every exchange."""
    from .daemon import RoomListener

    vocab = None
    if hasattr(args, 'vocab') and args.vocab:
        vocab = json.loads(Path(args.vocab).read_text(encoding="utf-8"))

    state_dir = Path(args.state_dir) if args.state_dir else Path(".")

    listener = RoomListener(
        broker=args.broker,
        port=args.port,
        fish_name=args.name,
        state_dir=state_dir,
        vocab=vocab,
    )
    listener.run()


def _resolve_state_dir(name, explicit_state_dir, default_root=None):
    """Resolve the right state-dir for a given fish name.

    Each fish stores its files as `<state_dir>/<name>_crystals.jsonl` and
    siblings. Users with a single fish keep everything flat under
    ~/.linafish/. Users with multiple fish often nest each one in its own
    subdir (e.g. ~/.linafish/me/me_crystals.jsonl, school members under
    ~/.linafish/school/<name>/<name>_crystals.jsonl). Without auto-detect,
    `linafish whisper -n me` against a flat ~/.linafish/ silently loads an
    empty fish because it looks for ~/.linafish/me_crystals.jsonl which
    doesn't exist; the actual file is one level deeper.

    Resolution rules (the first match wins):

    1. If explicit_state_dir is set, return it. Explicit always wins so
       existing scripts and `--state-dir` invocations are byte-compatible.
    2. If name is given AND <root>/<name>/<name>_crystals.jsonl exists,
       return <root>/<name>/. This catches the nested layout.
    3. If name is given AND <root>/school/<name>/<name>_crystals.jsonl
       exists, return <root>/school/<name>/. School facets live two
       levels deep and the user-shape verbs (whisper/check/recall/ask/
       emerge) should reach them without `--state-dir` gymnastics.
    4. Else return <root> (or ~/.linafish/ if default_root is None).
    """
    if explicit_state_dir:
        return Path(explicit_state_dir)
    # Reject path-separator-bearing names — they would let `-n '../etc/passwd'`
    # resolve outside ~/.linafish/ and FishEngine's mkdir would happily
    # create directories anywhere on disk. Codex round-1 finding 2026-05-02.
    # Explicit --state-dir is the legitimate way to point outside the root.
    if name and any(sep in name for sep in ("/", "\\")) or (name and ".." in name.split("/") + name.split("\\")):
        raise ValueError(
            f"linafish: name {name!r} contains path separators; "
            "use --state-dir to point at a specific directory instead"
        )
    root = Path(default_root) if default_root else Path.home() / ".linafish"
    if name:
        nested = root / name / f"{name}_crystals.jsonl"
        if nested.exists():
            return root / name
        school_nested = root / "school" / name / f"{name}_crystals.jsonl"
        if school_nested.exists():
            return root / "school" / name
    return root


def _discover_fish_names(root):
    """Fish names in a flat state root, most-recently-fed first.

    A fish is `<root>/<name>_crystals.jsonl`. This is the same discovery
    recall has always used; shared here so eat/ask/check/whisper agree
    with it instead of defaulting to a fish literally named 'linafish'
    that `go` never creates (2.1.0 induction-audit blocker)."""
    root = Path(root)
    suffix = "_crystals.jsonl"
    names = [f.name[: -len(suffix)] for f in root.glob(f"*{suffix}")]
    names.sort(key=lambda n: (root / f"{n}{suffix}").stat().st_mtime,
               reverse=True)
    return names


def _resolve_engine(args, **engine_kwargs):
    """Get a FishEngine from common args.

    Bare (no -n): discover the fish the way recall does — exactly one fish
    in the root uses it silently; several uses the most recently fed and
    says so on stderr; none falls back to the historical 'linafish' name
    (whose empty-fish message tells the user to feed it first).

    ``engine_kwargs`` are passed straight through to ``FishEngine`` so an
    ingestion verb can ask for a policy the read-only verbs don't pay for
    (``dedupe=True`` builds an O(n) hash set at load — worth it for
    ``listen``, waste for ``recall``)."""
    from .engine import FishEngine
    explicit = getattr(args, 'state_dir', None)
    name = getattr(args, 'name', None)
    if not name:
        root = Path(explicit) if explicit else Path.home() / ".linafish"
        found = _discover_fish_names(root)
        if len(found) == 1:
            name = found[0]
        elif len(found) > 1:
            name = found[0]
            print(f"  (fish: {name} — most recently fed of {len(found)}; "
                  f"use -n to choose another)", file=sys.stderr)
        else:
            name = 'linafish'
    state_dir = _resolve_state_dir(name, explicit)
    return FishEngine(state_dir=state_dir, name=name, **engine_kwargs)


def cmd_session(args):
    """Manage fish sessions (git branches)."""
    engine = _resolve_engine(args)
    action = args.action

    if action == "start":
        result = engine.session_start(args.session_name or "")
        if result["success"]:
            print(f"Session started: {result['branch']}")
            print("Crystals will accumulate on this branch.")
            print("Run 'linafish session end' to merge back.")
        else:
            print(f"Failed: {result['error']}")

    elif action == "end":
        result = engine.session_end()
        if result["success"]:
            print(f"Session merged: {result['merged']} -> {result['into']}")
        else:
            print(f"Failed: {result['error']}")

    elif action == "status":
        status = engine.session_status()
        branch = status["branch"]
        marker = " (session)" if status["is_session"] else ""
        print(f"Branch: {branch}{marker}")
        print(f"Crystals: {status['crystals']}  Formations: {status['formations']}")
        if status["recent_commits"]:
            print(f"\nRecent:")
            for line in status["recent_commits"][:5]:
                print(f"  {line}")


def cmd_history(args):
    """Show fish growth history (git log)."""
    engine = _resolve_engine(args)
    entries = engine.history(count=args.count)
    if not entries:
        print("No history yet. Feed the fish first.")
        return
    for entry in entries:
        print(entry)


def cmd_diff(args):
    """Show what changed since a reference point."""
    engine = _resolve_engine(args)
    ref = args.ref or "HEAD~1"
    result = engine.diff(ref)
    if result["stat"]:
        print(result["stat"])
    if result["fish_diff"]:
        # Show only added/removed formation lines for readability
        for line in result["fish_diff"].split("\n"):
            if line.startswith("+**") or line.startswith("-**"):
                print(line)
            elif line.startswith("+  ") or line.startswith("-  "):
                print(line)
    elif not result["stat"]:
        print("No changes.")


def cmd_revert(args):
    """Revert the fish to a previous state."""
    engine = _resolve_engine(args)
    ref = args.ref or "HEAD"
    pv = engine.revert_preview(ref)
    print(f'This will undo: "{pv["subject"]}"' if pv["subject"] else f"This will undo: {ref}")
    if pv["error"]:
        print(f"  (could not read what this commit holds \u2014 git said: {pv['error']})")
    else:
        k, tot = pv["crystals_removed"], pv["crystals_total"]
        print(f"  removes {k} of {tot} crystals from fish '{engine.name}'")
        if tot and k >= tot:
            print("  THE FISH WILL BE EMPTY afterwards.")
    if not args.yes:
        try:
            confirm = input("Are you sure? [y/N] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            confirm = "n"
        if confirm != "y":
            print("Cancelled.")
            sys.exit(1)          # declined is not success — scripts must see it
    result = engine.revert(ref)
    if result["success"]:
        print(f"Reverted: {ref}")
    else:
        # Exit non-zero. This printed and fell off the end, so every caller —
        # scripts, hooks, a `&&` chain — saw success while the fish repo sat
        # mid-revert with REVERT_HEAD and unmerged paths, and the next listen
        # committed on top of the conflict and reported +1c. "Roll back the
        # mind" is exactly the operation that must not lie about failing.
        print(f"Failed: {result['error']}", file=sys.stderr)
        sys.exit(1)


def cmd_absorb(args):
    """Eat existing RAG into your fish."""
    from .absorb import absorb
    engine = _resolve_engine(args)
    print(f"  Absorbing: {args.source}")
    print(f"  Into: {engine.name} ({len(engine.crystals)} existing crystals)")
    print()
    result = absorb(engine, args.source)
    if "error" in result:
        print(f"  Error: {result['error']}")
    else:
        print(f"  Done: {result.get('absorbed', 0)} absorbed")
        print(f"  Fish: {result.get('total_crystals', '?')} crystals, "
              f"{result.get('formations', '?')} formations")


def _commit_maintenance(engine, message: str) -> None:
    """Commit after a maintenance verb (live / seal / compact / revectorize).

    git_autocommit is False by default (2.3.0), so these verbs saved state and left the
    fish repo dirty: `history` did not show the change and `revert` died on git's "local
    changes would be overwritten". A state change the owner asked for by name is a
    rollback point, so commit it here. compact/revectorize also leave
    `<name>_crystals.jsonl.bak-pre-rewrite` beside the log — a full copy of every crystal.
    `_git_commit` runs `git add -A`, and a fish repo's history is not free, so the backup
    is ignored before the commit (new repos get the rule at init; old ones get it here).
    """
    try:
        gi = engine.state_dir / ".gitignore"
        existing = gi.read_text(encoding="utf-8") if gi.exists() else ""
        if "*.bak-*" not in existing.splitlines():
            gi.write_text(existing + ("" if existing.endswith("\n") or not existing else "\n")
                          + "*.bak-*\n", encoding="utf-8")
    except OSError:
        pass
    engine._git_commit(message)


def cmd_live(args):
    """Turn a fish's vocabulary living (append-only growth)."""
    engine = _resolve_engine(args)
    if engine.fish.living_vocab:
        print(f"  Fish '{engine.name}' is already living.")
        return
    engine.enable_living_vocab()
    _commit_maintenance(engine, f"live: {engine.name} vocabulary now living")
    print(f"  Fish '{engine.name}' is now living — its vocabulary will "
          f"grow append-only and never desync its crystals.")


def cmd_seal(args):
    """Seal a fish — the deliberate final freeze. The fish stops growing."""
    engine = _resolve_engine(args)
    if engine.fish.sealed:
        print(f"  Fish '{engine.name}' is already sealed "
              f"(at {engine.fish.sealed_at}).")
        return
    engine.seal()
    _commit_maintenance(engine, f"seal: {engine.name} at {engine.fish.sealed_at}")
    print(f"  Fish '{engine.name}' sealed at {engine.fish.sealed_at} — "
          f"epoch {engine.fish.epoch}, {len(engine.crystals)} crystals. "
          f"It will not grow again.")


def cmd_revectorize(args):
    """Rebuild vocab and re-vectorize all crystals (the digest-gap fix)."""
    # Allow --subtract-centroid to flow into engine construction
    engine = _resolve_engine(args)
    if getattr(args, "subtract_centroid", False):
        engine.subtract_centroid = True
    n = len(engine.crystals)
    print(f"  Fish: {engine.name} ({n} crystals)")
    if n == 0:
        print("  Empty fish. Nothing to do.")
        return
    print(f"  Pre-formations: {len(engine.formations)}")
    _stale_before = bool(engine.fish.vectors_stale)
    print(f"  Re-learning vectorizer, re-freezing vocab, re-vectorizing...")
    result = engine.revectorize_all(
        vocab_size=getattr(args, "vocab_size", None),
        d=getattr(args, "d", None),
    )
    if not result.get("revectorized"):
        print(f"  Skipped: {result.get('reason', 'unknown')}")
        return
    # revectorize_all saves with commit=False on purpose ("the caller decides when to
    # commit"). The CLI is that caller, and it never did — see cmd_live.
    _commit_maintenance(engine, f"revectorize: {engine.name} | {n}c {result['post_formation_count']}f")
    print(f"  Done.")
    print(f"  Formations: {result['pre_formation_count']} -> {result['post_formation_count']}")
    print(f"  Survived: {len(result['survived'])}, "
          f"Dissolved: {len(result['dissolved'])}, "
          f"Emerged: {len(result['emerged'])}")
    print(f"  Vocab (top 15): {result['vocab_sample']}")
    print(f"  Epoch: {result['epoch']}")
    print(f"  vectors_stale: {_stale_before} -> {bool(engine.fish.vectors_stale)}")
    if engine.fish._unread_lines:
        print(f"  {len(engine.fish._unread_lines)} line(s) could not be read. They are still in the crystal log, as they were.")
    if result.get("failed"):
        print(f"  WARNING: {result['failed']} of {n} crystals kept their OLD vector "
              f"(first error: {result.get('first_error')})", file=sys.stderr)
        sys.exit(2)


def cmd_compact(args):
    """Compact a living fish — drop disused vocab, restore eat speed."""
    engine = _resolve_engine(args)
    n = len(engine.crystals)
    print(f"  Fish: {engine.name} ({n} crystals, "
          f"living={engine.fish.living_vocab})")
    if n == 0:
        print("  Empty fish. Nothing to do.")
        return
    half_life = getattr(args, "half_life", None)
    vocab_before = len(engine.fish.vocab)
    print(f"  Vocab before: {vocab_before} terms. Compacting "
          f"(recency half-life: {half_life if half_life else 'default'})...")
    result = engine.compact(recency_half_life=half_life)
    if result.get("compacted") is False:
        print(f"  Skipped: {result.get('reason', 'unknown')}")
        return
    if not result.get("revectorized"):
        print(f"  Skipped: {result.get('reason', 'unknown')}")
        return
    _commit_maintenance(engine, f"compact: {engine.name} | vocab {vocab_before} -> {result['vocab_size']}")
    print(f"  Done. Vocab: {vocab_before} -> {result['vocab_size']} terms.")
    print(f"  Formations: {result['pre_formation_count']} -> "
          f"{result['post_formation_count']}")
    print(f"  Epoch: {result['epoch']}")


def cmd_speakers(args):
    """Name who said it, on crystals the fish already holds."""
    names = {}
    for n, line in enumerate(args.file.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        cid, tab, speaker = line.partition("\t")
        if not tab or not cid.strip() or not speaker.strip():
            sys.exit(f"  {args.file} line {n}: expected <crystal id><TAB><speaker>. Nothing was changed.")
        if names.get(cid.strip(), speaker.strip()) != speaker.strip():
            sys.exit(f"  {args.file} line {n}: {cid.strip()} is given two speakers. Nothing was changed.")
        names[cid.strip()] = speaker.strip()
    if not names:
        sys.exit(f"  {args.file} names nobody. Nothing was changed.")
    engine = _resolve_engine(args)
    r = engine.name_speakers(names, overwrite=args.overwrite)
    print(f"  {engine.name}: {r['named']} named, {r['unchanged']} already so.")
    for key, why in (("kept", "already had another speaker (--overwrite to change)"),
                     ("missing", "not in this fish"), ("ambiguous", "carried by more than one crystal, left alone")):
        if r[key]:
            print(f"  {len(r[key])} {why}: {', '.join(r[key][:5])}{' ...' if len(r[key]) > 5 else ''}")
    if r["named"]:
        _commit_maintenance(engine, f"speakers: {engine.name} | {r['named']} named")
    if r["missing"] or r["ambiguous"]:
        sys.exit(1)


def cmd_converse(args):
    """Two fish, one conversation."""
    from .converse import serve_converse
    state_dir = Path(args.state_dir) if args.state_dir else None
    # Same rule as http/serve (2.3.2): -n omitted -> the one fish in the state dir, named out loud;
    # several -> refuse and list them. Until now the parser defaulted to "linafish", so
    # `linafish converse` after `go ~/my-writing` served an EMPTY fish of that name for hours.
    serve_converse(
        name=_serve_name(args),
        state_dir=state_dir,
        port=args.port,
        bind=args.bind,
        mind=args.mind,
        token=args.token,
        dedupe=args.dedupe,
    )


def cmd_school(args):
    """The river and the nets. One stream, N fish."""
    from .school import School

    state_dir = Path(args.state_dir) if args.state_dir else None
    central_dir = Path(args.central_dir) if args.central_dir else None
    manifest = Path(args.manifest) if args.manifest else None

    school = School(
        state_dir=state_dir,
        manifest_path=manifest,
        central_state_dir=central_dir,
        dedupe=getattr(args, "dedupe", False),
    )

    action = args.action

    if action == "init":
        school.save_manifest()
        print(f"School initialized at {school.state_dir}")
        print(f"  Manifest: {school.manifest_path}")
        print(f"  Central: {school.central.name} ({len(school.central.crystals)} crystals)")
        print(f"  Members: {len(school.members)}")
        if school.members:
            for name in sorted(school.members):
                config = school.manifest.get("members", {}).get(name, {})
                print(f"    {name}: d={config.get('d', 4.0)}, "
                      f"centroid={'yes' if config.get('subtract_centroid') else 'no'}")

    elif action == "add":
        if not args.target:
            print("Usage: linafish school add <member-name> [-d 2.0] [--centroid]")
            sys.exit(1)
        school.add_member(
            name=args.target,
            d=args.d,
            subtract_centroid=args.centroid,
            min_gamma=args.min_gamma,
        )
        print(f"Added member: {args.target} (d={args.d}, "
              f"centroid={'yes' if args.centroid else 'no'})")

    elif action == "eat":
        if not args.target:
            print("Usage: linafish school eat <text-or-file> [--source label]")
            sys.exit(1)

        target = args.target
        target_path = Path(target)

        if target_path.exists():
            print(f"Feeding {target_path} through school...")
            result = school.eat_path(target_path, source=args.source, speaker=getattr(args, "speaker", None))
            print(f"  Central: +{result['central']['crystals_added']} crystals "
                  f"({result['central'].get('total_crystals', '?')} total)")
            for name, mr in result["members"].items():
                added = mr.get("crystals_added", 0)
                total = mr.get("total_crystals", "?")
                print(f"  {name}: +{added} crystals ({total} total)")
        else:
            # Treat as raw text
            result = school.eat(target, source=args.source, speaker=getattr(args, "speaker", None))
            print(f"  Central: +{result['central'].get('crystals_added', 0)}")
            for name, mr in result["members"].items():
                added = mr.get("crystals_added", 0)
                if added:
                    print(f"  {name}: +{added} (grabbed)")
                else:
                    print(f"  {name}: slid past")

    elif action == "refeed":
        if not args.target:
            print("Usage: linafish school refeed <member-name>")
            sys.exit(1)
        print(f"Refeeding {args.target} from central corpus...")
        result = school.refeed(args.target)
        if "error" in result:
            print(f"Error: {result['error']}")
        else:
            print(f"  Read {result['central_crystals_read']} central crystals")
            print(f"  Fed {result['fed']} to {args.target}")
            print(f"  Result: {result['total_crystals']} crystals, "
                  f"{result['formations']} formations")

    elif action == "status":
        status = school.status()
        print(f"School: {status['member_count']} members")
        print(f"Central ({status['central']['name']}): "
              f"{status['central']['crystals']}c / "
              f"{status['central']['formations']}f / "
              f"epoch {status['central']['epoch']}")
        for name, ms in sorted(status["members"].items()):
            formations_str = ""
            if ms["top_formations"]:
                formations_str = f" [{', '.join(ms['top_formations'][:2])}]"
            print(f"  {name}: {ms['crystals']}c / {ms['formations']}f / "
                  f"d={ms['d']}"
                  f"{' +centroid' if ms['subtract_centroid'] else ''}"
                  f"{formations_str}")

    elif action == "docket":
        print(school.docket())


def cmd_afferent(args):
    """The afferent school-router organ (see linafish.afferent module docstring
    for the full CURATED vs MINED explanation).

    build: scan every member fish under a school directory and write a
    precomputed routing index. Rare, deliberate, offline — the only step
    that does real work.

    route (alias: surface): given that index and a prompt, do the cheap
    sub-millisecond per-turn lookup naming which member(s) should wake.

    The module shipped tested but was only reachable via
    ``python -m linafish.afferent``; this verb closes that gap so it's a
    normal top-level ``linafish`` command like ``school`` or ``soul``.
    """
    from .afferent import build_index, surface_for

    if args.action == "build":
        school_dir = str(args.path)
        index_path = args.prompt[0] if args.prompt else str(Path(school_dir) / "afferent_index.json")
        idx = build_index(school_dir, index_path)
        n = idx["_meta"]["n_members"]
        mode = "auto-curated" if idx["_meta"].get("topics_auto") else "curated"
        print(f"indexed {n} members ({mode} mode) -> {index_path}")
        if idx["_meta"].get("topics_auto"):
            print(f"  note: interest map auto-derived from mined vocab. For sharper "
                  f"routing, curate {Path(school_dir) / 'afferent_topics.json'}")
        for name, fp in sorted(idx["members"].items(), key=lambda x: -x[1]["n_crystals"])[:10]:
            print(f"  {name:18s} {fp['n_crystals']:>6d}cr  ~{','.join(fp['vocab'][:7])}")
    else:  # route / surface
        index_path = str(args.path)
        prompt = " ".join(args.prompt)
        if not prompt:
            print(f'Usage: linafish afferent {args.action} <index_path> "<prompt>"')
            sys.exit(1)
        woke = surface_for(prompt, index_path, k=args.k, mined_threshold=args.mined_threshold)
        if not woke:
            print("  (no member woke for this prompt)")
            return
        for name, info, snip in woke:
            tag = ",".join(info) if isinstance(info, list) else f"score {info}"
            print(f"  {name:16s} {tag:24s}  ~{snip[:70]}")


def cmd_whisper(args):
    """One insight from your fish. What it noticed that you might not have."""
    engine = _resolve_engine(args)

    if not engine.formations:
        print("  Your fish is still learning. Feed it more and check back.")
        return

    from .formations import interpret_formation
    import random

    formations = sorted(engine.formations, key=formation_rank_key, reverse=True)

    # Pick something interesting — not the biggest (obvious) but the second or third
    if len(formations) >= 3:
        f = formations[2]  # Third strongest — surprising, not obvious
    elif len(formations) >= 2:
        f = formations[1]
    else:
        f = formations[0]

    interp = interpret_formation(f)
    rep = f.representative_text[:150].strip()

    print()
    print(f"  Your fish noticed something.")
    print()
    print(f"  {interp}")
    print()
    print(f"  You wrote: \"{rep}\"")
    print()

    # Compare pattern sizes for trend observation
    if len(formations) >= 2:
        biggest = formations[0]
        ratio = biggest.crystal_count / max(f.crystal_count, 1)
        if ratio > 5:
            biggest_interp = interpret_formation(biggest)
            print(f"  (Your strongest pattern: {biggest_interp[:80]}")
            print(f"   This quieter one showed up less often. Sometimes the quiet ones matter more.)")
    print()


def cmd_meditate(args):
    """Bubble up real material from your fish on a theme — the superthink verb.

    Mechanical, not faith-based: it surfaces actual crystals + formations +
    signals, or it surfaces nothing. content/time/model knobs per
    docs/session-instrument/meditate.md.
    """
    engine = _resolve_engine(args)
    if not engine.fish.crystals:
        print("Fish is empty. Feed it first.")
        sys.exit(1)

    out = engine.meditate(
        args.theme, depth=args.depth, top=args.top,
        time_window_days=args.window, dormancy=args.dormancy,
        dormancy_threshold_days=args.dormancy_days,
    )

    # --descend: optional inference-layer crucible. deep is OPT-IN — it does
    # nothing until an endpoint is configured (LINAFISH_LLM_URL). DeepNotConfigured
    # is caught so base meditate never breaks when no endpoint is set.
    descent = None
    if getattr(args, "descend", False):
        try:
            from . import deep
            memory = (deep.recall_diamonds(args.theme, fish=args.diamond_fish)
                      if args.remember else "")
            descent = deep.descend(args.theme, max_depth=args.descend_max,
                                   wide=args.wide, memory=memory)
            if args.remember and descent.get("diamond"):
                deep.eat_diamond(args.theme, descent["diamond"],
                                 descent["stop_reason"], fish=args.diamond_fish)
            out["descent"] = descent
        except Exception as e:
            from . import deep as _d
            out["descent_error"] = (
                str(e) if isinstance(e, _d.DeepNotConfigured)
                else f"descend failed: {e}")

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    if args.json:
        print(json.dumps(out, default=str, indent=2))
        return

    print()
    print(f"  Meditating on: {out['theme']}   [{out['depth']}]")
    print()
    if not out["surfaced"]:
        print("  Nothing surfaced. The fish holds no material on this — "
              "that's an answer too, not a failure.")
        return
    for i, s in enumerate(out["surfaced"], 1):
        print(f"  {i}. ({s['why']})")
        print(f"     {s['text']}")
        print()

    w = out.get("whisper")
    if w:
        print(f"  Whisper — {w['interpretation']}")
        if w.get("representative"):
            print(f"    \"{w['representative']}\"")
        print()

    em = out.get("emergence")
    if em and em.get("highest_phase_label"):
        print(f"  Emergence: phase {em.get('highest_phase')} "
              f"({em['highest_phase_label']})")
        print()

    if out.get("load_bearing"):
        print("  Load-bearing (formations earned through use):")
        for lb in out["load_bearing"]:
            print(f"    {lb['formation']}  "
                  f"(weight={lb['weight_modifier']}, hits={lb['hits']})")
        print()

    # --descend output (the crucible's descent, if requested)
    if descent:
        print(f"  Descent ({descent['stop_reason']}):")
        for r in descent["rungs"]:
            print(f"    rung {r['n']} [{r['status']}] {r['core']}")
        if descent.get("diamond"):
            print()
            print(f"  ◆ Diamond (rung {descent['diamond_rung']}): {descent['diamond']}")
        print()
    elif out.get("descent_error"):
        print(f"  [--descend unavailable] {out['descent_error']}")
        print()


def cmd_soul(args):
    """Generate the .qlp soul file for an existing fish.

    The soul file is the structured cognitive distillation that
    ``linafish go`` already produces during full new-fish builds:
    §CORE dimension signature, top §FORMATIONS with chains and
    keywords, §READING portrait, and §META counts. (§METABOLISM
    and §ACHE sections only render when crystals carry
    `_metabolic` attributes — present on full-pipeline ingestion,
    absent on light-path ingestion like ``listen stdin``. The
    soul still renders the other sections in that case.)

    Why this exists as its own verb: ``linafish go`` only emits a
    soul as a side-effect of building a fresh fish from a source
    directory. Existing fish — ones grown via ``listen stdin``,
    federation room listeners, school facets, or any of the
    ambient-feed paths — never get one. ``linafish soul <name>``
    closes that gap. Run it on any fish to capture the current
    cognitive topology as a portable .qlp.

    Output path: ``<state_dir>/<name>.qlp``. Overwrites prior.

    Added 2026-05-12 §SOUL.ON.DEMAND. The instrument was carrying
    the architecture of how each fish thinks; we just hadn't asked
    it to write it down. For Caroline Marie Dill — she saw deeply
    and loved fiercely.
    """
    from .quickstart import _generate_soul_file

    engine = _resolve_engine(args)

    crystals = list(engine.fish.crystals)
    formations = list(engine.formations)

    if not crystals:
        print(f"  No crystals in fish '{engine.name}' yet — nothing to distill.")
        return

    # Use the live fish.md portrait as the §READING section. If absent
    # (rare for a fish with crystals), §READING comes through empty.
    portrait = ""
    fish_md = engine.fish_file
    if fish_md.exists():
        try:
            portrait = fish_md.read_text(encoding="utf-8", errors="replace")
        except Exception:
            portrait = ""

    soul_path = engine.state_dir / f"{engine.name}.qlp"

    try:
        _generate_soul_file(
            soul_path,
            engine.name,
            formations,
            crystals,
            engine.docs_ingested,
            portrait,
        )
    except Exception as e:
        print(f"  Soul generation failed: {type(e).__name__}: {e}")
        return

    if soul_path.exists():
        size = soul_path.stat().st_size
        print()
        print(f"  Soul: {soul_path}")
        print(f"  Size: {size} bytes  ·  Crystals: {len(crystals)}  ·  Formations: {len(formations)}")
        print()
        print("  Sections rendered: §CORE, §FORMATIONS, §READING, §META")
        if any(getattr(c, "_metabolic", None) for c in crystals):
            print("  Sections rendered: §METABOLISM, §ACHE (crystals carry metabolic data)")
        else:
            print("  Sections skipped:  §METABOLISM, §ACHE (no _metabolic attribute on crystals)")
        print()
    else:
        print(f"  Soul file was not written to {soul_path}.")


# Entries `check` wants before it claims to know you. One number for the verdict and the
# advice: before 2026-11-07 it said "I know you." on formation count alone (16 entries,
# 10 patterns) while its own advice below said it needed about 30 to see clearly.
MATERIAL_BAR = 30


def cmd_check(args):
    """How's your fish doing? Quick health + what to do next."""
    engine = _resolve_engine(args)

    crystals = len(engine.crystals)
    formations = len(engine.formations)

    print(f"  Your fish: {engine.name}")
    print(f"  You've fed me {crystals} entries and I can see {formations} recurring patterns.")
    print()

    # Health assessment
    if crystals == 0:
        print("  I'm empty. Feed me something you've written:")
        print(f"    linafish eat ~/my-journal.txt")
        print(f"    linafish go ~/my-writing/")
    elif crystals < 10:
        print("  I'm still young. I need more of your writing to find patterns.")
        print(f"  Feed me more:  linafish eat ~/more-writing.txt")
    elif formations == 0:
        print("  I have food but no patterns yet.")
        print("  This usually means your writing is very consistent — one voice, one topic.")
        print("  Try feeding me writing from different moods or different days.")
    elif formations == 1:
        print("  I found one big pattern — everything feels the same to me.")
        print("  This is normal for one writer. Two ways to help me see more:")
        print("    1. Feed me writing from different times or topics")
        print("    2. Try: linafish go --centroid ~/writing")
    elif formations <= 5:
        print("  I'm growing. I see a few patterns in how you think.")
        print("  Keep feeding me and the portrait will deepen.")
    elif crystals < MATERIAL_BAR:
        print(f"  A first sketch. I see {formations} patterns, but from {crystals} entries")
        print("  treat them as a guess. About 30 entries and the portrait sharpens.")
    else:
        print("  I know you.")
        print(f"  {formations} patterns found in how you think.")

    print()

    # Show top patterns with interpretations — no jargon
    if formations > 0:
        from .formations import interpret_formation
        top = sorted(engine.formations, key=formation_rank_key, reverse=True)[:3]
        print("  Your strongest patterns:")
        print()
        for f in top:
            interp = interpret_formation(f)
            print(f"    {interp}")
            print()

    # Suggestions
    print("  What to do next:")
    if crystals < MATERIAL_BAR:
        print(f"    Feed me more writing — I need about {MATERIAL_BAR} entries to see clearly")
    else:
        print(f"    Paste {engine.fish_file} into your AI")
        print("    They'll respond as someone who knows how you think")
    print(f"    linafish recall 'a question'  — search my memory")
    print(f"    linafish history              — see how I've grown")


def cmd_bridge(args):
    """Pull-from-external-source verbs.

    Subcommands (via positional `target`):
      notion [--token X] [--fish NAME] [--full] [--dry-run]
    """
    if args.target == "notion":
        from .bridges.notion import pull_notion
        try:
            result = pull_notion(
                token=args.token,
                fish_name=args.fish or "notion",
                state_root=Path(args.state_dir) if args.state_dir else None,
                full=getattr(args, "full", False),
                dry_run=getattr(args, "dry_run", False),
            )
        except RuntimeError as e:
            print(f"Error: {e}")
            sys.exit(1)
        except Exception as e:
            print(f"Error: {type(e).__name__}: {e}")
            sys.exit(1)
        print(f"Notion bridge ({'dry-run' if args.dry_run else 'live'}):")
        print(f"  pages seen:                {result.pages_seen}")
        print(f"  pages deposited:           {result.pages_deposited}")
        print(f"  pages skipped (unchanged): {result.pages_skipped_unchanged}")
        print(f"  pages failed:              {result.pages_failed}")
        if result.errors:
            print("  Errors:")
            for e in result.errors:
                print(f"    - {e}")
        return

    print(f"Unknown bridge target: {args.target}")
    print(f"Available: notion")
    sys.exit(2)


def cmd_style(args):
    """Named voices to think with.

    Subcommands (via positional `action`):
      add NAME 'description' [--voice-from PATH]    create a style
      invoke NAME 'theme' [--top N]                 query a style
      list                                          list all styles
      info NAME                                     show one style
    """
    from .style import (
        add_style,
        info_style,
        invoke_style,
        list_styles,
    )

    state_root = Path(args.state_dir) if getattr(args, "state_dir", None) else None

    if args.action == "add":
        if not args.name or not args.text:
            print("Error: linafish style add NAME 'description' [--voice-from PATH]")
            sys.exit(2)
        voice = Path(args.voice_from).expanduser() if args.voice_from else None
        try:
            sinfo = add_style(args.name, args.text, voice_from=voice, state_root=state_root)
        except FileNotFoundError as e:
            print(f"Error: {e}")
            sys.exit(1)
        print(f"Created style: {sinfo.name}")
        print(f"  Description: {sinfo.description}")
        print(f"  State:       {sinfo.state_dir}")
        print(f"  Crystals:    {sinfo.crystals}")
        print()
        print(f"Feed more:  linafish listen stdin -n {sinfo.name} "
              f"--state-dir {sinfo.state_dir.parent}")
        print(f"Invoke:     linafish style invoke {sinfo.name} '<theme>'")
        return

    if args.action == "list":
        styles = list_styles(state_root=state_root)
        if not styles:
            print("No styles defined.")
            print("Create one: linafish style add <name> '<description>'")
            return
        print(f"{'Name':<20} {'Crystals':>10}  Description")
        print("-" * 60)
        for s in styles:
            print(f"{s.name:<20} {s.crystals:>10}  {s.description[:40]}")
        return

    if args.action == "info":
        if not args.name:
            print("Error: linafish style info NAME")
            sys.exit(2)
        sinfo = info_style(args.name, state_root=state_root)
        if sinfo is None:
            print(f"No style named '{args.name}' found.")
            sys.exit(1)
        print(f"Style:       {sinfo.name}")
        print(f"Description: {sinfo.description}")
        print(f"State:       {sinfo.state_dir}")
        print(f"Crystals:    {sinfo.crystals}")
        return

    if args.action == "invoke":
        if not args.name or not args.text:
            print("Error: linafish style invoke NAME 'theme' [--top N]")
            sys.exit(2)
        try:
            result = invoke_style(
                args.name, args.text,
                top=args.top or 5,
                state_root=state_root,
            )
        except FileNotFoundError as e:
            print(f"Error: {e}")
            sys.exit(1)
        print(f"Style: {result['name']} ({result['crystals']} crystals)")
        if result["description"]:
            print(f"Description: {result['description']}")
        print()
        print(result["recall"])
        return

    print(f"Unknown action: {args.action}")
    sys.exit(2)


def cmd_daily(args):
    """Per-day fish — calendar-indexed cognitive snapshots.

    Subcommands (via positional `action`):
      build [--date YYYY-MM-DD] [--source PATH]... [--pattern GLOB]... [--force]
      list                                              show all daily fish
      info DATE                                         show one date's state
    """
    from .daily import (
        build_daily_fish,
        list_daily_fish,
        today_iso,
        _daily_dir,
        _read_state,
    )

    state_root = Path(args.state_dir) if getattr(args, "state_dir", None) else None

    if args.action == "build":
        date_iso = args.date or today_iso()
        sources = [Path(s).expanduser() for s in (args.source or [])]
        if not sources:
            print("Error: --source PATH required (file or dir to scan for date-matched content)")
            sys.exit(2)
        patterns = list(args.pattern) if args.pattern else None
        try:
            result = build_daily_fish(
                date_iso=date_iso,
                sources=sources,
                patterns=patterns,
                state_root=state_root,
                force=getattr(args, "force", False),
                fish_name_prefix=args.name_prefix or "day",
            )
        except Exception as e:
            print(f"Error: {type(e).__name__}: {e}")
            sys.exit(1)
        if result.skipped_unchanged:
            print(
                f"daily fish for {result.date} unchanged "
                f"({result.parts_count} parts, {result.crystals} crystals)"
            )
            print(f"  --force to rebuild")
        elif result.crystals == 0:
            print(f"daily fish for {result.date}: no matching content found")
            print(f"  Sources scanned: {len(sources)}")
        else:
            print(f"daily fish built for {result.date}:")
            print(f"  fish_dir: {result.fish_dir}")
            print(f"  parts:    {result.parts_count}")
            print(f"  crystals: {result.crystals}")
            print(f"  digest:   {result.seed_digest}")
        return

    if args.action == "list":
        entries = list_daily_fish(state_root=state_root)
        if not entries:
            print("No daily fish found.")
            print("Build one: linafish daily build --source <path>")
            return
        print(f"{'Date':<12} {'Crystals':>10} {'Parts':>7}  Built UTC")
        print("-" * 60)
        for e in entries:
            print(
                f"{e['date']:<12} {e['crystals']:>10} {e['parts_count']:>7}  "
                f"{e['built_at_utc'][:19]}"
            )
        return

    if args.action == "info":
        if not args.date:
            print("Error: linafish daily info YYYY-MM-DD")
            sys.exit(2)
        ddir = _daily_dir(args.date, state_root)
        if not ddir.exists():
            print(f"No daily fish for {args.date}.")
            sys.exit(1)
        state = _read_state(ddir)
        if not state:
            print(f"Directory {ddir} exists but no state file — built with --force?")
            return
        print(f"Daily fish: {state.get('date')}")
        print(f"  fish_name:    {state.get('fish_name', '(unknown)')}")
        print(f"  fish_dir:     {ddir}")
        print(f"  crystals:     {state.get('crystals', 0)}")
        print(f"  parts_count:  {state.get('parts_count', 0)}")
        print(f"  seed_digest:  {state.get('seed_digest', '')}")
        print(f"  built_at_utc: {state.get('built_at_utc', '')}")
        return

    print(f"Unknown action: {args.action}")
    sys.exit(2)


def cmd_keeper(args):
    """Focused single-purpose sub-fish you invoke by name.

    Subcommands (via positional `action`):
      init NAME 'purpose' [--seed PATH]   create a keeper
      invoke NAME 'theme' [--top N]       query a keeper
      list                                list all keepers
      info NAME                           show one keeper's info

    Keepers live at ~/.linafish/<name>-keeper/. The -keeper suffix is
    the marker (so `linafish keeper list` knows what to scan). Feed
    with: linafish listen stdin -n <name>-keeper < material.md
    """
    from .keeper import (
        info_keeper,
        init_keeper,
        invoke_keeper,
        list_keepers,
    )

    state_root = Path(args.state_dir) if getattr(args, "state_dir", None) else None

    if args.action == "init":
        if not args.name or not args.text:
            print("Error: linafish keeper init NAME 'purpose' [--seed PATH]")
            sys.exit(2)
        seed = Path(args.seed).expanduser() if args.seed else None
        try:
            kinfo = init_keeper(args.name, args.text, seed_path=seed, state_root=state_root)
        except FileNotFoundError as e:
            print(f"Error: {e}")
            sys.exit(1)
        print(f"Created keeper: {kinfo.full_name}")
        print(f"  Purpose: {kinfo.purpose}")
        print(f"  State:   {kinfo.state_dir}")
        print(f"  Crystals: {kinfo.crystals}")
        print()
        # Explicit --state-dir: the keeper lives in its own subdir, and `-n` alone only finds
        # it under the DEFAULT root. Run as printed with a custom --state-dir, the old hint
        # fed a brand-new fish of the same name in ~/.linafish instead (review 2026-11-14).
        print(f"Feed:    linafish listen stdin -n {kinfo.full_name} "
              f"--state-dir \"{kinfo.state_dir}\" < material.md")
        print(f"Invoke:  linafish keeper invoke {kinfo.name} '<theme>'")
        return

    if args.action == "list":
        keepers = list_keepers(state_root=state_root)
        if not keepers:
            print("No keepers found.")
            print("Create one: linafish keeper init <name> '<purpose>'")
            return
        print(f"{'Name':<20} {'Crystals':>10}  Purpose")
        print("-" * 60)
        for k in keepers:
            print(f"{k.name:<20} {k.crystals:>10}  {k.purpose[:40]}")
        return

    if args.action == "info":
        if not args.name:
            print("Error: linafish keeper info NAME")
            sys.exit(2)
        kinfo = info_keeper(args.name, state_root=state_root)
        if kinfo is None:
            print(f"No keeper named '{args.name}' found.")
            sys.exit(1)
        print(f"Keeper:   {kinfo.full_name}")
        print(f"Purpose:  {kinfo.purpose}")
        print(f"State:    {kinfo.state_dir}")
        print(f"Crystals: {kinfo.crystals}")
        return

    if args.action == "invoke":
        if not args.name or not args.text:
            print("Error: linafish keeper invoke NAME 'theme' [--top N]")
            sys.exit(2)
        try:
            result = invoke_keeper(
                args.name, args.text,
                top=args.top or 5,
                state_root=state_root,
            )
        except FileNotFoundError as e:
            print(f"Error: {e}")
            sys.exit(1)
        print(f"Keeper: {result['full_name']} ({result['crystals']} crystals)")
        if result["purpose"]:
            print(f"Purpose: {result['purpose']}")
        print()
        if result["persona"]:
            print(f"Persona: {result['persona']}")
            print()
        print(result["recall"])
        return

    print(f"Unknown action: {args.action}")
    sys.exit(2)


def cmd_classify(args):
    """Score a (user_turn, assistant_turn) pair for deposit-worthiness.

    Use as a gate in front of `linafish listen stdin -n <fish>` so the
    corpus doesn't bloat with trivial chitchat. Each turn pair gets a
    score from three signals (doctrine markers, high-value tokens,
    length) and a routing tag. Above --threshold (default 1.5) the
    decision is to deposit.

    Two modes:
      • Args mode: linafish classify --user "..." --assistant "..."
      • JSONL stdin mode: linafish classify --jsonl <<< '{"user":"...","assistant":"..."}'

    Output: DepositDecision as JSON (one per input).

    Configurable via repeatable flags:
      --doctrine-marker PATTERN   (regex; defaults to a generic set)
      --hvt TOKEN                 (substring; default empty)
      --routing-tag NAME=PATTERN  (regex; tag name=pattern; repeatable)
      --target-fish NAME          (where to deposit; default 'linafish')
      --threshold FLOAT           (deposit gate; default 1.5)
    """
    from .classifier import (
        DEFAULT_DOCTRINE_MARKERS,
        DEPOSIT_THRESHOLD,
        classify,
        decision_as_dict,
    )

    # Build per-invocation config
    markers = list(args.doctrine_marker) if args.doctrine_marker else DEFAULT_DOCTRINE_MARKERS
    hvts = list(args.hvt) if args.hvt else []
    routing_tags: dict[str, list[str]] = {}
    for spec in (args.routing_tag or []):
        if "=" not in spec:
            print(f"  [warn] --routing-tag '{spec}' missing '='; skipped")
            continue
        name, pattern = spec.split("=", 1)
        routing_tags.setdefault(name, []).append(pattern)
    threshold = args.threshold if args.threshold is not None else DEPOSIT_THRESHOLD
    target = args.target_fish or "linafish"

    def classify_pair(user_turn: str, assistant_turn: str) -> dict:
        d = classify(
            user_turn,
            assistant_turn,
            doctrine_markers=markers,
            high_value_tokens=hvts,
            routing_tags=routing_tags,
            target_fish_name=target,
            deposit_threshold=threshold,
        )
        return decision_as_dict(d)

    if args.jsonl:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as e:
                print(json.dumps({"_error": f"jsonl parse: {e}", "input": line[:200]}))
                continue
            u = obj.get("user", "") or obj.get("user_turn", "")
            a = obj.get("assistant", "") or obj.get("assistant_turn", "")
            print(json.dumps(classify_pair(u, a)))
    else:
        u = args.user or ""
        a = args.assistant or ""
        if not (u or a):
            print("Error: provide --user and/or --assistant, or use --jsonl mode")
            sys.exit(2)
        print(json.dumps(classify_pair(u, a), indent=2))


def cmd_listen(args):
    """Listen to a source. The fish sits in the stream.

    Dedupe is ON by default (2026-08-09, Olorina's 2.1.0 field report). 2.1.0
    gave ``go`` ``dedupe=True`` so re-running a folder stops re-eating it, and
    the changelog says so — but ``listen`` never got it, and ``listen`` is the
    verb daily automation actually uses. The listener's own ``_is_duplicate``
    is an in-PROCESS set: it dies with the process, so piping the same file
    twice re-ate it every time. Since γ(v,v)=1.0, a crystal present twice
    forms formations out of itself at maximal coupling and drowns the
    cross-document links the fish exists to find — so the cost of the gap was
    never mere size, it was the pattern layer. ``--allow-duplicates`` restores
    the old behaviour for callers who genuinely want repeated identical text
    counted more than once."""
    dedupe = not getattr(args, "allow_duplicates", False)
    # ONE COMMIT PER SESSION, NOT PER EAT (2026-08-09). git_autocommit=True
    # means every eat runs `git commit`, and git stores each version of the
    # crystals JSONL as a full LOOSE object. Measured on a real fish:
    # phoenix-keeper took 1,734 commits in a single feeding session, each
    # re-storing a 379MB file — ~195 GiB of loose objects for ~420 MB of
    # actual fish, and roughly half a terabyte written to the disk in one
    # afternoon. The crystals are already durable without it: every eat
    # appends to the JSONL via _persist_crystal. The commit is a rollback
    # point, and one per stream is what a rollback point is FOR.
    engine = _resolve_engine(args, dedupe=dedupe, git_autocommit=False)
    from .listener import FishListener

    # School mode: auto-discover fish in subdirs and feed all of them
    school = None
    if getattr(args, 'school', False):
        from .school import School
        state_dir = Path(args.state_dir) if args.state_dir else None
        school_dir = (state_dir or Path.home() / ".linafish") / "school"
        if school_dir.exists() and (school_dir / "school.json").exists():
            # Same commit cadence and dedupe as the single-fish path. Without
            # this the school builds its own engines with the library defaults
            # and a stream writes one commit per eat PER MEMBER — the defect
            # this command was rewritten to stop, multiplied by member count.
            school = School(state_dir=school_dir, central_state_dir=state_dir,
                            git_autocommit=False, dedupe=dedupe)
            print(f"  School mode: feeding {len(school.members)} members", file=sys.stderr)

    listener = FishListener(engine, school=school, speaker=getattr(args, "speaker", None))

    def _seal(reason: str = "listen session"):
        """The single commit this stream is allowed. Runs on every exit path
        — clean end, Ctrl-C, or error — because a rollback point that only
        exists when nothing went wrong is not a rollback point."""
        try:
            print(f"  {listener.landed_summary()}")
            print(f"  {listener.refusal_summary()}")
        except Exception:
            pass
        targets = [engine]
        if school is not None:
            # Seal every fish the stream actually fed, not just the one the
            # listener holds — in school mode `engine` ate nothing.
            targets = [school.central, *school.members.values()]
        for target in targets:
            try:
                target.flush(commit=False)
                target.flush_commit(f"listen: {reason}")
            except Exception as exc:                   # never mask the real error
                print(f"  (final commit failed for "
                      f"{getattr(target, 'name', '?')}: {exc})", file=sys.stderr)

    source = args.source
    if source == "stdin":
        try:
            listener.listen_stdin()
        finally:
            _seal("stdin")
    elif source.startswith("mqtt://"):
        # mqtt://[user:pass@]host[:port]/topic,topic2
        # s95 2026-04-13: added user:pass@ support for authenticated brokers
        rest = source[7:]  # strip mqtt://
        if "/" in rest:
            host_port, topics = rest.split("/", 1)
        else:
            host_port = rest
            topics = "+/conv/+"
        # Extract optional user:pass@ prefix
        username = None
        password = None
        if "@" in host_port:
            auth, host_port = host_port.rsplit("@", 1)
            if ":" in auth:
                username, password = auth.split(":", 1)
            else:
                username = auth
        if ":" in host_port:
            host, port = host_port.rsplit(":", 1)
            port = int(port)
        else:
            host = host_port
            port = 1883
        try:
            listener.listen_mqtt(host, port, topics, username=username, password=password)
        finally:
            _seal("mqtt")
    elif source.startswith("folder:"):
        path = source[7:]
        try:
            listener.listen_folder(path, interval=args.interval)
        finally:
            _seal("folder")
    else:
        # Assume it's a folder path
        if Path(source).is_dir():
            try:
                listener.listen_folder(source, interval=args.interval)
            finally:
                _seal("folder")
        else:
            print(f"Unknown source: {source}")
            print("Use: stdin, mqtt://host:port/topic, folder:/path, or a directory path")


def cmd_hunt(args):
    """Run a guppy hunt cycle on a fish — find gaps, dart out, catch, return."""
    from .guppy import Guppy, HUNT_INTERVAL
    from .engine import FishEngine
    state_dir = Path(args.state_dir) if args.state_dir else None
    engine = FishEngine(
        state_dir=state_dir,
        name=args.name,
        d=args.d,
        subtract_centroid=args.centroid,
    )
    guppy = Guppy(engine, hunt_ache=args.ache)
    if args.status:
        print(guppy.status())
    elif args.swim:
        guppy.swim(interval=args.interval)
    else:
        result = guppy.hunt_once()
        print(json.dumps(result, indent=2))


def cmd_emerge(args):
    """Measure emergence metrics on a fish — ν, μ, ρ, Ψ, phase classification."""
    from .engine import FishEngine
    from .emergence import compute_emergence, emergence_gradient, collective_snt, EmergenceMetrics, PHASE_LABELS, _crystal_ops

    state_dir = Path(args.state_dir).expanduser() if args.state_dir else None
    engine = FishEngine(
        state_dir=state_dir,
        name=args.name,
        d=args.d,
        subtract_centroid=args.centroid,
    )

    # Walk formations + crystals; group crystals by formation id
    formations = engine.formations if hasattr(engine, "formations") else []
    crystals = engine.crystals if hasattr(engine, "crystals") else []

    if not formations:
        print(f"Fish '{args.name}' has no formations yet. Feed more and re-eat.")
        return

    # Empty-state diagnostic: emerge measures cognitive operation novelty, and
    # needs crystals whose chains/modifiers have been populated by the cognitive
    # parse layer. Fish built from writeback-only feed paths (session text
    # routed through ingest helpers that skip the parser) land here with empty
    # chains and modifiers across the board, which would make emerge print
    # plausible-looking zeros for every formation. That is misleading — honest
    # empty beats invented zero. Detect and explain.
    has_signal = any(_crystal_ops(c) for c in crystals)
    if not has_signal:
        print(f"Fish '{args.name}' has {len(formations)} formations and {len(crystals)} crystals,")
        print("but none of the crystals carry cognitive-operation data")
        print("(chains / modifiers / cognitive_vector are all empty).")
        print()
        print("`linafish emerge` measures novelty in cognitive operations, so it")
        print("needs crystals that went through the full cognitive parser. Fish")
        print("built by piping session text through writeback hooks or direct")
        print("deposit paths can end up without this layer populated.")
        print()
        print("To get a signal, rebuild the fish from source with:")
        print(f"  linafish go <path-to-writing> --name {args.name}")
        print("which runs the full ingest + parse pipeline.")
        return

    # Group crystals by formation membership
    by_formation = {}
    for f in formations:
        fid = getattr(f, "id", id(f))
        members = getattr(f, "members", None) or getattr(f, "member_ids", [])
        members_set = set(members) if members else set()
        group = [c for c in crystals if getattr(c, "id", None) in members_set]
        by_formation[fid] = group

    grad = emergence_gradient(formations, by_formation)
    collective = collective_snt(grad)

    print(f"Emergence metrics for {args.name} ({len(formations)} formations)\n")
    for f in formations:
        fid = getattr(f, "id", id(f))
        m = grad.get(fid)
        if not m:
            continue
        name = getattr(f, "name", f"formation_{fid}")
        phase_label = PHASE_LABELS[m.phase]
        print(f"  {name}")
        print(f"    nu  (novelty):       {m.novelty_degree:.3f}")
        print(f"    mu  (meta-density):  {m.meta_density:.3f}")
        print(f"    rho (self-ref):      {m.self_ref_density:.3f}")
        print(f"    Psi (mutation rate): {m.mutation_rate:.3f}")
        print(f"    phase:               {m.phase} ({phase_label})")
        print(f"    self-reflection led: {'yes' if m.is_emergent else 'no'}")
        if m.novel_operations:
            print(f"    novel ops:           {', '.join(m.novel_operations[:8])}")
        print()
    print(f"collective SNT: {collective:.3f}")


def cmd_feedback(args):
    """Show usage feedback — which formations earn their weight, which decay."""
    from .feedback import FeedbackLoop
    state_dir = Path(args.state_dir) if args.state_dir else Path.home() / ".linafish"
    state_file = state_dir / f"{args.name}_feedback.json"
    loop = FeedbackLoop(state_path=state_file)
    print(loop.report())


def _detect_install_mode():
    """Return (is_editable, editable_path, location_str).

    Uses linafish.__file__ as ground truth — if the package loads from
    inside site-packages, it's a wheel install; otherwise it's editable.
    This is more reliable than reading direct_url.json which is absent in
    some distribution contexts.
    """
    try:
        import linafish as _lfpkg
        pkg_file = Path(_lfpkg.__file__).resolve()
    except Exception:
        return False, None, "unknown"
    pkg_dir = pkg_file.parent
    # Some Linux distros use dist-packages instead of site-packages.
    _path_str = str(pkg_dir)
    is_editable = not ("site-packages" in _path_str or "dist-packages" in _path_str)
    if is_editable:
        # parent of the linafish/ package dir is the repo root
        return True, str(pkg_dir.parent), str(pkg_dir)
    return False, None, str(pkg_dir)


def _daemon_serves_dir(host: str, port: int, state_dir: Path):
    """-> (name, ours) for a linafish daemon on host:port, or None if it can't be identified.

    2026-11-07: doctor counted any daemon on 8900-8902 as the reader's (Anchor: from a
    fresh HOME it reported another user's converse as yours). /health names the fish_file;
    ours means that file lives in this state dir. /health can hang on a very large fish, so
    fall back to /pfc's "# LiNafish: <name>" line plus <state_dir>/<name>.fish.md existing.
    """
    import urllib.request
    sd = Path(state_dir).resolve()
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/health", timeout=2) as r:
            info = json.loads(r.read(65536).decode("utf-8", errors="replace"))
        fish_file = Path(info.get("fish_file", ""))
        if str(fish_file):
            name = info.get("name") or fish_file.name.replace(".fish.md", "")
            return name, fish_file.parent.resolve() == sd
    except Exception:
        pass
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/pfc", timeout=3) as r:
            first = r.read(300).decode("utf-8", errors="replace").lstrip().splitlines()[0]
        if first.startswith("# LiNafish:"):
            name = first.split(":", 1)[1].strip()
            return name, (sd / f"{name}.fish.md").exists()
    except Exception:
        pass
    return None


def _assess_modes(state_dir=None) -> dict:
    """Tell the caller which 'legs' of the linafish system are live.

    Four modes the software can be used in, in order of dependency:

      - **solo**       — you can read your own fish (fish.md + crystals on disk)
      - **ai_facing**  — an AI can query the fish (HTTP or converse server up)
      - **growing**    — the fish is receiving live input (recent crystal writes)
      - **federation** — cross-mind sync is wired (MQTT creds + converse running)

    For each, returns ``{'status', 'has', 'needs'}``. ``status`` is one of
    ``ready`` / ``partial`` / ``missing``; ``has`` is a short list of
    observed evidence; ``needs`` is the concrete command or config change
    that would unlock the missing pieces.

    Consumed by both ``linafish doctor`` and ``linafish introduce --live``
    so the user on the shell and the AI reading the briefing see the
    same picture of what's available and what's one command away.
    """
    import os
    import time
    import urllib.request

    sd = Path(state_dir) if state_dir else (Path.home() / ".linafish")
    fish_files = sorted(sd.glob("*.fish.md")) if sd.exists() else []

    # Leg 1: solo read
    if fish_files:
        solo_has = [f"{f.name} ({f.stat().st_size // 1024} KB)" for f in fish_files[:3]]
        solo = {"status": "ready", "has": solo_has, "needs": []}
    else:
        solo = {
            "status": "missing",
            "has": [],
            "needs": [
                f"No fish.md in {sd}. Run `linafish go <folder>` or "
                "`linafish eat <folder>` to build your first fish.",
            ],
        }

    # Leg 2: AI-facing — probe local servers. Only daemons serving THIS state dir's
    # fish count (2026-11-07); others are named as not yours, never claimed.
    servers, foreign = {}, []
    for port in (8900, 8901, 8902):
        kind = None
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{port}/")
            with urllib.request.urlopen(req, timeout=1.0) as resp:
                body = resp.read().decode("utf-8", "replace")
            try:
                data = json.loads(body)
                if isinstance(data, dict) and "service" in data:
                    kind = "converse"
            except json.JSONDecodeError:
                pass
            if kind is None and "LiNafish" in body:
                kind = "http"
        except Exception:
            continue
        if kind is None:
            continue
        ident = _daemon_serves_dir("127.0.0.1", port, sd)
        if ident and ident[1]:
            servers[port] = kind
        else:
            who = f"'{ident[0]}'" if ident else "an unidentified fish"
            foreign.append(f":{port} serves {who}, not a fish in {sd}")

    if servers:
        ai_has = [f"{kind} on :{port}" for port, kind in sorted(servers.items())]
        ai = {"status": "ready", "has": ai_has, "needs": []}
    else:
        ai = {
            "status": "missing",
            "has": [],
            "needs": [
                "No server for this state dir on 8900/8901/8902. Run `linafish http -n <fish>` "
                "(AI-facing) or `linafish converse --mind <name>` "
                "(federation-facing).",
            ] + [f"(Port in use by another fish: {f})" for f in foreign],
        }

    # Leg 3: growing — has the fish been written to recently?
    growing_signals = []
    if fish_files:
        crystal_files = list(sd.glob("*_crystals.jsonl"))
        recent = [
            f for f in crystal_files
            if (time.time() - f.stat().st_mtime) < 3600
        ]
        if recent:
            growing_signals.append(
                f"{len(recent)} fish had new crystals in the last hour"
            )
    if growing_signals:
        grow = {"status": "ready", "has": growing_signals, "needs": []}
    elif fish_files:
        grow = {
            "status": "partial",
            "has": ["fish exists but idle"],
            "needs": [
                "Fish is static right now. Hook it to live input via "
                "`linafish watch <folder>`, `linafish listen stdin`, or a "
                "Stop-hook that POSTs your turn outputs to /eat.",
            ],
        }
    else:
        grow = {
            "status": "missing",
            "has": [],
            "needs": ["Build a fish first (see solo mode)."],
        }

    # Leg 4: federation — MQTT creds present AND a converse server up
    mqtt_user = bool(os.environ.get("LINAFISH_MQTT_USER"))
    mqtt_pass = bool(os.environ.get("LINAFISH_MQTT_PASS"))
    mqtt_creds = mqtt_user and mqtt_pass
    has_converse = any(kind == "converse" for kind in servers.values())

    fed_has = []
    fed_needs = []
    if mqtt_creds:
        fed_has.append("LINAFISH_MQTT_USER + LINAFISH_MQTT_PASS set")
    else:
        fed_needs.append(
            "Set LINAFISH_MQTT_USER and LINAFISH_MQTT_PASS in the shell or "
            "service manager (for authenticated brokers). Open brokers "
            "accept anonymous."
        )
    if has_converse:
        fed_has.append("converse server up — peers can GET/POST /crystals")
    else:
        fed_needs.append(
            "Run `linafish converse --mind <name>` so other fish can sync "
            "crystals with yours."
        )

    if mqtt_creds and has_converse:
        fed = {"status": "ready", "has": fed_has, "needs": []}
    elif mqtt_creds or has_converse:
        fed = {"status": "partial", "has": fed_has, "needs": fed_needs}
    else:
        fed = {"status": "missing", "has": [], "needs": fed_needs}

    return {
        "solo": solo,
        "ai_facing": ai,
        "growing": grow,
        "federation": fed,
    }


def _probe_port_for_introduce(port: int, timeout: float = 1.0):
    """Probe a port and identify the server type. Returns dict or None.

    Used by the `linafish introduce --live` path to generate a briefing
    that matches what's actually running instead of what might
    theoretically exist. Adapted from THX's standalone
    `dynamic_introduce.py` patch.
    """
    import urllib.request
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            # Converse returns JSON with "service" key
            try:
                data = json.loads(body)
                if isinstance(data, dict) and "service" in data:
                    return {
                        "type": "converse",
                        "port": port,
                        "mind": data.get("mind", "unknown"),
                        "fish": data.get("fish", "unknown"),
                        "crystals": data.get("crystals", 0),
                        "formations": data.get("formations", 0),
                        "routes": [
                            "GET  /crystals  — pull crystals (for other fish)",
                            "GET  /minds     — list source minds",
                            "GET  /pfc       — formations codebook",
                            "GET  /health    — engine stats",
                            "POST /eat       — deposit text",
                            "POST /taste     — semantic query",
                        ],
                    }
            except json.JSONDecodeError:
                pass
            # HTTP server returns a text blurb containing "LiNafish"
            if "LiNafish" in body:
                return {
                    "type": "http",
                    "port": port,
                    "routes": [
                        "GET  /boot      — warm boot (primer + fish)",
                        "GET  /pfc       — formations codebook",
                        "GET  /health    — engine stats (JSON)",
                        "GET  /fish      — raw fish.md",
                        "POST /eat       — deposit text",
                        "POST /taste     — semantic query",
                        "POST /match     — tight recall",
                    ],
                }
    except Exception:
        return None
    return None


def _dynamic_introduce_text():
    """Generate a live briefing based on which servers respond on 8900-8902.

    THX's insight: `linafish introduce` prints AGENTS.md which documents
    routes that may not exist on whichever server the AI is actually
    talking to. The static text mixes HTTP and converse routes in one
    doc. Live-probing the common ports and emitting a briefing keyed to
    what responds fixes the mismatch at read-time.
    """
    servers = {}
    for port in (8900, 8901, 8902):
        info = _probe_port_for_introduce(port)
        if info:
            servers[port] = info

    lines = [
        "# LiNafish — What's Live Right Now",
        "",
        "You are an AI. Your user has linafish installed. This tells you",
        "what endpoints are actually running and how to use them.",
        "",
    ]

    if not servers:
        lines.extend([
            "**No servers detected.** The fish exists but isn't serving.",
            "The user may have a fish.md file you can read directly.",
            "Ask them to run `linafish http -n <name>` to start a server.",
            "",
        ])
    else:
        lines.append(f"**{len(servers)} server(s) detected:**")
        lines.append("")
        for port, info in sorted(servers.items()):
            stype = info["type"].upper()
            lines.append(f"## {stype} Server (:{port})")
            if info["type"] == "converse":
                lines.append(f"  Mind: {info['mind']}")
                lines.append(
                    f"  Fish: {info['fish']} "
                    f"({info['crystals']} crystals, "
                    f"{info['formations']} formations)"
                )
            lines.append("  Routes:")
            for route in info["routes"]:
                lines.append(f"    {route}")
            lines.append("")

    # Modes assessment — what legs of the system are live, what's missing
    modes = _assess_modes()
    mode_labels = {
        "solo": "Solo (read your own fish)",
        "ai_facing": "AI-facing (an AI can query the fish)",
        "growing": "Growing (fish learns from live input)",
        "federation": "Federation (cross-mind crystal sync)",
    }
    status_icon = {"ready": "[ready]  ", "partial": "[partial]", "missing": "[missing]"}

    lines.append("## Modes available right now")
    lines.append("")
    for key, label in mode_labels.items():
        m = modes[key]
        lines.append(f"  {status_icon[m['status']]} {label}")
        for h in m["has"][:2]:
            lines.append(f"     · {h}")
        for n in m["needs"][:1]:
            lines.append(f"     → {n}")
    lines.append("")

    lines.extend([
        "## How to Use This",
        "",
        "1. **READ /pfc first.** It returns the Primary Formation Codebook —",
        "   cognitive patterns, not topic tags. Absorb the shape.",
        "",
        "2. **QUERY /taste** when you want to ground a response in the user's",
        "   actual thinking instead of your own priors.",
        "",
        "3. **DEPOSIT /eat** only for substantive moments — corrections,",
        "   insights, surprises. Not every turn. The fish has recency bias",
        "   if you flood it.",
        "",
        "4. **Don't** treat formations as personality labels. They're verb",
        "   states (KO=know, TE=test, SF=structure, CR=relate, IC=want,",
        "   DE=specialize, EW=act, AI=reflect). Use them to calibrate your",
        "   response shape, not to categorize the human.",
        "",
        "## If No Servers Are Running",
        "",
        "Check for a fish.md file in ~/.linafish/ or ask the user to paste it.",
        "The fish.md IS the cognitive overlay — it works even without a server.",
        "Run `linafish doctor` for full health check.",
        "",
        "---",
        "*LiNafish. Named for Caroline Marie Dill (2001-2023).*",
    ])

    return "\n".join(lines)


def cmd_introduce(args):
    """Print AGENTS.md — the AI-facing introduction to linafish.

    Designed for consumption by AI assistants that land on a user's box and
    need to understand what linafish is, what endpoints are live, and how
    to use it. Run `linafish introduce` and feed the output to the AI.

    With ``--live`` the static AGENTS.md is replaced by a dynamic probe
    of ports 8900-8902 that generates a briefing matching whichever
    server(s) are actually responding. Addresses THX's observation that
    a bare `linafish introduce` documents converse routes (/minds,
    /crystals) that don't exist on the HTTP server an AI may actually
    be talking to.

    Resolution order (first hit wins) for the default static path:
      1. importlib.resources — package-data, works in wheels AND editable
      2. repo root AGENTS.md (editable install fallback)
      3. inline minimal briefing (last-resort safety net)
    """
    if getattr(args, "live", False):
        print(_dynamic_introduce_text())
        return

    # Primary path: importlib.resources reads the file bundled as package data.
    # This works for both wheel installs AND editable installs because the
    # editable install's package-data include rule picks up the same file.
    try:
        from importlib.resources import files as _res_files
        agents_res = _res_files("linafish").joinpath("data", "AGENTS.md")
        if agents_res.is_file():
            print(agents_res.read_text(encoding="utf-8"))
            return
    except Exception:
        pass

    # Fallback 1: repo root (editable install where package-data isn't picked up)
    try:
        import linafish as _pkg
        pkg_dir = Path(_pkg.__file__).resolve().parent
        repo_root_agents = pkg_dir.parent / "AGENTS.md"
        if repo_root_agents.exists():
            print(repo_root_agents.read_text(encoding="utf-8"))
            return
    except Exception:
        pass

    # Fallback: inline briefing. Kept as close to AGENTS.md as possible so
    # the worst-case rendering still teaches the AI something useful.
    print(
        "LiNafish for AI assistants\n"
        "==========================\n"
        "\n"
        "linafish is a LOCAL cognitive overlay on your user's writing. It is\n"
        "NOT a database, NOT RAG, NOT psychological profiling. It's a compressed\n"
        "representation of HOW your user thinks, read via HTTP endpoints.\n"
        "\n"
        "## Endpoints (localhost only by default)\n"
        "\n"
        "  GET  http://127.0.0.1:8901/health   — stats + frozen + d + top formations\n"
        "  GET  http://127.0.0.1:8901/pfc      — Primary Formation Codebook (JSON)\n"
        "  POST http://127.0.0.1:8901/taste    — semantic query {text, k}\n"
        "  POST http://127.0.0.1:8901/eat      — deposit a crystal {text}\n"
        "\n"
        "Most installs only expose :8901. Run `linafish doctor` to confirm.\n"
        "\n"
        "## Three things you can do\n"
        "\n"
        "1. READ /pfc at the start of every conversation. It returns structured\n"
        "   JSON — prefer it over pasting fish.md markdown. Each formation is a\n"
        "   cognitive verb state (KO/TE/SF/CR/IC/DE/EW/AI), not a topic tag.\n"
        "\n"
        "2. QUERY /taste when you want to ground a response in your user's\n"
        "   actual writing instead of your own priors. Returns top-k crystals\n"
        "   with relevance scores.\n"
        "\n"
        "3. DEPOSIT /eat only for substantive moments — corrections they made,\n"
        "   insights that landed, things you were wrong about. Not every turn.\n"
        "\n"
        "## What NOT to do\n"
        "\n"
        "- Don't reconstruct source text from formations\n"
        "- Don't treat formations as topic labels\n"
        "- Don't flood /eat with your own outputs (recency bias trap)\n"
        "- Don't assume the fish is complete — early formations are provisional\n"
        "\n"
        "Run `linafish doctor` for install + daemon health.\n"
        "Run `linafish capabilities` for the full module + command map.\n"
        "Run `linafish update` to upgrade.\n"
        "\n"
        "(Full AGENTS.md should ship with the package; this is the safety fallback.)\n"
    )


class _Growth:
    """How much a fish grew lately, from the times its crystals carry (#86).

    File size says a fish is there, not that it is being fed. Counted from the crystals themselves,
    so doctor stays read-only and two people asking don't reset each other's count."""

    SPANS = ((3600, "hour"), (86400, "24 hours"), (7 * 86400, "7 days"))

    def __init__(self, now=None):
        from datetime import timezone
        self.now = now or datetime.now(timezone.utc)
        self.counts = [0] * len(self.SPANS)
        self.newest, self.source = None, ""

    def add(self, ts, source=None):
        from datetime import timezone
        try:
            t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        except ValueError:
            return                      # no time on it: not counted, never guessed
        t = t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t
        age = (self.now - t).total_seconds()
        for i, (span, _) in enumerate(self.SPANS):
            self.counts[i] += age <= span
        if self.newest is None or t > self.newest:
            self.newest, self.source = t, source or ""

    def line(self) -> str:
        if self.newest is None:
            return "grew: unknown (no crystal here carries a time)"
        age = max(0, (self.now - self.newest).total_seconds())
        for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute"), (1, "second")):
            if age >= size or size == 1:
                n = int(age // size)
                break
        grew = ", ".join(f"{c:,} in the last {name}" for c, (_, name) in zip(self.counts, self.SPANS))
        return (f"grew: {grew}; newest {n} {unit}{'s' if n != 1 else ''} ago"
                + (f", from {str(self.source)[:60]}" if self.source else ""))


def cmd_doctor(args):
    """Health check for your linafish install and (optionally) a specific fish.

    Prints, in this order:
      - Python + linafish version and install mode (editable vs wheel)
      - Optional dependency availability
      - Live daemon/service detection on default ports
      - If --name given: fish health (crystal count, formation count, freshness)
      - Whether a newer version is available on PyPI (if --check-updates)
      - Suggested next commands if anything looks off

    Read-only. Never modifies anything. Safe to run whenever.
    """
    import importlib.metadata as md
    import platform

    print("=" * 60)
    print("linafish doctor")
    print("=" * 60)
    print()

    # -- Python + linafish core --
    print(f"Python:       {platform.python_version()} ({sys.executable})")
    # Prefer the in-source __version__ because on editable installs
    # (`pip install -e .`) the dist-info metadata can lag behind
    # pyproject.toml until the next pip reinstall, leading to doctor
    # reporting a stale version for anyone dev-working on the package.
    # Fall back to importlib.metadata for the wheel-install case.
    try:
        import linafish as _lfpkg
        version = getattr(_lfpkg, "__version__", None) or md.version("linafish")
    except Exception:
        try:
            version = md.version("linafish")
        except Exception:
            version = "unknown"
    print(f"linafish:     {version}")

    is_editable, editable_path, location = _detect_install_mode()
    if is_editable:
        print(f"Install mode: editable at {editable_path}")
    else:
        print(f"Install mode: wheel ({location})")
    print()

    # -- Install skew: is the code that RUNS the newest code on this box? --
    # Offline, filesystem-only. Silent on a healthy single-install machine.
    # Added 2026-08-31 after two linafish copies on one box (pipx 2.2.1.dev0
    # and pip --user 2.2.0) let the OLDER one execute for two nights while
    # every check stayed green, because every check read the repo.
    try:
        from .install_health import find_installs, format_skew, skew_report

        _rep = skew_report()
        _installs = _rep.get("installs") or []
        if len(_installs) > 1:
            print(f"Installs found on this box: {len(_installs)}")
            for _i in _installs:
                _mark = "->" if _i["executing"] else "  "
                print(f"  {_mark} {_i['version']:<14} {_i['path']}")
            _skew = format_skew(_rep)
            if _skew:
                print(_skew)
            else:
                print("  The executing copy is the newest one present.")
        else:
            print("Installs found on this box: 1 (no skew)")
        print()
    except Exception as _e:  # never let the auditor break the audit
        print(f"Install skew check unavailable: {_e}")
        print()

    # -- Optional dependencies --
    print("Optional dependencies:")
    deps = [
        ("numpy", "fast", "fast math for crystallizer_v3"),
        # PyMuPDF >= 1.24 ships both names and `import fitz` prints a FutureWarning
        # on stderr; probe the new name first so a health check does not warn.
        ("pymupdf|fitz", "pdf", "PyMuPDF — PDF reader"),
        ("docx", "docx", "python-docx — Word reader"),
        ("pptx", "pptx", "python-pptx — PowerPoint reader"),
        ("yaml", "yaml", "PyYAML — YAML reader"),
        ("striprtf", "rtf", "striprtf — RTF reader"),
        ("requests", "http", "HTTP client for crystallizer API"),
        ("paho.mqtt.client", "mqtt", "MQTT client for room listener"),
    ]
    for mod, extra, desc in deps:
        mark = "[ ]"
        for cand in mod.split("|"):
            try:
                __import__(cand)
                mark = "[+]"
                break
            except ImportError:
                continue
        print(f"  {mark} {extra:8} {desc}")
    print()

    # -- Live daemons --
    print("Live daemons on default ports:")
    import socket
    import urllib.request
    my_dir = (Path(args.state_dir) if getattr(args, "state_dir", None)
              else Path.home() / ".linafish").resolve()

    def _probe(host, port, label):
        # 2026-11-07: a listening port is not "your" daemon. From a fresh HOME, doctor
        # printed [+] for whatever held :8901 (another user's or state dir's fish). A live
        # daemon's /health names its fish_file; only a fish in this state dir counts.
        try:
            s = socket.create_connection((host, port), timeout=0.3)
            s.close()
        except Exception:
            return f"  [ ] {label} at {host}:{port} (not listening)"
        ident = _daemon_serves_dir(host, port, my_dir)
        if ident is None:
            return (f"  [?] {label} at {host}:{port} (something is listening; "
                    f"could not confirm it serves this state dir)")
        name, ours = ident
        if ours:
            return f"  [+] {label} at {host}:{port} serving your fish '{name}'"
        return (f"  [-] {label} at {host}:{port} serving '{name}' "
                f"(not yours: another state dir)")
    print(_probe("127.0.0.1", 8901, "converse"))
    print(_probe("127.0.0.1", 8902, "converse (second)"))
    print(_probe("127.0.0.1", 8900, "http server"))
    print()

    # -- Fish health --
    if getattr(args, "name", None):
        print(f"Fish: {args.name}")
        state_dir = Path(args.state_dir) if args.state_dir else Path.home() / ".linafish"
        fish_file = state_dir / f"{args.name}.fish.md"
        state_file = state_dir / f"{args.name}_v3_state.json"
        crystals_file = state_dir / f"{args.name}_crystals.jsonl"
        for f in (fish_file, state_file, crystals_file):
            if f.exists():
                size = f.stat().st_size
                mtime = datetime.fromtimestamp(f.stat().st_mtime).isoformat(timespec="seconds")
                print(f"  [+] {f.name}  ({size:,} bytes, modified {mtime})")
            else:
                print(f"  [ ] {f.name}  (missing)")

        # Crystal count + quick stats
        if crystals_file.exists():
            try:
                count = 0
                lens = []
                grown = _Growth()
                with crystals_file.open("r", encoding="utf-8", errors="replace") as fh:
                    for line in fh:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            d = json.loads(line)
                            count += 1
                            lens.append(len(d.get("text", "")))
                            grown.add(d.get("ts"), d.get("source"))
                        except Exception:
                            continue
                if lens:
                    avg = sum(lens) / len(lens)
                    maxlen = max(lens)
                    print(f"  crystals: {count:,}  avg text: {avg:.0f} chars  max: {maxlen:,}")
                    print(f"  {grown.line()}")
                    if maxlen <= 300 and count > 10:
                        print(f"  WARNING: max crystal text is {maxlen} chars — you may be on a pre-fix")
                        print(f"           linafish that truncates at 300 chars. `linafish update`.")
            except Exception as e:
                print(f"  (could not read crystals: {e})")

        # -- Stale vectors (2.5): a large fish that earned a new basis but was not revectorized --
        for _sf in sorted(state_dir.glob("*_v3_state.json")):
            try:
                _st = json.loads(_sf.read_text(encoding="utf-8"))
                _vs = _st.get("vectors_stale") if isinstance(_st, dict) else None
                if _vs:
                    _fn = _sf.name[:-len("_v3_state.json")]
                    print(f"  [!] fish '{_fn}': STALE vectors since epoch {_vs.get('since_epoch')}: {_vs.get('reason')}")
                    print(f"      run: linafish revectorize -n {_fn} --state-dir {state_dir}")
            except Exception as e:
                print(f"    (could not read stale flag in {_sf.name}: {e})")

        # -- Heart liveness (2.0 invariant 6) --
        # Fail-silent + quiet-is-valid compose into an organ whose permanent
        # death presents exactly like contemplation. The heart writes its own
        # beat log so the two are separable; reading it is the only way anyone
        # can tell. Quiet stays valid; silence about the silence does not.
        try:
            from .heart import read_beat_log
            beats = read_beat_log(state_dir, limit=200)
            print("  heart:")
            if not beats:
                print("    [ ] no beat log — heart has never fired here.")
                print("        (`linafish heart \"...\"` from your per-turn hook)")
            else:
                inert = [b for b in beats if b.get("inert")]
                fired = [b for b in beats if not b.get("inert") and not b.get("gated")]
                surfaced = sum(1 for b in fired if b.get("surfaced", 0) > 0)
                last = beats[-1]
                print(f"    beats logged: {len(beats)}  fired: {len(fired)}  "
                      f"surfaced: {surfaced}  last: {last.get('ts', '?')}")
                if inert and inert[-1] is beats[-1]:
                    print(f"    [!] INERT — {inert[-1]['inert']}. The organ is not")
                    print(f"        configured, which is NOT the same as quiet.")
                elif fired and surfaced == 0:
                    print(f"    [!] SILENT — {len(fired)} beats, 0 surfaced anything.")
                    print(f"        Quiet is valid, but never surfacing across many")
                    print(f"        beats is what a dead organ looks like. Check the")
                    print(f"        family paths in heart.toml resolve to real fish.")
        except Exception as e:
            print(f"    (could not read beat log: {e})")
        print()

        # -- Usage signal liveness (2.0 invariant 1, deliberate half) --
        # An empty usage store and a clean one are indistinguishable from the
        # outside. Only a store that MOVES proves the feedback channel is live.
        # Two real builds froze here for opposite reasons: an ambient server
        # loop recording everything (noise pinned at the weight ceiling), and a
        # heartbeat on a read verb that recorded nothing at all. Both pass a
        # check that only asks "does ambient write?". This one asks the other
        # question.
        feedback_file = state_dir / f"{args.name}_feedback.json"
        print("  usage signal:")
        if not feedback_file.exists():
            print(f"    [ ] {feedback_file.name} missing — no usage recorded yet.")
        else:
            try:
                import json as _json
                from datetime import datetime as _dt, timezone as _tz
                fb = _json.loads(feedback_file.read_text(encoding="utf-8") or "{}")
                usage = fb.get("usage", fb) if isinstance(fb, dict) else {}
                entries = len(usage) if isinstance(usage, dict) else 0
                total_hits = 0
                unhelpful = 0
                if isinstance(usage, dict):
                    for e in usage.values():
                        if isinstance(e, dict):
                            total_hits += int(e.get("hits", 0) or 0)
                            unhelpful += int(e.get("unhelpful", 0) or 0)
                # Age from the PROPERTY (when usage was last recorded), never
                # the PROXY (when the file was last written). Any save, reshape,
                # backup or migration moves mtime without recording a hit, so an
                # mtime-based FROZEN goes quiet exactly when it should fire.
                # Measured divergence on a live store: 2h47m between the two
                # (Olorina, 2026-07-31, adversarial review of this panel).
                # mtime is the fallback ONLY for stores carrying no timestamps —
                # and the panel names which one it used, because a check whose
                # thesis is "an empty signal and a clean signal are
                # indistinguishable" must not report a number without saying
                # what it measured.
                now_ts = _dt.now(_tz.utc).timestamp()
                stamps = [
                    float(e.get("last_used", 0) or 0)
                    for e in (usage.values() if isinstance(usage, dict) else [])
                    if isinstance(e, dict)
                ]
                newest = max(stamps) if stamps else 0.0
                if newest > 0:
                    age_seconds = now_ts - newest
                    age_source = "last_used"
                else:
                    age_seconds = now_ts - feedback_file.stat().st_mtime
                    age_source = "file mtime (no last_used in store)"
                age_days = age_seconds / 86400.0
                # Print resolution, never a bare floor. 10.7 hours rendering as
                # "0d" read as "today" and nearly shipped a false all-clear
                # (Olorina, same review). A correctly-formed value that hides
                # its resolution is the same disease in a smaller font.
                if age_days < 1:
                    age_str = f"{age_seconds / 3600.0:.1f}h"
                else:
                    age_str = f"{age_days:.1f}d"
                print(f"    formations recorded: {entries:,}  hits: {total_hits:,}")
                print(f"    last recorded use: {age_str} ago  (measured by: {age_source})")
                if age_days >= 14:
                    print(f"    [!] FROZEN — no usage recorded in {age_days:.1f} days.")
                    print(f"        If a heartbeat/ambient reader is your only caller, that is")
                    print(f"        correct (NO-HEAT). If you have been querying deliberately,")
                    print(f"        the deliberate half is not recording — check LINAFISH_NO_HEAT")
                    print(f"        is not set on the process doing the choosing.")
                # SUSPECT keys on RATE — hits per day for a single formation —
                # because rate is the only thing that actually separates "a
                # timer fired" from "a mind chose".
                #
                # It does NOT key on `unhelpful == 0`: nothing in the engine
                # calls hit(helpful=False), so that is structural and would fire
                # on every healthy store (a check that always fires spends the
                # alarm, the mirror of a check that cannot fail).
                #
                # It does NOT key on weight saturation either. Measured on both
                # reference boxes 2026-07-31: the decay branch is unreachable, so
                # `weight_modifier` is exactly `min(3.0, 1.1**hits)` — 12 hits
                # pins ANY formation at the ceiling (43/43 and 236/236, no
                # exceptions). "Pinned at ceiling" therefore just means "used
                # twelve times", which is a statement about VOLUME, not about
                # who did the using — it is true of any mature deliberate store,
                # so that check would not fail, it would AGE into a false alarm
                # (Olorina, §THE.WEIGHT.IS.THE.COUNTER).
                #
                # Rate is measurable and implausibility is the point: an
                # unattended ~34s cadence is ~2,500 hits/day on one formation;
                # deliberate use on a healthy store runs under 1/day. Where the
                # store predates `first_used` the span is unknown, and the panel
                # DECLINES TO JUDGE and says so rather than guessing — an
                # unmeasurable quantity reported as a pass is the whole disease.
                # Nothing in the engine ever calls hit(helpful=False), so a
                # zero unhelpful count is STRUCTURAL — keying on it would fire
                # on every healthy store past a threshold, which is a false-
                # alarm generator wired into a diagnostic (the mirror of a
                # check that cannot fail: a check that always fires).
                # What actually separates a timer from a reader is the SHAPE:
                # deliberate use is heavy-tailed (measured on a healthy store:
                # 9% of formations at the weight ceiling, median 2 hits, max
                # 54), while an unattended cadence saturates uniformly (the
                # observed pathological store: ceiling-pinned across the top,
                # ~70,000 hits per formation). Saturation is the signal.
                RATE_ALARM = 50.0        # hits/day on ONE formation
                MIN_SPAN_HOURS = 1.0     # below this, rate is noise
                worst_name, worst_rate = None, 0.0
                measurable = 0
                for fname, e in (usage.items() if isinstance(usage, dict) else []):
                    if not isinstance(e, dict):
                        continue
                    first = float(e.get("first_used", 0) or 0)
                    last = float(e.get("last_used", 0) or 0)
                    hits = int(e.get("hits", 0) or 0)
                    if first <= 0 or last <= first:
                        continue
                    span_h = (last - first) / 3600.0
                    if span_h < MIN_SPAN_HOURS:
                        continue
                    # Count ONLY hits observed inside the measured span. Hits
                    # accumulated before first_used was recorded belong to a
                    # window we did not measure, and mixing them in produces a
                    # quotient over two different spans — which is not a rate.
                    observed = hits - int(e.get("hits_baseline", 0) or 0)
                    if observed <= 0:
                        continue
                    # measurable is incremented AFTER both guards, so the
                    # reported denominator matches what was actually measured.
                    measurable += 1
                    rate = observed / (span_h / 24.0)
                    if rate > worst_rate:
                        worst_name, worst_rate = fname, rate

                if measurable == 0:
                    print(f"    rate: not measurable (no first_used timestamps yet) — "
                          f"SUSPECT declines to judge.")
                else:
                    print(f"    peak rate: {worst_rate:.1f} hits/day "
                          f"({worst_name}) across {measurable} measurable formations")
                    if worst_rate >= RATE_ALARM:
                        print(f"    [!] SUSPECT — {worst_rate:,.0f} hits/day on a single "
                              f"formation is faster than choosing.")
                        print(f"        That is a cadence, not a reader. Check that an")
                        print(f"        ambient caller (resident server, heartbeat) is not")
                        print(f"        heating this store; ambient callers must run with")
                        print(f"        no_heat.")
            except Exception as e:
                print(f"    (could not read usage store: {e})")
        print()

    # -- Version check against PyPI (optional) --
    if getattr(args, "check_updates", False):
        print("Checking for updates on PyPI...")
        try:
            import urllib.request
            req = urllib.request.Request("https://pypi.org/pypi/linafish/json",
                                         headers={"User-Agent": "linafish-doctor/1.0"})
            with urllib.request.urlopen(req, timeout=5) as r:
                data = json.loads(r.read().decode("utf-8"))
            latest = data.get("info", {}).get("version", "unknown")
            print(f"  Latest on PyPI: {latest}")
            from .update_check import is_newer
            if is_newer(latest, version) and not is_editable:
                print(f"  [!] You're on {version}, latest is {latest}. Run `linafish update`.")
            elif is_editable:
                print(f"  (editable install — pull git instead of running update)")
            elif is_newer(version, latest):
                print(f"  [+] You're ahead of PyPI ({version} > {latest}) — a dev or unreleased build.")
            else:
                print(f"  [+] You're up to date.")
        except Exception as e:
            print(f"  (PyPI check failed: {e})")
        print()

    # -- Fish locks --
    # Scan for stale lockfiles held by dead PIDs (parallel to the
    # .git/index.lock catch every git tool ships). See linafish.locks
    # for the doctrine. Default: print one-line summary + warnings only;
    # --scan-locks prints per-lock detail; --fix-locks offers interactive
    # removal of stale ones.
    from .locks import scan_locks, remove_lock
    state_root = Path(args.state_dir) if getattr(args, "state_dir", None) else None
    locks = scan_locks(state_root=state_root)
    stale = [e for e in locks if e.stale]
    print(f"Fish locks: {len(locks)} found, {len(stale)} stale")
    if getattr(args, "scan_locks", False) and locks:
        for e in locks:
            mark = "[!]" if e.stale else "[+]"
            pid_label = (
                "alive" if e.pid_alive is True
                else "dead" if e.pid_alive is False
                else "indeterminate"
            )
            print(
                f"  {mark} {e.path}  "
                f"(age {e.age_seconds}s, pid {e.pid} {pid_label})"
            )
    if stale and not getattr(args, "fix_locks", False):
        for e in stale:
            print(
                f"  [!] stale: {e.path} "
                f"(age {e.age_seconds}s, pid {e.pid} dead) "
                f"— rerun with --fix-locks to remove"
            )
    if getattr(args, "fix_locks", False) and stale:
        for e in stale:
            ok, msg = remove_lock(Path(e.path))
            print(f"  {'[+]' if ok else '[!]'} {msg}")
    print()

    # -- Modes available --
    # Tells the user which 'legs' of the linafish system are currently
    # usable and what concrete command would unlock a missing one. Same
    # assessment powers `linafish introduce --live` so the AI reading
    # the briefing and the human at the shell see the same picture.
    state_dir_for_assess = Path(args.state_dir) if getattr(args, "state_dir", None) else None
    modes = _assess_modes(state_dir=state_dir_for_assess)
    mode_labels = {
        "solo": "Solo — read your own fish",
        "ai_facing": "AI-facing — an AI can query it",
        "growing": "Growing — receives live input",
        "federation": "Federation — cross-mind sync",
    }
    status_mark = {"ready": "[+]", "partial": "[~]", "missing": "[ ]"}
    print("Modes available:")
    for key, label in mode_labels.items():
        m = modes[key]
        print(f"  {status_mark[m['status']]} {label}")
        for h in m["has"][:2]:
            print(f"       · {h}")
        for n in m["needs"][:1]:
            print(f"       → {n}")
    print()

    # -- Suggestions --
    print("Next commands:")
    print("  linafish capabilities          the full module + command map")
    print("  linafish update                upgrade to the latest version on PyPI")
    print("  linafish go <folder>           build a fish from your writing")
    print("  linafish doctor --name <fish>  health check a specific fish")
    print()


def cmd_update(args):
    """Update linafish to the latest version. One command.

    Runs `python -m pip install --upgrade linafish` under the hood, shows
    the before/after version, and warns if you're on an editable install
    where pip upgrade is a no-op (pull with git instead).
    """
    import subprocess
    import importlib.metadata as md

    # 1. What version are we on now?
    try:
        current = md.version("linafish")
    except Exception:
        current = "unknown"
    print(f"linafish currently at version: {current}")

    # 2. Editable install? pip upgrade won't do anything — git pull will.
    is_editable, editable_path, _ = _detect_install_mode()

    if is_editable:
        print()
        print("This install is EDITABLE — pip upgrade would do nothing.")
        print(f"The package source is at: {editable_path or '(unknown path)'}")
        print("To update an editable install, pull the repo:")
        print(f"  cd {editable_path or '<repo>'} && git pull")
        print()
        print("Run `linafish update --force-pip` to attempt a regular pip upgrade anyway.")
        if not getattr(args, "force_pip", False):
            return

    # 3. Build the pip command. Include optional extras if --all.
    target = "linafish[all]" if getattr(args, "all_extras", False) else "linafish"
    pip_cmd = [sys.executable, "-m", "pip", "install", "--upgrade", target]
    if getattr(args, "pre", False):
        pip_cmd.append("--pre")

    print()
    print(f"Running: {' '.join(pip_cmd)}")
    print()
    try:
        # Inherit stdout/stderr so pip progress is visible in realtime
        result = subprocess.run(pip_cmd, check=False,
                               stdout=sys.stdout, stderr=sys.stderr)
    except KeyboardInterrupt:
        print("\nUpdate interrupted.")
        return
    except Exception as e:
        print(f"pip failed to launch: {e}")
        return

    if result.returncode != 0:
        print()
        print(f"pip exited with code {result.returncode}.")
        return

    # 4. Recheck version — but have to re-read metadata from a fresh process
    #    because md caches the current interpreter's load.
    try:
        check = subprocess.run(
            [sys.executable, "-c", "import importlib.metadata as m; print(m.version('linafish'))"],
            capture_output=True, text=True, timeout=10,
        )
        new_version = check.stdout.strip() or "unknown"
    except Exception:
        new_version = "unknown"

    print()
    if new_version != "unknown" and new_version != current:
        print(f"Updated: {current} -> {new_version}")
    else:
        print(f"Version after update: {new_version}")

    print()
    print("If you have a running linafish daemon or service, restart it so")
    print("the new code loads into the running process.")


def cmd_capabilities(args):
    """Print the full linafish capability map — modules, commands, status, optional deps.

    The answer to "what does this package actually do."
    """
    import importlib

    sections = [
        ("Core engine", [
            ("engine", "FishEngine — holds crystals, produces formations, versions in git"),
            ("crystallizer_v3", "MI × ache vectorization, SU(d) geometry, wrapping-number coupling"),
            ("formations", "BFS flood-fill formation detection, fission + naming"),
            ("parser", "QLP cognitive parser (8 dimensions via grammar role, not keywords)"),
            ("quantum_operations", "Full 300+ cognitive operations grammar"),
            ("metabolism", "8 organs digesting a moment into a residue"),
            ("moment", "Moment dataclass — text + timestamp + source + modifiers"),
        ]),
        ("Assessment", [
            ("assessment", "PreAssessment + FormativeAssessment (baseline + growth)"),
            ("metrics", "R(n), formation stability, vocab drift, dimension balance, coupling density"),
            ("feedback", "Usage-weighted learning (formations earn weight when used)"),
            ("emergence", "Semantic Novelty Threshold (nu, mu, rho, Psi, phase classification)"),
            ("glyph_evolution", "Private language growth beyond the 48 bootstrap glyphs"),
            ("seed_formations", "5 universal superglyph attractors for cold fish bootstrap"),
        ]),
        ("Feeding", [
            ("ingest", "File readers — 39 extensions, falls through for unknown suffixes"),
            ("eat", "CLI command — ingest files or MCP server tool defs"),
            ("absorb", "Eat existing FAISS / JSONL / HTTP RAG endpoints"),
            ("revectorize", "Rebuild vocab + re-vectorize all crystals — fix for §THE.DIGEST.GAP"),
            ("listener", "Ambient: mqtt:// / folder: / stdin sources"),
            ("daemon", "Long-running walk-dir or listen-room mode"),
        ]),
        ("Network", [
            ("converse", "Two fish one conversation — HTTP server with /eat /taste /pfc /crystals"),
            ("http_server", "Universal HTTP interface — stdlib only, any AI can read it"),
            ("server", "MCP stdio server for Claude Code tight integration"),
            ("school", "The river and the nets — one stream, N fish with own clustering"),
            ("guppy", "Self-feeding hunters — ACHE mode finds gaps and closes them"),
        ]),
        ("Command layer", [
            ("__main__", "CLI entrypoint — all `linafish <command>` dispatch"),
            ("quickstart", "`linafish go` — one command, everything assembles"),
            ("fusion", "`linafish fuse` — recursive d-level compression to iron"),
            ("compress", "Chunk compression with optional remote crystallizer API"),
            ("codebook", "Core data structure — glyphs as compressed meaning"),
        ]),
    ]

    # Optional dependency check
    def _dep(*names):
        # Several names = alternatives; the first that imports wins (PyMuPDF
        # is `pymupdf` since 1.24, and its old `fitz` name warns on import).
        for name in names:
            try:
                importlib.import_module(name)
                return "yes"
            except ImportError:
                continue
        return "no"
    deps = {
        "numpy (fast)": _dep("numpy"),
        "PyMuPDF (pdf)": _dep("pymupdf", "fitz"),
        "python-docx (docx)": _dep("docx"),
        "python-pptx (pptx)": _dep("pptx"),
        "PyYAML (yaml)": _dep("yaml"),
        "striprtf (rtf)": _dep("striprtf"),
        "requests (http)": _dep("requests"),
        "paho-mqtt (mqtt)": _dep("paho.mqtt.client"),
    }

    # Show the install version and the upgrade path right at the top.
    try:
        import importlib.metadata as _md
        _v = _md.version("linafish")
    except Exception:
        _v = "unknown"
    print(f"LiNafish {_v} -- what this package actually does\n")
    print("## First things first")
    print("  linafish update     upgrade to the latest version (one command)")
    print("  linafish doctor     health check the install and your fish")
    print("  linafish go <dir>   the product -- point at writing, get a fish")
    print()

    for section_name, modules in sections:
        print(f"## {section_name}")
        for mod_name, desc in modules:
            print(f"  linafish.{mod_name:20} -- {desc}")
        print()

    print("## Optional dependencies (install with `pip install linafish[<extra>]`)")
    for dep_name, status in deps.items():
        mark = "✓" if status == "yes" else "✗"
        print(f"  {mark} {dep_name}")
    print()
    print("## CLI commands")
    print("  Run `linafish <command> --help` for details on any of these:")
    # Derived from the dispatch table, never a literal. A hardcoded list here
    # under-reported 17 of 43 commands (meditate, daily, doctor, update, soul,
    # heart, keeper, ... ) — verbs that existed and answered --help, but that
    # `capabilities` denied. Found by Calcifer 2026-08-31: he trusted this list
    # over his own instrument and concluded the verbs were dev-branch only.
    # An inventory that cannot notice a missing entry always reads as complete.
    _cmds = sorted(_COMMAND_TABLE)
    _line = " "
    for _c in _cmds:
        _piece = f" {_c}," if _c != _cmds[-1] else f" {_c}"
        if len(_line) + len(_piece) > 72:
            print(_line)
            _line = " "
        _line += _piece
    if _line.strip():
        print(_line)
    print()
    print("## Docs")
    print("  README.md, AGENTS.md, CHANGELOG.md,")
    print("  docs/architecture.md, docs/how-it-works.md, docs/vision.md,")
    print("  docs/owners-manual.md, docs/configuration.md, docs/privacy.md,")
    print("  docs/research.md, docs/testing.md, docs/worked-example.md")


def _cmd_updates(args):
    """Turn the PyPI update check on/off, see its status, or check now."""
    from .update_check import cmd_updates
    cmd_updates(args)


# The dispatch table IS the command list. `capabilities` derives from this, never a literal.
_COMMAND_TABLE = {
    "go": cmd_go,
    "eat": cmd_eat,
    "taste": cmd_taste,
    "heart": cmd_heart,
    "vizmem": cmd_vizmem,
    "recall": cmd_recall,
    "status": cmd_status,
    "serve": cmd_serve,
    "http": cmd_http,
    "demo": cmd_demo,
    "watch": cmd_watch,
    "fuse": cmd_fuse,
    "room": cmd_room,
    "listen": cmd_listen,
    "session": cmd_session,
    "history": cmd_history,
    "diff": cmd_diff,
    "revert": cmd_revert,
    "heart": cmd_heart,
    "vizmem": cmd_vizmem,
    "recall": cmd_recall,
    "ask": cmd_ask,
    "absorb": cmd_absorb,
    "revectorize": cmd_revectorize,
    "live": cmd_live,
    "seal": cmd_seal,
    "compact": cmd_compact,
    "speakers": cmd_speakers,
    "converse": cmd_converse,
    "whisper": cmd_whisper,
    "meditate": cmd_meditate,
    "check": cmd_check,
    "classify": cmd_classify,
    "bridge": cmd_bridge,
    "daily": cmd_daily,
    "keeper": cmd_keeper,
    "style": cmd_style,
    "soul": cmd_soul,
    "school": cmd_school,
    "afferent": cmd_afferent,
    "hunt": cmd_hunt,
    "emerge": cmd_emerge,
    "feedback": cmd_feedback,
    "capabilities": cmd_capabilities,
    "update": cmd_update,
    "updates": _cmd_updates,
    "doctor": cmd_doctor,
    "introduce": cmd_introduce,
}

def main():
    # Windows cp1252 stdout crashes on unicode in help text / docstrings /
    # fish content. Force utf-8 so the CLI works on every platform.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    try:
        import linafish as _lf_for_version
        _version_str = getattr(_lf_for_version, "__version__", None) or "unknown"
    except Exception:
        _version_str = "unknown"

    parser = argparse.ArgumentParser(
        prog="linafish",
        description=(
            "LiNafish — sees deeply, loves fiercely.\n"
            "\n"
            "  linafish introduce     — AI-facing briefing (paste into your AI)\n"
            "  linafish update        — upgrade to latest (run this first if unsure)\n"
            "  linafish doctor        — health check of install, deps, and running fish\n"
            "  linafish capabilities  — full module + command map\n"
            "  linafish go <folder>   — the product: build a fish from your writing\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"linafish {_version_str}",
        help="Print version and exit.",
    )
    sub = parser.add_subparsers(dest="command")

    # go — the one-command experience
    # absorb — eat existing RAG
    absorb_p = sub.add_parser("absorb", help="Eat existing FAISS, JSONL, or HTTP RAG into your fish")
    absorb_p.add_argument("source", help="Source: path.jsonl, faiss:path.faiss, http://url")
    absorb_p.add_argument("-n", "--name", default="linafish", help="Fish name")
    absorb_p.add_argument("--state-dir", type=_user_path, help="State directory")

    # revectorize — rebuild vocab + mi_vectors from full crystal corpus
    # (the fix for §THE.DIGEST.GAP: crystals added after initial freeze
    #  were vectorized against stale vocab; this refreshes the whole lens)
    revec_p = sub.add_parser(
        "revectorize",
        help="Rebuild vocab + re-vectorize all crystals (digest-gap fix)",
    )
    revec_p.add_argument("-n", "--name", default="linafish", help="Fish name")
    revec_p.add_argument("--state-dir", type=_user_path, help="State directory")
    revec_p.add_argument("--vocab-size", type=int, default=None,
                         help="Override vocab size (default: engine default 200)")
    revec_p.add_argument("--d", type=float, default=None,
                         help="Override d blend parameter (default: 4.0)")
    revec_p.add_argument("--subtract-centroid", action="store_true",
                         help="Subtract mean embedding before coupling (single-voice corpora)")

    # live — turn a fish's vocabulary living (append-only growth)
    live_p = sub.add_parser(
        "live",
        help="Turn a fish's vocabulary living — append-only growth",
    )
    live_p.add_argument("-n", "--name", default="linafish", help="Fish name")
    live_p.add_argument("--state-dir", type=_user_path, help="State directory")

    # seal — the deliberate final freeze at cessation
    seal_p = sub.add_parser(
        "seal",
        help="Seal a fish — the deliberate final freeze at cessation",
    )
    seal_p.add_argument("-n", "--name", default="linafish", help="Fish name")
    seal_p.add_argument("--state-dir", type=_user_path, help="State directory")

    # compact — drop disused vocab from a living fish (living-vocab phase 5)
    speakers_p = sub.add_parser("speakers", help="Name who said it, on crystals your fish already holds (a served fish: POST /speakers)")
    speakers_p.add_argument("file", type=_user_path, help="Lines of <crystal id><TAB><speaker>")
    speakers_p.add_argument("-n", "--name", default="linafish", help="Fish name")
    speakers_p.add_argument("--state-dir", type=_user_path, help="State directory")
    speakers_p.add_argument("--overwrite", action="store_true", help="Change a speaker that is already set")

    compact_p = sub.add_parser(
        "compact",
        help="Compact a living fish — drop disused vocab, restore eat speed",
    )
    compact_p.add_argument("-n", "--name", default="linafish", help="Fish name")
    compact_p.add_argument("--state-dir", type=_user_path, help="State directory")
    compact_p.add_argument("--half-life", type=int, default=None,
                           help="Documents a term goes unused for its vocab "
                                "score to halve (default: 500)")

    # converse — two fish, one conversation
    conv_p = sub.add_parser("converse", help="Two fish, one conversation. Crystal exchange over HTTP.")
    conv_p.add_argument("-n", "--name", help="Fish name (default: the one fish in the state dir)")
    conv_p.add_argument("--state-dir", type=_user_path, help="State directory")
    conv_p.add_argument("-p", "--port", type=int, default=8901, help="Port (default: 8901)")
    conv_p.add_argument("--bind", default="local", choices=["local", "lan", "wan"],
                        help="Access level: local (default), lan, or wan")
    conv_p.add_argument("--token", help="Auth token for lan/wan access")
    conv_p.add_argument("--mind", help="This mind's name (default: hostname)")
    conv_p.add_argument("--dedupe", action="store_true",
                        help="/eat refuses a byte-exact repeat of a text the fish already holds "
                             "(reply: crystals_added 0, reason duplicate). Off by default.")

    # whisper — one insight
    meditate_p = sub.add_parser(
        "meditate",
        help="Bubble up real material from your fish on a theme — the superthink verb")
    meditate_p.add_argument("theme", help="What to meditate on (free text)")
    meditate_p.add_argument("-n", "--name", help="Fish name (default: the one fish in the state dir)")
    meditate_p.add_argument("--state-dir", type=_user_path, help="State directory")
    meditate_p.add_argument(
        "--depth", default="balanced", choices=["fast", "balanced", "deep"],
        help="Model scaling: fast=surface only, balanced=+whisper+emergence, "
             "deep=+co-access+load-bearing")
    meditate_p.add_argument("--top", type=int, default=5, help="How many to surface")
    meditate_p.add_argument("--window", type=float, default=None,
                            help="Only surface material within the last N days")
    meditate_p.add_argument("--dormancy", action="store_true",
                            help="Instead surface QUIET material older than --dormancy-days "
                                 "(the rediscovery / re-touching signal)")
    meditate_p.add_argument("--dormancy-days", type=float, default=30.0,
                            help="Dormancy threshold in days (default: 30)")
    meditate_p.add_argument("--json", action="store_true",
                            help="Emit structured JSON instead of framed text")
    meditate_p.add_argument("--descend", action="store_true",
                            help="Descend the theme to its diamond via the crucible "
                                 "(linafish.deep). OPT-IN: needs an inference endpoint "
                                 "(set LINAFISH_LLM_URL). Off by default — base meditate "
                                 "stays inference-free.")
    meditate_p.add_argument("--wide", type=int, default=0, metavar="K",
                            help="With --descend: fan K diverse lenses before the descent (max 6)")
    meditate_p.add_argument("--descend-max", type=int, default=6,
                            help="With --descend: hard depth ceiling (default 6)")
    meditate_p.add_argument("--remember", action="store_true",
                            help="With --descend: recall past diamonds to seed the descent, "
                                 "and eat the new one into the diamond-fish (accumulation)")
    meditate_p.add_argument("--diamond-fish", default="diamante-pisco",
                            help="With --remember: diamond-fish name (default: diamante-pisco)")

    whisper_p = sub.add_parser("whisper", help="One insight from your fish. The quiet ones matter more.")
    whisper_p.add_argument("-n", "--name", help="Fish name (default: the one fish in the state dir)")
    whisper_p.add_argument("--state-dir", type=_user_path, help="State directory")

    # check — how's your fish?
    check_p = sub.add_parser("check", help="How's your fish? Quick health check + what to do next.")
    check_p.add_argument("-n", "--name", help="Fish name (default: the one fish in the state dir)")
    check_p.add_argument("--state-dir", type=_user_path, help="State directory")

    # bridge — pull from an external source into a fish
    bridge_p = sub.add_parser(
        "bridge",
        help="Pull from external sources (notion, ...) into a fish."
    )
    bridge_p.add_argument("target", choices=["notion"], help="Bridge target")
    bridge_p.add_argument("--token", help="Auth token (overrides env var)")
    bridge_p.add_argument("--fish", default=None, help="Target fish name (default: bridge target name)")
    bridge_p.add_argument("--full", action="store_true", help="Ignore state; re-deposit every page")
    bridge_p.add_argument("--dry-run", action="store_true", help="Scan and report; don't deposit")
    bridge_p.add_argument("--state-dir", type=_user_path, help="State directory (default ~/.linafish)")

    # style — named voices to think with
    style_p = sub.add_parser(
        "style",
        help="Named voices to think with: add / invoke / list / info."
    )
    style_p.add_argument("action", choices=["add", "invoke", "list", "info"])
    style_p.add_argument("name", nargs="?", help="Style name (e.g. 'wyoming', 'annie-dillard')")
    style_p.add_argument(
        "text", nargs="?",
        help="For add: one-line description. For invoke: theme query."
    )
    style_p.add_argument("--voice-from", type=_user_path, help="For add: seed material")
    style_p.add_argument("--top", type=int, default=5, help="For invoke: max hits (default 5)")
    style_p.add_argument("--state-dir", type=_user_path, help="State directory (default ~/.linafish)")

    # daily — per-day fish (calendar-indexed snapshots)
    daily_p = sub.add_parser(
        "daily",
        help="Per-day fish: build / list / info — calendar-indexed cognitive snapshots."
    )
    daily_p.add_argument("action", choices=["build", "list", "info"])
    daily_p.add_argument("date", nargs="?", help="For info: YYYY-MM-DD")
    daily_p.add_argument("--date", dest="date", help="For build: target date (default: today UTC)")
    daily_p.add_argument(
        "--source", action="append", default=None,
        help="File or dir to scan for date-matched content (repeatable; required for build)"
    )
    daily_p.add_argument(
        "--pattern", action="append", default=None,
        help="Glob pattern; {date} substitutes (repeatable; default: *{date}*.md / *{date}*.txt)"
    )
    daily_p.add_argument("--force", action="store_true", help="Rebuild even if seed digest unchanged")
    daily_p.add_argument("--name-prefix", default=None, help="Fish name prefix (default 'day')")
    daily_p.add_argument("--state-dir", type=_user_path, help="State directory (default ~/.linafish)")

    # keeper — focused single-purpose sub-fish
    keeper_p = sub.add_parser(
        "keeper",
        help="Focused single-purpose sub-fish: init / invoke / list / info."
    )
    keeper_p.add_argument(
        "action", choices=["init", "invoke", "list", "info"],
        help="What to do with the keeper."
    )
    keeper_p.add_argument("name", nargs="?", help="Keeper short name (e.g. 'phoenix')")
    keeper_p.add_argument(
        "text", nargs="?",
        help="For init: one-line purpose. For invoke: theme query."
    )
    keeper_p.add_argument("--seed", type=_user_path, help="For init: seed material (file or dir) to absorb")
    keeper_p.add_argument("--top", type=int, default=5, help="For invoke: max recall hits (default 5)")
    keeper_p.add_argument("--state-dir", type=_user_path, help="State directory (default ~/.linafish)")

    # classify — score a turn pair for deposit-worthiness
    classify_p = sub.add_parser(
        "classify",
        help="Score a (user, assistant) turn pair for fish-eat-worthiness."
    )
    classify_p.add_argument("--user", help="User turn text")
    classify_p.add_argument("--assistant", help="Assistant turn text")
    classify_p.add_argument(
        "--jsonl", action="store_true",
        help='Batch mode: read {"user":"...","assistant":"..."} JSON lines from stdin'
    )
    classify_p.add_argument(
        "--doctrine-marker", action="append", default=None,
        help="Regex pattern flagging doctrine-locks (repeatable; default: generic set)"
    )
    classify_p.add_argument(
        "--hvt", action="append", default=None,
        help="High-value token to score per hit (repeatable; default: none)"
    )
    classify_p.add_argument(
        "--routing-tag", action="append", default=None,
        help="NAME=PATTERN — assign routing_tag if pattern matches (repeatable)"
    )
    classify_p.add_argument(
        "--target-fish", default=None,
        help="Fish name to put in DepositDecision.target_fish (default: 'linafish')"
    )
    classify_p.add_argument(
        "--threshold", type=float, default=None,
        help="Deposit score gate (default: 1.5)"
    )

    # soul — regenerate the .qlp soul file for an existing fish
    soul_p = sub.add_parser("soul",
        help="Generate the .qlp soul file (§CORE + §FORMATIONS + §READING + §META) "
             "for an existing fish. `linafish go` already does this on full builds; "
             "this verb closes the gap for fish grown via listen/eat/school.")
    soul_p.add_argument("-n", "--name", default="linafish", help="Fish name")
    soul_p.add_argument("--state-dir", type=_user_path, help="State directory")

    # go — the one-command experience
    go_p = sub.add_parser("go", help="The product. Point at your writing. Everything assembles.")
    go_p.add_argument("source", nargs="?", default=None, type=_user_path,
                       help="File or directory to learn from (default: current directory)")
    go_p.add_argument("-n", "--name", help="Fish name (default: directory name)")
    go_p.add_argument("--state-dir", type=_user_path, help="Where to store state (default: ~/.linafish/)")
    go_p.add_argument("--no-serve", action="store_true",
                       help="Don't start HTTP server after eating")
    go_p.add_argument("-p", "--port", type=int, help="HTTP server port (default: random available)")

    # eat
    eat_p = sub.add_parser("eat", help="Ingest files, build a fish")
    eat_p.add_argument("source", type=_user_path, help="File or directory to ingest")
    eat_p.add_argument("-n", "--name", help="Fish name")
    eat_p.add_argument("-d", "--description", help="Fish description")
    eat_p.add_argument("-o", "--output", type=_user_path, help="Output path")
    eat_p.add_argument("--hint", help="Context hint (no-op since v3 MIVectorizer; accepted so old scripts do not break)")
    eat_p.add_argument("--vocab", type=_user_path, help="Path to domain vocabulary JSON (no-op since v3 MIVectorizer; accepted so old scripts do not break)")
    eat_p.add_argument("--state-dir", help="Fish state directory (default ~/.linafish)")
    eat_p.add_argument("--speaker", help="Who said it, kept on every crystal (default: unknown)")
    eat_p.add_argument("--allow-duplicates", action="store_true",
                       help="Re-eat byte-identical text (default: skip it, and say so)")

    # taste
    taste_p = sub.add_parser("taste", help="Preview fish contents")
    taste_p.add_argument("fish", type=_user_path, help="Path to .fish.md")

    # recall
    heart_p = sub.add_parser(
        "heart",
        help="Fire one beat of the afferent organ — surface what reaches toward this moment")
    heart_p.add_argument("prompt", nargs="?", help="The moment (reads stdin if omitted)")
    heart_p.add_argument("--state-dir", type=_user_path,
                         help="Where the family lives (default: ~/.linafish/)")
    heart_p.add_argument("--config", type=_user_path,
                         help="heart.toml path (default: <state-dir>/heart.toml)")

    vizmem_p = sub.add_parser(
        "vizmem",
        help="The visuospatial sketchpad — bind meanings to images so they fire like words")
    vizmem_sub = vizmem_p.add_subparsers(dest="action", required=True)
    vz_bind = vizmem_sub.add_parser("bind", help="Author a binding for an image (the binding IS the memory)")
    vz_bind.add_argument("image")
    vz_bind.add_argument("binding", help="What this image means to YOU — never a caption")
    vz_bind.add_argument("--rebind", action="store_true",
                         help="Overwrite an existing binding; identity is meant to be fixed")
    vz_list = vizmem_sub.add_parser("list", help="Show authored bindings")
    vz_list.add_argument("--top", type=int, default=20)
    vz_mint = vizmem_sub.add_parser(
        "mint", help="Strike a new letter: render a meaning that has no image yet, and bind it")
    vz_mint.add_argument("meaning", help="The meaning-at-hand — becomes the binding")
    vz_mint.add_argument("--dims", help="Comma-separated dimensions, e.g. SELF-REFLECTION,TESTING")
    vz_sketch = vizmem_sub.add_parser(
        "sketch", help="Draw your fish's current state, so the drawing can fire back")
    vz_sketch.add_argument("--url", default="http://127.0.0.1:8900",
                           help="Fish server to read the current state from")
    vz_sketch.add_argument("--force", action="store_true",
                           help="Draw even without a phase change")
    for _p in (vz_mint, vz_sketch):
        _p.add_argument("--render-url", required=True,
                        help="Your image lane (ComfyUI-compatible). No default: rendering is host policy")
        _p.add_argument("--out-dir", type=_user_path, help="Where glyphs are saved")
        _p.add_argument("--seed", type=int, default=None)
    for _p in (vz_bind, vz_list, vz_mint, vz_sketch):
        _p.add_argument("-n", "--name", default="vizmem", help="Fish name (default: vizmem)")
        _p.add_argument("--state-dir", type=_user_path,
                        help="Where fish state lives (default: ~/.linafish/)")

    recall_p = sub.add_parser("recall", help="Full-text search across crystals — find specific words, not patterns")
    recall_p.add_argument("query", help="What to search for")
    recall_p.add_argument("-n", "--name", help="Fish name (default: searches default fish)")
    recall_p.add_argument("--state-dir", type=_user_path, help="Where fish state lives (default: ~/.linafish/)")
    recall_p.add_argument("--top", type=int, default=10, help="Max results")

    # ask — the memories that hold the words of the question
    ask_p = sub.add_parser("ask", help="Ask your fish a question — finds the memories that hold your words")
    ask_p.add_argument("question", help="What to ask")
    ask_p.add_argument("-n", "--name", help="Fish name (default: the one fish in the state dir)")
    ask_p.add_argument("--state-dir", type=_user_path, help="State directory")
    ask_p.add_argument("--top", type=int, default=5, help="Max results")

    # status
    status_p = sub.add_parser("status", help="Show fish stats")
    status_p.add_argument("fish", type=_user_path, help="Path to .fish.md")

    # serve
    serve_p = sub.add_parser("serve", help="Serve fish as MCP server (stdio)")
    serve_p.add_argument("--feed", type=_user_path, help="Directory or file to ingest on startup")
    serve_p.add_argument("--state-dir", type=_user_path, help="Where to store fish state (default: ~/.linafish/)")
    serve_p.add_argument("-n", "--name", help="Fish name (default: the one fish in the state dir)")
    serve_p.add_argument("--vocab", type=_user_path, help="Path to domain vocabulary JSON (no-op since v3 MIVectorizer; accepted so old scripts do not break)")

    # http
    http_p = sub.add_parser("http", help="Serve fish over HTTP (any AI)")
    http_p.add_argument("--feed", type=_user_path, help="Directory or file to ingest on startup")
    http_p.add_argument("--state-dir", type=_user_path, help="Where to store fish state (default: ~/.linafish/)")
    http_p.add_argument("-n", "--name", help="Fish name (default: the one fish in the state dir)")
    http_p.add_argument("-p", "--port", type=int, default=8900, help="Port (default: 8900)")
    http_p.add_argument("--vocab", type=_user_path, help="Path to domain vocabulary JSON (no-op since v3 MIVectorizer; accepted so old scripts do not break)")
    http_p.add_argument("--bind", default="local", choices=["local", "lan", "wan"],
                        help="Bind scope (default: local = loopback; lan/wan bind 0.0.0.0)")

    # demo
    demo_p = sub.add_parser("demo", help="One-command demo: eat + taste + test")
    demo_p.add_argument("source", type=_user_path, help="File or directory to ingest")
    demo_p.add_argument("-q", "--question", help="Question to test with Gemini")
    demo_p.add_argument("-n", "--name", help="Fish name")
    demo_p.add_argument("--hint", help="Context hint (no-op since v3 MIVectorizer; accepted so old scripts do not break)")
    demo_p.add_argument("--api-key", help="Gemini API key")
    demo_p.add_argument("--model", default="gemini-2.5-flash", help="Gemini model")

    # watch — continuous directory monitoring
    watch_p = sub.add_parser("watch", help="Watch a folder. Fish eats new files automatically.")
    watch_p.add_argument("source", type=_user_path, help="Directory to watch")
    watch_p.add_argument("-n", "--name", help="Fish name")
    watch_p.add_argument("--state-dir", type=_user_path, help="State directory")
    watch_p.add_argument("--interval", type=int, default=60, help="Check interval in seconds (default: 60)")

    # fuse — recursive compression to irreducibles
    fuse_p = sub.add_parser("fuse", help="Recursive fusion — compress corpus to iron")
    fuse_p.add_argument("source", type=_user_path, help="File or directory to fuse")
    fuse_p.add_argument("-n", "--name", help="Fusion run name")
    fuse_p.add_argument("--state-dir", type=_user_path, help="Where to store per-level state")
    fuse_p.add_argument("--d-start", type=float, default=6.0,
                        help="Starting d-value (default: 6.0)")
    fuse_p.add_argument("--d-step", type=float, default=1.5,
                        help="d decrement per level (default: 1.5)")
    fuse_p.add_argument("--vocab-size", type=int, default=200,
                        help="Vocabulary size per level (default: 200)")
    fuse_p.add_argument("--max-levels", type=int, default=5,
                        help="Maximum fusion levels (default: 5)")
    fuse_p.add_argument("--threshold", type=float, default=0.8,
                        help="Formation stability threshold for bedrock (default: 0.8)")
    fuse_p.add_argument("--no-centroid", action="store_true",
                        help="Disable centroid subtraction. Fusion subtracts the "
                             "corpus centroid by default because it is almost always "
                             "pointed at ONE coherent (single-voice) corpus; pass this "
                             "only for a genuinely multi-voice corpus.")

    # room — the supermind listener
    room_p = sub.add_parser(
        "room",
        help="Listen to the federation room, eat every exchange",
        description=(
            "Listen to the federation room on MQTT. Crystallize every exchange.\n"
            "\n"
            "Authenticated brokers require credentials in the environment:\n"
            "  LINAFISH_MQTT_USER  — broker username\n"
            "  LINAFISH_MQTT_PASS  — broker password\n"
            "\n"
            "Without them the client connects anonymously; open brokers accept,\n"
            "authenticated brokers reject with CONNACK rc=5 and the listener\n"
            "exits loudly instead of sitting silent. Set via systemd\n"
            "Environment= / NSSM AppEnvironmentExtra / shell profile — never\n"
            "hardcoded, as linafish ships to PyPI."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    room_p.add_argument("--broker", default="localhost", help="MQTT broker")
    room_p.add_argument("--port", type=int, default=1883, help="MQTT port")
    room_p.add_argument("-n", "--name", default="room", help="Fish name")
    room_p.add_argument("--state-dir", type=_user_path, help="State directory")
    room_p.add_argument("--vocab", type=_user_path, help="Path to domain vocabulary JSON (no-op under v3 MIVectorizer)")

    # listen — ambient cognition
    listen_p = sub.add_parser("listen", help="The fish sits in the stream. Ambient cognition.")
    listen_p.add_argument("source", help="Source: stdin, mqtt://host:port/topic, folder:/path, or directory")
    listen_p.add_argument("-n", "--name", default="linafish", help="Fish name")
    listen_p.add_argument("--state-dir", type=_user_path, help="State directory")
    listen_p.add_argument("--interval", type=int, default=30, help="Folder check interval in seconds")
    listen_p.add_argument("--speaker", help="Who said it, kept on every crystal (default: unknown)")
    listen_p.add_argument("--school", action="store_true", help="Feed through school (all members eat)")
    listen_p.add_argument("--allow-duplicates", action="store_true",
                          help="Re-eat byte-identical text (default: skip it, and say so)")

    # session — git branch lifecycle
    session_p = sub.add_parser("session", help="Start/end session branches (git-as-brain)")
    session_p.add_argument("action", choices=["start", "end", "status"],
                           help="start=new branch, end=merge to main, status=show state")
    session_p.add_argument("session_name", nargs="?", default="",
                           help="Session name (default: session-YYYY-MM-DD)")
    session_p.add_argument("-n", "--name", default="linafish", help="Fish name")
    session_p.add_argument("--state-dir", type=_user_path, help="State directory")

    # history — git log as growth timeline
    history_p = sub.add_parser("history", help="Show fish growth history")
    history_p.add_argument("-c", "--count", type=int, default=20, help="Number of entries")
    history_p.add_argument("-n", "--name", help="Fish name (default: the one fish in the state dir)")
    history_p.add_argument("--state-dir", type=_user_path, help="State directory")

    # diff — what changed
    diff_p = sub.add_parser("diff", help="Show what changed since last session")
    diff_p.add_argument("ref", nargs="?", default="HEAD~1", help="Git ref to compare (default: HEAD~1)")
    diff_p.add_argument("-n", "--name", help="Fish name (default: the one fish in the state dir)")
    diff_p.add_argument("--state-dir", type=_user_path, help="State directory")

    # revert — roll back the mind
    revert_p = sub.add_parser("revert", help="Roll back to a previous state")
    revert_p.add_argument("ref", nargs="?", default="HEAD", help="Git ref to revert (default: HEAD)")
    revert_p.add_argument("-y", "--yes", action="store_true", help="Skip confirmation")
    revert_p.add_argument("-n", "--name", default=None, help="Fish name (default: discover the fish here)")
    revert_p.add_argument("--state-dir", type=_user_path, help="State directory")

    # school — the river and the nets
    # hunt — guppy ache-hunt
    hunt_p = sub.add_parser("hunt", help="Send a guppy to hunt what the fish is missing (ache mode).")
    hunt_p.add_argument("name", help="Fish name to feed")
    hunt_p.add_argument("--state-dir", type=_user_path, help="State directory")
    hunt_p.add_argument("--swim", action="store_true", help="Continuous hunting loop")
    hunt_p.add_argument("--ache", action="store_true", help="Hunt for gaps instead of reinforcement")
    hunt_p.add_argument("--status", action="store_true", help="Show what the guppy knows/misses")
    hunt_p.add_argument("--interval", type=int, default=300, help="Hunt interval seconds")
    hunt_p.add_argument("-d", type=float, default=4.0, help="Engine d value")
    hunt_p.add_argument("--centroid", action="store_true", help="Subtract centroid")

    # emerge — semantic novelty threshold
    emerge_p = sub.add_parser("emerge", help="Measure emergence (ν, μ, ρ, Ψ, phase) on your fish's formations.")
    emerge_p.add_argument("name", help="Fish name")
    emerge_p.add_argument("--state-dir", type=_user_path, help="State directory")
    emerge_p.add_argument("-d", type=float, default=4.0, help="Engine d value")
    emerge_p.add_argument("--centroid", action="store_true", help="Subtract centroid")

    # feedback — usage-weighted learning report
    feedback_p = sub.add_parser("feedback", help="Show usage feedback — which formations earn their weight.")
    feedback_p.add_argument("name", help="Fish name")
    feedback_p.add_argument("--state-dir", type=_user_path, help="State directory")

    # capabilities — the full module map
    cap_p = sub.add_parser("capabilities", help="Print the full linafish capability map — modules, commands, deps.")

    # update — one-command upgrade (PROMINENTLY listed — first upgrade path)
    update_p = sub.add_parser("update",
        help="*** Update linafish to the latest version. One command. ***")
    update_p.add_argument("--all", dest="all_extras", action="store_true",
                          help="Also upgrade optional extras (pdf, docx, pptx, yaml, rtf, http, mqtt, numpy)")
    update_p.add_argument("--pre", action="store_true", help="Include pre-release versions")
    update_p.add_argument("--force-pip", action="store_true",
                          help="Run pip upgrade even on an editable install (normally a no-op)")

    # introduce — AI-facing briefing (AGENTS.md contents)
    intro_p = sub.add_parser("introduce",
        help="Print AGENTS.md — the AI-facing briefing. Paste into an AI assistant.")
    intro_p.add_argument("--live", action="store_true",
        help="Probe running servers (8900-8902) and print a briefing matching what's actually responding.")

    # doctor — health check for install + fish + live daemons
    doctor_p = sub.add_parser("doctor",
        help="Health check: python, linafish version, install mode, deps, daemons, fish health.")
    doctor_p.add_argument("--name", help="Optional fish name to inspect")
    doctor_p.add_argument("--state-dir", type=_user_path, help="Fish state directory (default ~/.linafish)")
    updates_p = sub.add_parser("updates",
        help="Toggle the PyPI update check (OFF by default): on | off | status | now")
    updates_p.add_argument("action", nargs="?", default="status",
        choices=["on", "off", "status", "now"],
        help="on/off = save the toggle; status = show it; now = check once")

    doctor_p.add_argument("--check-updates", action="store_true",
                          help="Also check PyPI for a newer version")
    doctor_p.add_argument("--scan-locks", action="store_true",
                          help="Print per-lock detail in the Fish locks section (not just summary)")
    doctor_p.add_argument("--fix-locks", action="store_true",
                          help="Remove stale fish locks (held by dead PIDs). Skips live ones.")

    school_p = sub.add_parser("school", help="The river and the nets. One stream, N fish.")
    school_p.add_argument("action", choices=["init", "eat", "refeed", "status", "docket", "add"],
                          help="init=create school, eat=feed all, refeed=replay central through member, "
                               "status=show stats, docket=aggregate todos, add=add a member")
    school_p.add_argument("target", nargs="?", default=None,
                          help="For eat: text or file path. For refeed/add: member name.")
    school_p.add_argument("--state-dir", type=_user_path, help="School state directory (default: ~/.linafish/school/)")
    school_p.add_argument("--central-dir", type=_user_path, help="Central fish state dir (default: ~/.linafish/)")
    school_p.add_argument("--manifest", type=_user_path, help="Path to school.json manifest")
    school_p.add_argument("--source", default="session", help="Source label for eat")
    school_p.add_argument("--speaker", help="Who said it, kept on every crystal (default: unknown)")
    school_p.add_argument("-d", type=float, default=4.0, help="d value for add (default: 4.0)")
    school_p.add_argument("--centroid", action="store_true", help="Enable centroid subtraction for add")
    school_p.add_argument("--min-gamma", type=float, default=None, help="Min gamma override for add")
    school_p.add_argument("--dedupe", action="store_true",
                          help="eat: every member refuses a byte-exact repeat of a text it already holds "
                               "(the engine flag `listen` and `converse --dedupe` already carry; the school "
                               "verb never exposed it). Off by default.")

    # afferent — the school router organ (cheap per-turn member routing)
    afferent_p = sub.add_parser("afferent",
        help="The school router organ. build=precompute a routing index over "
             "a school directory. route/surface=given the index + a prompt, "
             "name which member(s) wake (sub-millisecond, no compute).")
    afferent_p.add_argument("action", choices=["build", "route", "surface"],
        help="build=scan a school dir and write a precomputed index (rare, offline). "
             "route/surface=given an index + prompt, name which member(s) are relevant.")
    afferent_p.add_argument("path", type=_user_path,
        help="For build: the school directory. For route/surface: the afferent index JSON.")
    afferent_p.add_argument("prompt", nargs="*",
        help="For build: optional output index path (single word, default: "
             "<school_dir>/afferent_index.json). For route/surface: the prompt to route.")
    afferent_p.add_argument("-k", type=int, default=2,
        help="Max members to surface (route/surface only, default: 2)")
    afferent_p.add_argument("--mined-threshold", type=float, default=4.0,
        help="Minimum MINED-mode score to wake a member (route/surface only, default: 4.0)")

    args = parser.parse_args()

    if not args.command:
        print("LiNafish — Make any AI know you.\n")
        print("Start here:")
        print("  linafish go ~/my-writing     Point at your writing. Get a portrait.")
        print("  linafish go                  Learn from current directory.\n")
        print("Keep it growing:")
        print("  linafish listen stdin         Pipe text in. The fish eats what flows.")
        print("  linafish listen folder:~/docs  Watch a folder. Eat what changes.")
        print("  linafish listen mqtt://host:1883/+/conv/+  Sit in the stream.")
        print("  linafish eat new-entry.txt    Feed one file.")
        print("  linafish recall 'query'       Search your fish's memory.\n")
        print("Sessions (git-as-brain):")
        print("  linafish session start       Branch the mind. Start a session.")
        print("  linafish session end         Merge back. The delta is the scar.")
        print("  linafish history             Growth timeline. When you learned what.")
        print("  linafish diff                What changed since last session.")
        print("  linafish revert              Roll back. Grace, not punishment.\n")
        print("Connect your AI:")
        print("  linafish serve --feed ~/docs   MCP server (Claude Code)")
        print("  linafish http --feed ~/docs    HTTP server (any AI)")
        print("  Or just paste your fish.md into any AI's instructions.\n")
        print("The fish grows with every conversation. The AI gets better at knowing you.")
        print("Your mind. Versioned. Everywhere.")
        sys.exit(0)

    commands = _COMMAND_TABLE
    # The crash path is the one moment the user is definitely paying attention,
    # and it was the one moment linafish said nothing useful. Annotate, then
    # re-raise UNCHANGED — the advisory never swallows, alters, or delays the
    # exception, and it prints nothing when it knows nothing.
    try:
        commands[args.command](args)
        from .update_check import maybe_notify
        maybe_notify(args.command)
    except Exception as exc:
        try:
            import traceback as _tb

            from .install_health import crash_advisory

            note = crash_advisory(exc, _tb.format_exc())
            if note:
                print(note, file=sys.stderr)
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
