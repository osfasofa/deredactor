# Deredactor — Project CLAUDE.md

## What This Project Is

Deredactor is a forensic document analysis tool that reverses redactions in rasterized images. It detects black redaction bars, identifies the font/size of surrounding text, and brute-forces candidate words by comparing rendered pixel widths against measured bar widths.

**Core insight:** In a proportional-width font, only a finite set of words render to a specific pixel width at a given font size. Measure the bar, render the dictionary, find the matches.

## Current State: Phase 1.5 (Python)

One monolith + test suite:
- `deredactor.py` — ~1000-line pipeline: detect bars → OCR → calibrate font → estimate padding → match candidates (brute-force + algebraic) → annotated output
- `generate_test_image.py` — Original test image generator
- `tests/` — 7 test files, ~50 tests (48 non-slow + 3 slow)

### What Works
- Bar detection via threshold + contour filtering (clean digital bars)
- Width-based font size calibration (more accurate than OCR box heights)
- **Bar padding estimation** — measures gaps between adjacent text and bar edges, multi-padding fallback
- **Padding-aware candidate matching** — subtracts estimated padding from bar width before matching
- **Algebraic full-name matching** — O(F + L log L + F log L) instead of O(F × L) brute-force
- **Real dictionaries** — 162K Census surnames + 6K+ SSA first names (auto-downloaded)
- **Correct reading-order context** — line clustering + X-sorted extraction
- Annotated image visualization
- CLI `download-dicts` command for pre-fetching dictionaries

### Known Issues (Priority Order)
1. **Width collision** — At 20pt TNR, ~60 names render to the same pixel width. Ranking within ties requires NLP context (Phase 4).
2. **Font identification** — Not implemented. Currently user must specify or auto-detect from system fonts.
3. **Single font assumption** — No support for mixed fonts in a document.
4. **No kerning compensation** — Sub-pixel rendering differences cause ±1-2px drift.
5. **SSA download blocked** — SSA.gov returns 403; using GitHub mirror as fallback (6K names vs 100K).

## Phased Roadmap

| Phase | Focus | Status |
|-------|-------|--------|
| 1 | POC — detect, calibrate, match | Done |
| 1.5 | Fix accuracy — padding estimation, context ordering, real dictionaries | **Done** |
| 2 | Font identification — ML model (font-classify) + API fallback | Next |
| 3 | API + Frontend — FastAPI backend, React viewer with interactive overlays | Planned |
| 4 | Intelligence — NLP/LLM context-aware ranking | Planned |
| 5 | Rust optimization — Only if perf requires it for large dictionary combos | Planned |

## Tech Stack & Dependencies

- **Language:** Python (CV/ML ecosystem)
- **Computer Vision:** OpenCV (bar detection, morphology, annotation)
- **OCR:** Tesseract via pytesseract
- **Font Rendering:** Pillow (ImageFont.getbbox for width measurement)
- **Data:** numpy
- **System Requirement:** `tesseract-ocr` must be installed
- **Font Files:** Needs TTF/OTF files. Liberation fonts are metrically compatible with TNR/Arial/Courier.

macOS font locations: `/Library/Fonts/`, `/System/Library/Fonts/`, `~/Library/Fonts/`

## Architecture — Target Structure

```
deredactor/
├── src/
│   ├── cli.py              # CLI entry point
│   ├── pipeline.py          # Orchestrates stages
│   ├── detection/           # Bar detection + OCR
│   ├── fonts/               # Font ID, calibration, metrics
│   ├── matching/            # Brute-force, padding, ranking
│   ├── dictionaries/        # Dictionary loaders (Census, SSA)
│   ├── visualization/       # Image annotation
│   └── models.py            # Dataclasses
├── data/
│   ├── dictionaries/        # Downloaded name lists
│   └── fonts/               # Common document fonts
├── tests/
├── documents/               # Project docs, plans, tasks
├── pyproject.toml
└── README.md
```

## Data Models (Current)

- `RedactionBar` — x, y, width, height, context_before, context_after
- `Candidate` — text, rendered_width, bar_width, error_px, error_pct
- `TextBlock` — text, x, y, width, height, confidence

## Key Technical Decisions

1. **Pillow `getbbox()` over fontTools** — Handles kerning/hinting automatically
2. **Width-based calibration over height detection** — Tesseract height boxes are unreliable
3. **Tolerance window (±5-8px)** — Sub-pixel/AA differences make exact matches unreliable
4. **Smart dictionary combination** — Pre-compute individual name widths, combine algebraically (O(F+L) not O(F×L))

## Working Conventions

### Project Structure
- `documents/` — Implementation plans, task tracking, design notes, meeting notes
- `DEREDACTOR_DESIGN_DOC.md` — Canonical design document (keep updated)
- `CLAUDE.md` — This file. Project context for Claude Code sessions.

### Development Style
- **Test-driven.** Write tests first, then implement. Tests are the source of truth for correctness.
- Python, keep it practical — this is a research/forensic tool, not a SaaS product (yet)
- pytest as the test framework
- Two categories of test images:
  - **Synthetic** — Generated by code with known ground truth (font, size, padding, exact text). Used for unit/regression tests. Reproducible.
  - **Real-world** — Actual redacted documents where the user knows the underlying text. Used for integration/acceptance tests. Stored in `tests/fixtures/real/`.
- Ground truth metadata lives alongside test images (JSON sidecar or fixture module)
- Test with `generate_test_image.py` ground truth: "Jonathan Martinez" (148px @ 20pt) and "Sarah Chen" (93px @ 20pt)
- Bars are 153px and 98px respectively (padding ~4-5px total)
- Accuracy target: ground truth in top 5 candidates for ≥80% of bars (Phase 1.5), ≥90% (Phase 2+)

### Parallelization
- Use sub-agents for independent tasks (research, implementation of separate modules, testing)
- Launch parallel agents when work items don't depend on each other
- Track tasks in `documents/` with implementation plans

### Git
- GitHub user: osfasofa
- Don't commit .env files or secrets
- Standard .gitignore: node_modules, dist, .env, __pycache__, *.pyc, .claude/settings.local.json

## References

- [Glyph Positions Break PDF Redaction (2022)](https://arxiv.org/pdf/2206.02285)
- [Bishop Fox Unredacter](https://bishopfox.com/blog/unredacter-tool-never-pixelation)
- [font-classify model](https://github.com/Storia-AI/font-classify)
- [US Census surnames](https://www2.census.gov/topics/genealogy/2010surnames/)
- [SSA baby names](https://www.ssa.gov/oact/babynames/names.zip)
