# Tools Provenance

- `apply_text_edits.py`: Generic `python-pptx` two-phase in-place text/table editor with SHA-256 and physical geometry lock (`layout.lock.json`), copied verbatim from an enterprise PPT skill with zero company-specific logic.
- `extract_pdf_layout.py`: Generic vector PDF layout & asset inventory extractor (`fitz` / `pdfplumber` / `pypdf` fallback), copied verbatim with zero company-specific logic.
- `rules_query.py`: Config-driven adaptation of a dynamic Markdown reference slicer (`--phase` / `--search` / `--list`), generalized to read optional `references/rules_index.json` or forged-package `references/*.md` defaults without company-specific filenames.
