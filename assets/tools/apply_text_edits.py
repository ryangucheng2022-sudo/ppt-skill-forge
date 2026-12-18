#!/usr/bin/env python3
"""Lossless in-place text slot editor with physical geometry lock (3A/3B separation).

Workflow:
1. extract: dump editable text/table slots (`slots.json`) and freeze top-level
   slide/shape geometry (`layout.lock.json`).
2. apply:   mutate text at the run level (preserving font/size/color/bold/align)
   without altering slide order, layout names, or shape geometry, then re-open
   and verify zero geometric drift against `layout.lock.json` (fail-closed).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from pptx import Presentation


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_slide_filter(spec: str | None, total: int) -> set[int]:
    if not spec:
        return set(range(1, total + 1))
    selected: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a_str, b_str = part.split("-", 1)
            a, b = int(a_str), int(b_str)
            if a > b:
                a, b = b, a
            selected.update(range(a, b + 1))
        else:
            selected.add(int(part))
    return {i for i in selected if 1 <= i <= total}


def snapshot_geometry(prs: Presentation, source_sha: str | None = None) -> dict:
    slides_lock: list[dict] = []
    for idx, slide in enumerate(prs.slides, start=1):
        shapes_lock = []
        for shp in slide.shapes:
            shapes_lock.append({
                "shape_id": int(shp.shape_id),
                "shape_name": shp.name or "",
                "shape_type": str(shp.shape_type),
                "left": int(shp.left),
                "top": int(shp.top),
                "width": int(shp.width),
                "height": int(shp.height),
                "rotation": float(shp.rotation),
            })
        slides_lock.append({
            "slide_idx": idx,
            "layout_name": slide.slide_layout.name if slide.slide_layout else "",
            "shapes": shapes_lock,
        })
    return {
        "source_sha256": source_sha or "",
        "slide_count": len(prs.slides),
        "slides": slides_lock,
    }


def extract_slots(pptx_path: Path, slides_spec: str | None = None) -> tuple[dict, dict]:
    prs = Presentation(str(pptx_path))
    source_sha = sha256_file(pptx_path)
    target_slides = parse_slide_filter(slides_spec, len(prs.slides))
    lock = snapshot_geometry(prs, source_sha)

    slots: list[dict] = []
    for s_idx, slide in enumerate(prs.slides, start=1):
        if s_idx not in target_slides:
            continue
        for shp in slide.shapes:
            geom = {
                "left": int(shp.left),
                "top": int(shp.top),
                "width": int(shp.width),
                "height": int(shp.height),
                "rotation": float(shp.rotation),
            }
            if shp.has_text_frame:
                for p_idx, para in enumerate(shp.text_frame.paragraphs):
                    slots.append({
                        "slide_idx": s_idx,
                        "shape_id": int(shp.shape_id),
                        "shape_name": shp.name or "",
                        "slot_type": "shape",
                        "paragraph_idx": p_idx,
                        "text": para.text,
                        "geometry_emu": geom,
                    })
            if shp.has_table:
                tbl = shp.table
                for r_idx, row in enumerate(tbl.rows):
                    for c_idx, cell in enumerate(row.cells):
                        for p_idx, para in enumerate(cell.text_frame.paragraphs):
                            slots.append({
                                "slide_idx": s_idx,
                                "shape_id": int(shp.shape_id),
                                "shape_name": shp.name or "",
                                "slot_type": "table_cell",
                                "row": r_idx,
                                "col": c_idx,
                                "paragraph_idx": p_idx,
                                "text": para.text,
                                "geometry_emu": geom,
                            })

    slots_doc = {
        "source_pptx": str(pptx_path),
        "source_sha256": source_sha,
        "slide_count": len(prs.slides),
        "slot_count": len(slots),
        "slots": slots,
    }
    return slots_doc, lock


def _replace_paragraph_text_preserve_style(para, new_text: str) -> None:
    """Replace paragraph text while preserving the first styled run."""
    runs = para.runs
    if runs:
        anchor_idx = 0
        for i, r in enumerate(runs):
            if r.text:
                anchor_idx = i
                break
        runs[anchor_idx].text = new_text
        for i, r in enumerate(runs):
            if i != anchor_idx:
                r.text = ""
    else:
        run = para.add_run()
        run.text = new_text


def _verify_geometry_lock(expected: dict, actual: dict) -> list[str]:
    errors: list[str] = []
    if expected.get("slide_count") != actual.get("slide_count"):
        errors.append(
            f"slide_count mismatch: lock={expected.get('slide_count')} actual={actual.get('slide_count')}"
        )
        return errors

    exp_slides = expected.get("slides", [])
    act_slides = actual.get("slides", [])
    for exp_s, act_s in zip(exp_slides, act_slides):
        s_idx = exp_s["slide_idx"]
        if exp_s.get("layout_name") != act_s.get("layout_name"):
            errors.append(
                f"slide {s_idx} layout_name drifted: {exp_s.get('layout_name')!r} -> {act_s.get('layout_name')!r}"
            )
        exp_map = {sh["shape_id"]: sh for sh in exp_s.get("shapes", [])}
        act_map = {sh["shape_id"]: sh for sh in act_s.get("shapes", [])}
        if set(exp_map.keys()) != set(act_map.keys()):
            missing = sorted(set(exp_map.keys()) - set(act_map.keys()))
            extra = sorted(set(act_map.keys()) - set(exp_map.keys()))
            errors.append(f"slide {s_idx} shape_id set changed: missing={missing}, extra={extra}")
            continue
        for sid, esh in exp_map.items():
            ash = act_map[sid]
            diffs = []
            for k in ("left", "top", "width", "height", "rotation"):
                if esh[k] != ash[k]:
                    diffs.append(f"{k}:{esh[k]}->{ash[k]}")
            if diffs:
                errors.append(f"slide {s_idx} shape {sid} ({esh.get('shape_name')}) drifted: {', '.join(diffs)}")
    return errors


def apply_edits(
    in_path: Path,
    edits_path: Path,
    out_path: Path,
    lock_path: Path | None,
    dry_run: bool,
    report_path: Path | None,
) -> int:
    if not dry_run and out_path.resolve() == in_path.resolve():
        print("ERROR: Refusing to overwrite input .pptx in-place; specify a distinct -o path.", file=sys.stderr)
        return 2

    edits_doc = json.loads(edits_path.read_text(encoding="utf-8"))
    allowed_slides = edits_doc.get("allowed_slides")
    allowed_set = set(int(x) for x in allowed_slides) if allowed_slides is not None else None

    prs = Presentation(str(in_path))
    pre_sha = sha256_file(in_path)
    pre_lock = snapshot_geometry(prs, pre_sha)

    if lock_path is not None:
        lock_doc = json.loads(lock_path.read_text(encoding="utf-8"))
        # Verify lock matches input before applying edits
        pre_diffs = _verify_geometry_lock(lock_doc, pre_lock)
        if pre_diffs:
            print("ERROR: Input .pptx does not match provided layout.lock.json:", file=sys.stderr)
            for err in pre_diffs[:20]:
                print(f"  - {err}", file=sys.stderr)
            return 1
    else:
        lock_doc = pre_lock

    changes: list[dict] = []

    # 1. Targeted slot edits
    for idx, item in enumerate(edits_doc.get("slot_edits", [])):
        s_idx = int(item["slide_idx"])
        if s_idx < 1 or s_idx > len(prs.slides):
            print(f"ERROR: slot_edits[{idx}] invalid slide_idx={s_idx}", file=sys.stderr)
            return 2
        if allowed_set is not None and s_idx not in allowed_set:
            print(f"ERROR: slot_edits[{idx}] slide {s_idx} is outside allowed_slides={sorted(allowed_set)}", file=sys.stderr)
            return 2

        slide = prs.slides[s_idx - 1]
        shape_id = int(item["shape_id"])
        target_shp = next((s for s in slide.shapes if int(s.shape_id) == shape_id), None)
        if target_shp is None:
            print(f"ERROR: slot_edits[{idx}] shape_id={shape_id} not found on slide {s_idx}", file=sys.stderr)
            return 2

        p_idx = int(item.get("paragraph_idx", 0))
        new_text = str(item["new_text"])

        if "row" in item and "col" in item:
            if not target_shp.has_table:
                print(f"ERROR: slot_edits[{idx}] shape_id={shape_id} has no table", file=sys.stderr)
                return 2
            cell = target_shp.table.cell(int(item["row"]), int(item["col"]))
            tf = cell.text_frame
        else:
            if not target_shp.has_text_frame:
                print(f"ERROR: slot_edits[{idx}] shape_id={shape_id} has no text_frame", file=sys.stderr)
                return 2
            tf = target_shp.text_frame

        if p_idx < 0 or p_idx >= len(tf.paragraphs):
            print(f"ERROR: slot_edits[{idx}] paragraph_idx={p_idx} out of range", file=sys.stderr)
            return 2

        para = tf.paragraphs[p_idx]
        old_text = para.text
        changes.append({
            "mode": "slot_edit",
            "slide_idx": s_idx,
            "shape_id": shape_id,
            "row": item.get("row"),
            "col": item.get("col"),
            "paragraph_idx": p_idx,
            "old_text": old_text,
            "new_text": new_text,
        })
        if not dry_run:
            _replace_paragraph_text_preserve_style(para, new_text)

    # 2. Scoped find_replace edits
    for idx, rule in enumerate(edits_doc.get("find_replace", [])):
        find_s = str(rule["find"])
        repl_s = str(rule["replace"])
        rule_slides = rule.get("slides")
        if rule_slides is not None:
            slide_targets = [int(x) for x in rule_slides]
            if allowed_set is not None:
                disallowed = [s for s in slide_targets if s not in allowed_set]
                if disallowed:
                    print(f"ERROR: find_replace[{idx}] targets disallowed slides {disallowed}", file=sys.stderr)
                    return 2
        else:
            slide_targets = sorted(allowed_set) if allowed_set is not None else list(range(1, len(prs.slides) + 1))

        for s_idx in slide_targets:
            if s_idx < 1 or s_idx > len(prs.slides):
                print(f"ERROR: find_replace[{idx}] invalid slide_idx={s_idx}", file=sys.stderr)
                return 2
            slide = prs.slides[s_idx - 1]
            for shp in slide.shapes:
                frames = []
                if shp.has_text_frame:
                    frames.append((None, None, shp.text_frame))
                if shp.has_table:
                    for r_i, row in enumerate(shp.table.rows):
                        for c_i, cell in enumerate(row.cells):
                            frames.append((r_i, c_i, cell.text_frame))
                for r_i, c_i, tf in frames:
                    for p_idx, para in enumerate(tf.paragraphs):
                        old_text = para.text
                        if find_s in old_text:
                            new_text = old_text.replace(find_s, repl_s)
                            changes.append({
                                "mode": "find_replace",
                                "slide_idx": s_idx,
                                "shape_id": int(shp.shape_id),
                                "row": r_i,
                                "col": c_i,
                                "paragraph_idx": p_idx,
                                "old_text": old_text,
                                "new_text": new_text,
                            })
                            if not dry_run:
                                _replace_paragraph_text_preserve_style(para, new_text)

    if dry_run:
        report = {
            "status": "DRY_RUN",
            "input_pptx": str(in_path),
            "change_count": len(changes),
            "changes": changes,
        }
        if report_path:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"DRY_RUN: {len(changes)} change(s) planned.")
        return 0

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))

    # Fail-closed post-write geometry lock verification
    reopened = Presentation(str(out_path))
    post_lock = snapshot_geometry(reopened, sha256_file(out_path))
    lock_errors = _verify_geometry_lock(lock_doc, post_lock)
    if lock_errors:
        out_path.unlink(missing_ok=True)
        print("ERROR: Layout lock violation after write; output removed:", file=sys.stderr)
        for err in lock_errors[:20]:
            print(f"  - {err}", file=sys.stderr)
        return 1

    report = {
        "status": "APPLIED_LOCK_VERIFIED",
        "input_pptx": str(in_path),
        "input_sha256": pre_sha,
        "output_pptx": str(out_path),
        "output_sha256": post_lock["source_sha256"],
        "change_count": len(changes),
        "changes": changes,
    }
    if report_path:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"APPLIED_LOCK_VERIFIED: {len(changes)} change(s) written to {out_path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Lossless in-place PPTX text slot editor with geometry lock.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ext = sub.add_parser("extract", help="Extract editable text slots and layout lock.")
    p_ext.add_argument("pptx", help="Source .pptx file (read-only).")
    p_ext.add_argument("-o", "--out", required=True, help="Output slots.json path.")
    p_ext.add_argument("--slides", help="Optional slide indices, e.g. 1,3-5.")
    p_ext.add_argument("--lock", help="Optional output layout.lock.json path.")

    p_app = sub.add_parser("apply", help="Apply text edits with run-level formatting & layout lock verification.")
    p_app.add_argument("pptx", help="Source .pptx file (read-only).")
    p_app.add_argument("--edits", required=True, help="Edits JSON path.")
    p_app.add_argument("-o", "--out", required=True, help="Output .pptx path (must differ from input).")
    p_app.add_argument("--lock", help="Optional layout.lock.json to verify against.")
    p_app.add_argument("--dry-run", action="store_true", help="Plan edits without writing output.")
    p_app.add_argument("--report", help="Optional JSON report path.")

    args = parser.parse_args()
    if args.cmd == "extract":
        in_path = Path(args.pptx)
        if not in_path.exists():
            print(f"ERROR: Missing input {in_path}", file=sys.stderr)
            return 2
        slots_doc, lock_doc = extract_slots(in_path, args.slides)
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(slots_doc, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.lock:
            lock_p = Path(args.lock)
            lock_p.parent.mkdir(parents=True, exist_ok=True)
            lock_p.write_text(json.dumps(lock_doc, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Extracted {slots_doc['slot_count']} slot(s) from {slots_doc['slide_count']} slide(s) -> {out_p}")
        return 0

    in_path = Path(args.pptx)
    edits_path = Path(args.edits)
    if not in_path.exists() or not edits_path.exists():
        print("ERROR: Missing input pptx or edits.json", file=sys.stderr)
        return 2
    return apply_edits(
        in_path=in_path,
        edits_path=edits_path,
        out_path=Path(args.out),
        lock_path=Path(args.lock) if args.lock else None,
        dry_run=args.dry_run,
        report_path=Path(args.report) if args.report else None,
    )


if __name__ == "__main__":
    sys.exit(main())
