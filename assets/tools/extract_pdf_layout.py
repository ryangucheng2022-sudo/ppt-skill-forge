#!/usr/bin/env python3
"""Extract vector layout regions and embedded assets directly from a PDF.

Replaces LibreOffice rasterization for vector PDFs during rebuild workflows.
Probes installed PDF backends in priority order: fitz (PyMuPDF) -> pdfplumber -> pypdf.
Outputs:
  - <out_dir>/pdf_inventory.json
  - <out_dir>/reconstruction_inventory.md
  - <out_dir>/assets/p{N}_img{M}.{ext} (when extracted by PyMuPDF)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _detect_backend() -> str | None:
    for name in ("fitz", "pdfplumber", "pypdf"):
        try:
            __import__(name)
            return name
        except Exception:
            continue
    return None


def _parse_pages(spec: str | None, total: int) -> list[int]:
    if not spec:
        return list(range(1, total + 1))
    picked: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a_s, b_s = part.split("-", 1)
            a, b = int(a_s), int(b_s)
            if a > b:
                a, b = b, a
            picked.update(range(a, b + 1))
        else:
            picked.add(int(part))
    return sorted(i for i in picked if 1 <= i <= total)


def _norm_bbox(bbox: tuple[float, float, float, float], w: float, h: float) -> list[int]:
    if w <= 0 or h <= 0:
        return [0, 0, 0, 0]
    x0, y0, x1, y1 = bbox
    return [
        max(0, min(1000, int(round(x0 / w * 1000)))),
        max(0, min(1000, int(round(y0 / h * 1000)))),
        max(0, min(1000, int(round(x1 / w * 1000)))),
        max(0, min(1000, int(round(y1 / h * 1000)))),
    ]


def _int_color_to_hex(val: int | None) -> str | None:
    if val is None:
        return None
    return f"#{val & 0xFFFFFF:06X}"


def _extract_with_fitz(pdf_path: Path, out_dir: Path, pages_spec: str | None) -> dict:
    import fitz

    assets_dir = out_dir / "assets"
    doc = fitz.open(str(pdf_path))
    try:
        total = len(doc)
        targets = _parse_pages(pages_spec, total)
        pages_out: list[dict] = []

        for p_no in targets:
            page = doc[p_no - 1]
            rect = page.rect
            w_pt, h_pt = float(rect.width), float(rect.height)
            regions: list[dict] = []
            z_idx = 0

            # 1. Vector drawings (shapes / lines / panels)
            try:
                drawings = page.get_drawings()
            except Exception:
                drawings = []
            for d in drawings:
                d_rect = d.get("rect")
                if not d_rect:
                    continue
                if d_rect.width < 2 and d_rect.height < 2:
                    continue
                z_idx += 1
                fill = d.get("fill")
                stroke = d.get("color")
                fill_hex = "#{:02X}{:02X}{:02X}".format(*(int(max(0, min(1, c)) * 255) for c in fill[:3])) if fill else None
                stroke_hex = "#{:02X}{:02X}{:02X}".format(*(int(max(0, min(1, c)) * 255) for c in stroke[:3])) if stroke else None
                regions.append({
                    "id": f"p{p_no}_r{z_idx:03d}",
                    "bbox_norm_1000": _norm_bbox((d_rect.x0, d_rect.y0, d_rect.x1, d_rect.y1), w_pt, h_pt),
                    "family": "native_shape",
                    "text": "",
                    "font_size": None,
                    "color": fill_hex or stroke_hex,
                    "fill": fill_hex,
                    "stroke": stroke_hex,
                    "confidence": "high",
                    "sufficiency": "vector_reconstructable",
                    "z_order": z_idx,
                })

            # 2. Embedded images
            img_infos = page.get_images(full=True)
            img_counter = 0
            for info in img_infos:
                xref = info[0]
                rects = page.get_image_rects(xref)
                try:
                    extracted = doc.extract_image(xref)
                except Exception:
                    extracted = None
                asset_rel = None
                px_size = None
                if extracted and extracted.get("image"):
                    assets_dir.mkdir(parents=True, exist_ok=True)
                    img_counter += 1
                    ext = extracted.get("ext", "png")
                    asset_file = assets_dir / f"p{p_no}_img{img_counter}.{ext}"
                    asset_file.write_bytes(extracted["image"])
                    asset_rel = f"assets/{asset_file.name}"
                    px_size = [int(extracted.get("width", 0)), int(extracted.get("height", 0))]

                for ir in (rects or [rect]):
                    z_idx += 1
                    regions.append({
                        "id": f"p{p_no}_r{z_idx:03d}",
                        "bbox_norm_1000": _norm_bbox((ir.x0, ir.y0, ir.x1, ir.y1), w_pt, h_pt),
                        "family": "image_layer",
                        "text": "",
                        "font_size": None,
                        "color": None,
                        "asset_path": asset_rel,
                        "pixel_size": px_size,
                        "confidence": "high",
                        "sufficiency": "source_crop_or_extract",
                        "z_order": z_idx,
                    })

            # 3. Text blocks / lines
            text_dict = page.get_text("dict")
            text_count = 0
            for blk in text_dict.get("blocks", []):
                if blk.get("type") != 0:
                    continue
                for line in blk.get("lines", []):
                    spans = line.get("spans", [])
                    line_txt = "".join(sp.get("text", "") for sp in spans).strip()
                    if not line_txt:
                        continue
                    text_count += 1
                    z_idx += 1
                    first_sp = spans[0] if spans else {}
                    lb = line.get("bbox", blk.get("bbox", (0, 0, 0, 0)))
                    regions.append({
                        "id": f"p{p_no}_r{z_idx:03d}",
                        "bbox_norm_1000": _norm_bbox(tuple(lb), w_pt, h_pt),
                        "family": "native_text",
                        "text": line_txt,
                        "font": first_sp.get("font"),
                        "font_size": round(float(first_sp.get("size", 0)), 2) if first_sp.get("size") else None,
                        "color": _int_color_to_hex(first_sp.get("color")),
                        "confidence": "high",
                        "sufficiency": "vector_text",
                        "z_order": z_idx,
                    })

            scanned_page = text_count == 0 and len(img_infos) > 0
            pages_out.append({
                "page_no": p_no,
                "width_pt": round(w_pt, 2),
                "height_pt": round(h_pt, 2),
                "aspect_ratio": round(w_pt / h_pt, 4) if h_pt else 0.0,
                "scanned_page": scanned_page,
                "region_count": len(regions),
                "regions": regions,
            })

        return {
            "source_pdf": str(pdf_path),
            "backend": "fitz",
            "page_count": total,
            "extracted_pages": len(pages_out),
            "pages": pages_out,
        }
    finally:
        doc.close()


def _extract_with_pdfplumber(pdf_path: Path, pages_spec: str | None) -> dict:
    import pdfplumber

    with pdfplumber.open(str(pdf_path)) as pdf:
        total = len(pdf.pages)
        targets = _parse_pages(pages_spec, total)
        pages_out: list[dict] = []
        for p_no in targets:
            page = pdf.pages[p_no - 1]
            w_pt, h_pt = float(page.width), float(page.height)
            regions: list[dict] = []
            z_idx = 0
            for rect in page.rects:
                z_idx += 1
                regions.append({
                    "id": f"p{p_no}_r{z_idx:03d}",
                    "bbox_norm_1000": _norm_bbox((rect["x0"], rect["top"], rect["x1"], rect["bottom"]), w_pt, h_pt),
                    "family": "native_shape",
                    "text": "",
                    "font_size": None,
                    "color": None,
                    "confidence": "medium",
                    "sufficiency": "vector_reconstructable",
                    "z_order": z_idx,
                })
            words = page.extract_words() or []
            for w in words:
                z_idx += 1
                regions.append({
                    "id": f"p{p_no}_r{z_idx:03d}",
                    "bbox_norm_1000": _norm_bbox((w["x0"], w["top"], w["x1"], w["bottom"]), w_pt, h_pt),
                    "family": "native_text",
                    "text": w["text"],
                    "font_size": None,
                    "color": None,
                    "confidence": "high",
                    "sufficiency": "vector_text",
                    "z_order": z_idx,
                })
            scanned_page = len(words) == 0 and len(page.images or []) > 0
            pages_out.append({
                "page_no": p_no,
                "width_pt": round(w_pt, 2),
                "height_pt": round(h_pt, 2),
                "aspect_ratio": round(w_pt / h_pt, 4) if h_pt else 0.0,
                "scanned_page": scanned_page,
                "region_count": len(regions),
                "regions": regions,
            })
        return {
            "source_pdf": str(pdf_path),
            "backend": "pdfplumber",
            "page_count": total,
            "extracted_pages": len(pages_out),
            "pages": pages_out,
        }


def _extract_with_pypdf(pdf_path: Path, pages_spec: str | None) -> dict:
    from pypdf import PdfReader

    reader = PdfReader(str(pdf_path))
    total = len(reader.pages)
    targets = _parse_pages(pages_spec, total)
    pages_out: list[dict] = []
    for p_no in targets:
        page = reader.pages[p_no - 1]
        box = page.mediabox
        w_pt, h_pt = float(box.width), float(box.height)
        txt = (page.extract_text() or "").strip()
        regions = []
        if txt:
            regions.append({
                "id": f"p{p_no}_r001",
                "bbox_norm_1000": [0, 0, 1000, 1000],
                "family": "native_text",
                "text": txt,
                "font_size": None,
                "color": None,
                "confidence": "medium",
                "sufficiency": "text_only_fallback",
                "z_order": 1,
            })
        pages_out.append({
            "page_no": p_no,
            "width_pt": round(w_pt, 2),
            "height_pt": round(h_pt, 2),
            "aspect_ratio": round(w_pt / h_pt, 4) if h_pt else 0.0,
            "scanned_page": len(txt) == 0,
            "region_count": len(regions),
            "regions": regions,
        })
    return {
        "source_pdf": str(pdf_path),
        "backend": "pypdf",
        "page_count": total,
        "extracted_pages": len(pages_out),
        "pages": pages_out,
    }


def render_inventory_markdown(inv: dict) -> str:
    lines = [
        "# 结构化复刻清单（PDF 矢量提取）",
        "",
        f"- 源文件：`{inv['source_pdf']}`",
        f"- 解析后端：`{inv['backend']}` | 总页数：{inv['page_count']} | 提取页数：{inv['extracted_pages']}",
        "- 说明：本清单仅记录 PDF 可见矢量/文本/图像事实；`scanned_page=true` 的页面需转图片接地裁切流程。",
        "",
    ]
    for page in inv["pages"]:
        lines.append(
            f"## Page {page['page_no']} ({page['width_pt']}×{page['height_pt']} pt, "
            f"scanned_page={str(page['scanned_page']).lower()}, regions={page['region_count']})"
        )
        lines.append("")
        if page["scanned_page"]:
            lines.append("> [提示] 本页未检测到可提取矢量文本，判定为扫描页，请转用截图接地与裁图流程。")
            lines.append("")
        lines.append("| 区域 ID | bbox (0-1000) | 内容族 | 逐字文本 / 素材 | 字号/颜色 | 置信度 | 充分性 | z 序 |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
        for r in page["regions"]:
            txt_col = r.get("text") or r.get("asset_path") or "(shape)"
            txt_col = str(txt_col).replace("|", "\\|").replace("\n", " ")[:80]
            style_col = f"{r.get('font_size') or '-'} / {r.get('color') or '-'}"
            lines.append(
                f"| {r['id']} | {r['bbox_norm_1000']} | {r['family']} | {txt_col} | {style_col} | {r['confidence']} | {r['sufficiency']} | {r['z_order']} |"
            )
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract vector layout & assets from PDF.")
    parser.add_argument("pdf", help="Input PDF file.")
    parser.add_argument("-o", "--out-dir", required=True, help="Output directory for inventory & assets.")
    parser.add_argument("--pages", help="Page selection, e.g. 1-3,5.")
    parser.add_argument("--json", action="store_true", help="Print pdf_inventory JSON to stdout.")
    args = parser.parse_args()

    backend = _detect_backend()
    if backend is None:
        print(
            "ERROR: No PDF parser installed (checked fitz/PyMuPDF, pdfplumber, pypdf). "
            "Install PyMuPDF via: python3 -m pip install pymupdf",
            file=sys.stderr,
        )
        return 3

    pdf_path = Path(args.pdf)
    if not pdf_path.exists():
        print(f"ERROR: Missing PDF file: {pdf_path}", file=sys.stderr)
        return 2

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if backend == "fitz":
        inv = _extract_with_fitz(pdf_path, out_dir, args.pages)
    elif backend == "pdfplumber":
        inv = _extract_with_pdfplumber(pdf_path, args.pages)
    else:
        inv = _extract_with_pypdf(pdf_path, args.pages)

    inv_json_path = out_dir / "pdf_inventory.json"
    inv_md_path = out_dir / "reconstruction_inventory.md"
    inv_json_path.write_text(json.dumps(inv, ensure_ascii=False, indent=2), encoding="utf-8")
    inv_md_path.write_text(render_inventory_markdown(inv), encoding="utf-8")

    if args.json:
        print(json.dumps(inv, ensure_ascii=False, indent=2))
    else:
        print(f"Extracted {inv['extracted_pages']} page(s) via {backend} -> {inv_json_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
