"""
linafish School — the river and the nets.

One stream. N fish. Each grabs what resonates. Nothing lost.

Design principle: information is power, let the mind decide.

The central fish is the mouth — everything enters there.
Each member fish has its own vocabulary, d, gamma, centroid
settings. When the school eats, every member is offered the
same text.

CHARTERED FISH. A member may carry a charter — `<member>/charter.json`,
{"about": "...", "terms": [...]} — a base list of what it is ABOUT. A
chartered member eats only text that touches its charter; the rest
slides past (counted, not lost: the central fish still has it). Text
that touches most charters at once is about nothing in particular
(boilerplate, ritual text) and is skipped by every chartered member.
A member with no charter eats everything, as before. Charters are
meant to change over time — edit the file; the next eat reads it.
(Before charters, this docstring said "coupling math decides what
sticks" — but member.eat() always added the text, so a topic fish fed
from a busy stream filled with off-topic text.)

The central crystal log keeps everything. When a member's
perspective evolves (new formations, shifted vocabulary),
refeed replays the central corpus through the updated member.
Nothing is ever lost at the center. The nets get finer.

Usage:
    from linafish.school import School

    school = School(state_dir=Path("~/.linafish/school"))
    school.eat("the text to deposit")
    print(school.status())
    school.refeed("member_name")
    print(school.docket())
"""

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

from .engine import FishEngine


def load_charter(member_dir: Path) -> Optional[List[str]]:
    """Terms from <member_dir>/charter.json, lowercased; None when absent, unreadable or empty."""
    try:
        c = json.loads((Path(member_dir) / "charter.json").read_text(encoding="utf-8"))
    except Exception:
        return None
    terms = [str(s).strip().lower() for s in c.get("terms", []) if str(s).strip()]
    return terms or None


def touches(terms: List[str], text: str) -> bool:
    """True if text names any charter term — whole word for plain words, substring for phrases and symbols."""
    low = (text or "").lower()
    words = set(re.findall(r"[a-z0-9'\-\.]+", low))
    return any((s in words) if re.fullmatch(r"[a-z0-9'\-]+", s) else (s in low) for s in terms)


DEFAULT_MANIFEST = {
    # "central" is derived from the state-dir basename when the
    # manifest doesn't explicitly name it.
    "central": None,
    "members": {}
}


