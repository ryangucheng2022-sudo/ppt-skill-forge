# Changelog

## v0.2.0 (2026-12-18)

Upgrade forged skills from checker-only skeletons to full-lifecycle authoring, editing, PDF reconstruction, and visual QA kits:

- `assets/tools/apply_text_edits.py`: two-phase lossless in-place text/table editor with SHA-256 and physical `layout.lock.json` verification (fail-closed on any coordinate or slide drift).
- `assets/tools/extract_pdf_layout.py`: vector PDF shape/font/color/image layout extractor (`fitz` / `pdfplumber` / `pypdf`).
- `assets/tools/rules_query.py`: config-driven Markdown rule slicer by workflow phase (`plan`, `design`, `build`, `edit`, `rebuild`, `qa`) or search keyword.
- `references/inline-canvas-protocol.md`: 16:9 inline vector mockup & multi-slide pager collaboration protocol (`viewBox="0 0 1600 900"`).
- `references/cold-start-qa.md`: zero-history blind subagent visual QA workflow anchored by SHA-256 contact-sheet manifests.
- `scripts/forge_skill.py` & `templates/generated-skill.md`: automatically bundle the 3 generic tools and 2 protocols into every generated company PPT skill.
- `scripts/check_consistency.py`: added smoke tests for `rules_query.py`, `extract_pdf_layout.py`, and end-to-end lock-verified `apply_text_edits.py` round-trip on the Meridian corpus.

## v0.1.0 (2026-11-05)

Initial release.

- Five-stage method (inventory → fingerprint → derive + decide → generate →
  verify) documented in SKILL.md and references/method.md.
- scripts/extract_fingerprint.py: style fingerprint from observed usage —
  font-size histogram, fonts, solid fills, corner-furniture clusters, theme
  for contrast.
- scripts/derive_whitelist.py: three-layer whitelist derivation
  (quarter-grid regulars / auto-fit class / decision items) emitting a
  font_sizes.json candidate plus a human decision list.
- scripts/forge_skill.py: generates a self-contained company PPT skill
  (SKILL.md, generic checkers with config-driven specificity, fingerprint
  and decision references, assets).
- Worked example: fictional, fully reproducible Meridian corpus in
  examples/meridian-ppt/ — raw derivation, decision items, sign-off and
  the negative control are all recorded. (The pipeline was also validated
  against a production enterprise skill during development.)
- scripts/check_consistency.py: derivation determinism, forge smoke test,
  checker-logic integrity, orphan-file check.
- CI kit in ci/ (ready to enable; see ci/README.md).
