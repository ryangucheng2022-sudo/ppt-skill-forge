#!/usr/bin/env python3
"""Query generated PPT skill references dynamically by workflow phase or topic.

Keeps ``references/*.md`` as the single source of truth instead of duplicating
rules inside prompts or code. Reads optional ``references/rules_index.json``
if present, or falls back to sensible defaults covering forged packages.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
REFS_DIR = SKILL_DIR / "references"

DEFAULT_PHASE_MAP: dict[str, dict] = {
    "plan": {
        "summary": "Review brand fingerprint, font-size decisions, and slide storyline boundaries",
        "files": [
            ("style-fingerprint.md", ["Inventory", "Fonts", "Solid fills"]),
            ("derivation-decisions.md", []),
        ],
        "commands": [
            "python3 scripts/rules_query.py --phase design",
        ],
    },
    "design": {
        "summary": "16:9 inline vector canvas collaboration protocol & brand visual consistency",
        "files": [
            ("inline-canvas-protocol.md", ["默认执行契约", "单页与多页", "定向修改"]),
            ("style-fingerprint.md", ["Fonts", "Solid fills", "Corner furniture"]),
        ],
        "commands": [],
    },
    "build": {
        "summary": "Generate native editable PPTX from brand base and verified assets",
        "files": [
            ("style-fingerprint.md", ["Inventory", "Corner furniture"]),
        ],
        "commands": [
            "python3 scripts/check_geometry.py deck.pptx",
            "python3 scripts/check_content.py deck.pptx",
        ],
    },
    "edit": {
        "summary": "Lossless in-place text edits with geometry lock verification",
        "files": [
            ("inline-canvas-protocol.md", ["定向编辑纪律"]),
        ],
        "commands": [
            "python3 scripts/apply_text_edits.py extract in.pptx -o slots.json --lock layout.lock.json",
            "python3 scripts/apply_text_edits.py apply in.pptx --edits edits.json -o out.pptx --lock layout.lock.json",
        ],
    },
    "rebuild": {
        "summary": "Extract vector PDF regions, fonts, colors, and images before editable PPTX reconstruction",
        "files": [
            ("style-fingerprint.md", ["Fonts", "Solid fills"]),
        ],
        "commands": [
            "python3 scripts/extract_pdf_layout.py ref.pdf -o rebuild_work/",
        ],
    },
    "qa": {
        "summary": "Automated geometry/content gates, contact-sheet hashing, and cold-start blind visual QA",
        "files": [
            ("cold-start-qa.md", []),
        ],
        "commands": [
            "python3 scripts/check_geometry.py deck.pptx",
            "python3 scripts/check_content.py deck.pptx",
        ],
    },
}


def load_phase_map(refs_dir: Path) -> dict[str, dict]:
    index_path = refs_dir / "rules_index.json"
    if index_path.is_file():
        data = json.loads(index_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("phases"), dict):
            return data["phases"]
    return DEFAULT_PHASE_MAP


def split_sections(lines: list[str]) -> list[tuple[int, int, str, str]]:
    """Split Markdown lines into (start_line, end_line, heading, text) blocks."""
    sections: list[tuple[int, int, str, str]] = []
    cur_start = 1
    cur_heading = "(top)"
    buf: list[str] = []

    for lineno, line in enumerate(lines, start=1):
        if re.match(r"^#{1,3}\s+", line):
            if buf:
                sections.append((cur_start, lineno - 1, cur_heading, "\n".join(buf).strip()))
            cur_start = lineno
            cur_heading = line.lstrip("#").strip()
            buf = [line]
        else:
            buf.append(line)
    if buf:
        sections.append((cur_start, len(lines), cur_heading, "\n".join(buf).strip()))
    return sections


def query_phase(phase: str, refs_dir: Path, max_chars: int = 8000) -> dict:
    phase_map = load_phase_map(refs_dir)
    if phase not in phase_map:
        raise ValueError(f"Unknown phase {phase!r}; expected one of {sorted(phase_map)}")
    cfg = phase_map[phase]
    slices: list[dict] = []
    total_chars = 0

    for entry in cfg.get("files", []):
        fname, keywords = entry[0], entry[1] if len(entry) > 1 else []
        fpath = refs_dir / fname
        if not fpath.is_file():
            continue
        lines = fpath.read_text(encoding="utf-8").splitlines()
        sections = split_sections(lines)
        for s_line, e_line, heading, body in sections:
            if keywords and not any(k.lower() in (heading + "\n" + body).lower() for k in keywords):
                continue
            if total_chars + len(body) > max_chars and slices:
                break
            slices.append({
                "file": fname,
                "lines": f"{s_line}-{e_line}",
                "heading": heading,
                "content": body,
            })
            total_chars += len(body)

    return {
        "phase": phase,
        "summary": cfg.get("summary", ""),
        "commands": cfg.get("commands", []),
        "slices": slices,
    }


def search_refs(keyword: str, refs_dir: Path, max_hits: int = 20) -> list[dict]:
    needle = keyword.lower()
    hits: list[dict] = []
    for md_path in sorted(refs_dir.glob("*.md")):
        lines = md_path.read_text(encoding="utf-8").splitlines()
        for s_line, e_line, heading, body in split_sections(lines):
            if needle in (heading + "\n" + body).lower():
                hits.append({
                    "file": md_path.name,
                    "lines": f"{s_line}-{e_line}",
                    "heading": heading,
                    "excerpt": body[:400],
                })
                if len(hits) >= max_hits:
                    return hits
    return hits


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Slice presentation skill references by workflow phase or keyword.")
    ap.add_argument("--refs-dir", type=Path, default=REFS_DIR, help="Path to references/ directory")
    ap.add_argument("--phase", help="Workflow phase name (e.g., plan, design, build, edit, rebuild, qa)")
    ap.add_argument("--search", help="Keyword to search across references/*.md")
    ap.add_argument("--list", action="store_true", help="List available workflow phases")
    ap.add_argument("--max-chars", type=int, default=8000, help="Character budget per phase query")
    ap.add_argument("--json", action="store_true", help="Output JSON")
    args = ap.parse_args(argv)

    refs_dir = args.refs_dir.resolve()
    phase_map = load_phase_map(refs_dir)

    if args.list or (not args.phase and not args.search):
        payload = {k: v.get("summary", "") for k, v in phase_map.items()}
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            for k, desc in payload.items():
                print(f"- {k}: {desc}")
        return 0

    if args.phase:
        res = query_phase(args.phase, refs_dir, max_chars=args.max_chars)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"[{res['phase']}] {res['summary']}")
            for cmd in res["commands"]:
                print(f"  $ {cmd}")
            for sl in res["slices"]:
                print(f"\n--- {sl['file']}#L{sl['lines']} ({sl['heading']}) ---")
                print(sl["content"])
        return 0

    hits = search_refs(args.search, refs_dir)
    if args.json:
        print(json.dumps(hits, ensure_ascii=False, indent=2))
    else:
        for h in hits:
            print(f"- {h['file']}#L{h['lines']} | {h['heading']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