class School:
    """The river and the nets. One stream, N fish, coupling decides."""

    def __init__(self, state_dir: Optional[Path] = None,
                 manifest_path: Optional[Path] = None,
                 central_state_dir: Optional[Path] = None,
                 git_autocommit: bool = False,
                 dedupe: bool = False,
                 commit_every_n_eats: int = 100,
                 broad_share: float = 0.40):
        """Load or create a school.

        Args:
            state_dir: Root directory for school state. Members get subdirs.
                       Defaults to ~/.linafish/school/
            manifest_path: Path to school.json manifest. Defaults to
                          state_dir/school.json
            git_autocommit: Passed to EVERY engine the school builds (central
                          and members). A streaming caller must pass False and
                          drive commits itself via flush_commit() — a school fed
                          by `listen` otherwise writes one commit per eat PER
                          MEMBER, which is the same defect one-commit-per-session
                          exists to stop, multiplied by the member count.
            dedupe: Passed to every engine. A streaming caller passes the
                          listener's setting so `--school` gets the same
                          re-eat protection the single-fish path gets.
            central_state_dir: Where the central fish lives. Defaults to
                              ~/.linafish/ (the standard fish location)
            broad_share: text touching MORE than this share of the members'
                          charters is skipped by every chartered member (needs >= 3
                          chartered members to apply).
        """
        self.broad_share = broad_share
        self.state_dir = (state_dir or Path.home() / ".linafish" / "school").resolve()
        self.state_dir.mkdir(parents=True, exist_ok=True)
        # Commit policy for EVERY engine this school builds (linafish#76 review,
        # Olorina): a school is a long-running daemon that never closes its stream,
        # so 'flush at the end' never reaches it. Periodic, never per-eat, never zero.
        self.git_autocommit = git_autocommit
        self.commit_every_n_eats = commit_every_n_eats

        self.manifest_path = manifest_path or (self.state_dir / "school.json")
        self.central_state_dir = central_state_dir or Path.home() / ".linafish"

        # Load or create manifest
        if self.manifest_path.exists():
            self.manifest = json.loads(
                self.manifest_path.read_text(encoding="utf-8")
            )
        else:
            self.manifest = dict(DEFAULT_MANIFEST)

        # Central fish engine — the mouth
        central_name = self.manifest.get("central") or self.state_dir.name or "central"
        self.central = FishEngine(
            state_dir=self.central_state_dir,
            name=central_name,
            git_autocommit=git_autocommit,
            commit_every_n_eats=commit_every_n_eats,
            dedupe=dedupe,
        )

        # Member engines — the nets
        self.members: Dict[str, FishEngine] = {}
        for name, config in self.manifest.get("members", {}).items():
            member_dir = self.state_dir / name
            member_dir.mkdir(parents=True, exist_ok=True)
            self.members[name] = FishEngine(
                state_dir=member_dir,
                name=name,
                d=config.get("d", 4.0),
                min_gamma=config.get("min_gamma"),
                subtract_centroid=config.get("subtract_centroid", False),
                vocab_size=config.get("vocab_size", 200),
                git_autocommit=git_autocommit,
            commit_every_n_eats=commit_every_n_eats,
                dedupe=dedupe,
            )

    def charters(self) -> Dict[str, List[str]]:
        """member -> charter terms, read fresh each call so an edited charter takes effect on the next eat."""
        out = {}
        for name in self.members:
            terms = load_charter(self.state_dir / name)
            if terms:
                out[name] = terms
        return out

    def save_manifest(self):
        """Write manifest to disk."""
        self.manifest_path.write_text(
            json.dumps(self.manifest, indent=2),
            encoding="utf-8",
        )

    def add_member(self, name: str, d: float = 4.0,
                   subtract_centroid: bool = False,
                   min_gamma: float = None,
                   vocab_size: int = 200):
        """Add a new member fish to the school."""
        config = {
            "d": d,
            "subtract_centroid": subtract_centroid,
            "min_gamma": min_gamma,
            "vocab_size": vocab_size,
        }
        self.manifest.setdefault("members", {})[name] = config
        self.save_manifest()

        member_dir = self.state_dir / name
        member_dir.mkdir(parents=True, exist_ok=True)
        self.members[name] = FishEngine(
            state_dir=member_dir,
            name=name,
            d=d,
            min_gamma=min_gamma,
            subtract_centroid=subtract_centroid,
            vocab_size=vocab_size,
            git_autocommit=self.git_autocommit,
            commit_every_n_eats=self.commit_every_n_eats,
        )

    def eat(self, text: str, source: str = "session", speaker: Optional[str] = None) -> dict:
        """Feed text through the school. Central first, then all members.

        The central fish always eats. Each member's coupling math
        decides whether the crystal sticks or slides past.

        Returns dict with central result + per-member results.
        """
        if not text or len(text.strip()) < 10:
            return {"central": {"crystals_added": 0}, "members": {}}

        # Central fish eats first — the permanent record
        central_result = self.central.eat(text, source=source, speaker=speaker)

        # Each member gets offered the same text; a chartered member keeps only what touches its charter
        charters = self.charters()
        broad = (len(charters) >= 3 and
                 sum(touches(v, text) for v in charters.values()) > self.broad_share * len(charters))
        member_results = {}
        for name, engine in self.members.items():
            terms = charters.get(name)
            if terms and (broad or not touches(terms, text)):
                member_results[name] = {"crystals_added": 0,
                                        "skipped": "broad" if broad else "off-charter"}
                continue
            try:
                result = engine.eat(text, source=source, speaker=speaker)
                member_results[name] = result
            except Exception as e:
                member_results[name] = {"error": str(e)}

        return {
            "central": central_result,
            "members": member_results,
        }

    def eat_path(self, path: Path, source: str = None, speaker: Optional[str] = None) -> dict:
        """Feed a file or directory through the school."""
        from .ingest import ingest_directory, ingest_file, read_user_text

        if path.is_dir():
            chunks = ingest_directory(path)
        else:
            chunks = ingest_file(path)
            if not chunks:
                text = read_user_text(path)
                chunks = [type('Chunk', (), {'text': text, 'source': path.name})()]

        if not chunks:
            return {"central": {"crystals_added": 0}, "members": {}}

        src = source or str(path.name)
        results = {"central": {"crystals_added": 0}, "members": {n: {"crystals_added": 0} for n in self.members}}

        for chunk in chunks:
            if chunk.text and len(chunk.text.strip()) > 10:
                r = self.eat(chunk.text, source=src, speaker=speaker)
                results["central"]["crystals_added"] += r["central"].get("crystals_added", 0)
                for name in self.members:
                    if name in r["members"]:
                        results["members"][name]["crystals_added"] = (
                            results["members"][name].get("crystals_added", 0)
                            + r["members"][name].get("crystals_added", 0)
                        )

        # Save final counts
        results["central"]["total_crystals"] = len(self.central.crystals)
        results["central"]["formations"] = len(self.central.formations)
        for name, engine in self.members.items():
            results["members"][name]["total_crystals"] = len(engine.crystals)
            results["members"][name]["formations"] = len(engine.formations)

        return results

    def refeed(self, member_name: str) -> dict:
        """Replay the central crystal log through a member with a FRESH engine.

        This is the "perspective shift" path. When a member's parameters
        change (new d, centroid settings, evolved vocabulary), refeed
        rebuilds the member from scratch using the central corpus.

        The member's state is reset — fresh engine, fresh vocabulary,
        fresh formations. The central crystal log is the source of truth.
        Previous crystals are not preserved. This is a rebuild, not an append.
        """
        if member_name not in self.members:
            return {"error": f"Unknown member: {member_name}"}

        config = self.manifest.get("members", {}).get(member_name, {})

        # Read central crystal log
        central_name = self.manifest.get("central") or self.state_dir.name or "central"
        crystal_log = self.central_state_dir / f"{central_name}_crystals.jsonl"

        if not crystal_log.exists():
            return {"error": f"Central crystal log not found: {crystal_log}"}

        # Reset the member — fresh engine with same config
        member_dir = self.state_dir / member_name
        # Clear existing state files
        for f in member_dir.glob("*_crystals.jsonl"):
            f.unlink()
        for f in member_dir.glob("*_v3_state.json"):
            f.unlink()
        for f in member_dir.glob("*_pending.jsonl"):
            f.unlink()
        for f in member_dir.glob("mi_vectorizer.json"):
            f.unlink()

        engine = FishEngine(
            state_dir=member_dir,
            name=member_name,
            d=config.get("d", 4.0),
            min_gamma=config.get("min_gamma"),
            subtract_centroid=config.get("subtract_centroid", False),
            vocab_size=config.get("vocab_size", 200),
            git_autocommit=self.git_autocommit,
            commit_every_n_eats=self.commit_every_n_eats,
        )
        self.members[member_name] = engine

        count = 0
        fed = 0
        with open(crystal_log, encoding="utf-8", errors="replace") as f:
            for line in f:
                count += 1
                try:
                    d = json.loads(line)
                    text = d.get("text", "")
                    terms = load_charter(member_dir)
                    if text and len(text.strip()) > 10 and (not terms or touches(terms, text)):
                        source = d.get("source", "refeed")
                        engine.eat(text, source=f"refeed:{source}", speaker=d.get("speaker"))
                        fed += 1
                except Exception:
                    pass

                # Progress every 50
                if count % 50 == 0:
                    print(f"  [{count}] {fed} fed, "
                          f"{len(engine.crystals)} crystals, "
                          f"{len(engine.formations)} formations",
                          file=sys.stderr)

        return {
            "member": member_name,
            "central_crystals_read": count,
            "fed": fed,
            "total_crystals": len(engine.crystals),
            "formations": len(engine.formations),
        }

    def status(self) -> dict:
        """Status of all members + central."""
        result = {
            "central": {
                "name": self.central.name,
                "crystals": len(self.central.crystals),
                "formations": len(self.central.formations),
                "epoch": self.central.fish.epoch,
            },
            "members": {},
            "member_count": len(self.members),
        }

        for name, engine in self.members.items():
            config = self.manifest.get("members", {}).get(name, {})
            result["members"][name] = {
                "crystals": len(engine.crystals),
                "formations": len(engine.formations),
                "d": config.get("d", 4.0),
                "subtract_centroid": config.get("subtract_centroid", False),
                "epoch": engine.fish.epoch,
                "top_formations": [f.name for f in engine.formations[:3]],
            }

        return result

    def docket(self) -> str:
        """Aggregate open-state sections from all member fish.md files.

        Scans each member's fish.md for patterns like:
        - Standing Orders / Upcoming / NEEDS_WORK / STALE
        - TODO / OPEN / UNRESOLVED / BLOCKERS
        - Unchecked markdown checkboxes: - [ ]

        Returns consolidated text grouped by member.
        """
        # Patterns that indicate open work
        section_patterns = re.compile(
            r'^#+\s*(standing\s*orders?|upcoming|needs?\s*work|stale|'
            r'todo|open|unresolved|blockers?|quick\s*actions?|'
            r'genuine\s*blockers?|in\s*flight)',
            re.IGNORECASE
        )
        checkbox_pattern = re.compile(r'^-\s*\[\s*\]')

        lines_out = ["# School Docket\n"]
        lines_out.append(f"*Generated {time.strftime('%Y-%m-%d %H:%M')} "
                         f"from {len(self.members)} members*\n")

        for name, engine in sorted(self.members.items()):
            fish_path = engine.fish_file
            if not fish_path.exists():
                continue

            text = fish_path.read_text(encoding="utf-8", errors="replace")
            member_items = []

            # Extract open-state sections
            in_section = False
            section_name = ""
            for line in text.split("\n"):
                if section_patterns.match(line.strip()):
                    in_section = True
                    section_name = line.strip().lstrip("#").strip()
                    continue
                elif line.startswith("#") and in_section:
                    in_section = False

                if in_section and line.strip():
                    member_items.append(line.rstrip())

                # Also catch standalone checkboxes anywhere
                if checkbox_pattern.match(line.strip()):
                    if line.rstrip() not in member_items:
                        member_items.append(line.rstrip())

            if member_items:
                lines_out.append(f"\n## {name} ({len(engine.crystals)}c / "
                                 f"{len(engine.formations)}f)")
                for item in member_items:
                    lines_out.append(item)

        if len(lines_out) <= 2:
            lines_out.append("\n*No open items found in any member fish.*")

        return "\n".join(lines_out)
