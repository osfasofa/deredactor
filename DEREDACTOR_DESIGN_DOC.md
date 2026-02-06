# Deredactor — Technical Design Document

## Project Overview

Deredactor is a forensic document analysis tool that attempts to reverse redactions in rasterized images. It works by detecting black redaction bars, identifying the font and size of surrounding text, and brute-forcing candidate words/names by comparing their rendered pixel widths against the measured bar widths.

**Primary use case:** Images (PNG, JPG, TIFF) of documents with digitally-drawn black rectangular redaction bars. Not PDFs (yet). Not hand-drawn marks (yet).

**Core insight:** In a proportional-width font, only a finite set of words will render to a specific pixel width at a given font size. By measuring a redaction bar's width and rendering dictionary words in the same font+size, we can identify which words could plausibly fit behind the bar.

---

## Current State (Phase 1 — Proof of Concept)

### What's Built and Working

Two Python scripts exist:

1. **`generate_test_image.py`** — Generates a synthetic redacted document image for testing. Creates a white page with Liberation Serif 20px text containing two redacted names ("Jonathan Martinez" and "Sarah Chen") covered by black rectangles with ~4px padding.

2. **`deredactor.py`** — The main pipeline script. CLI tool that takes an image path and runs the full detection → measurement → matching pipeline.

### Pipeline Stages (Implemented)

**Stage 1: Redaction Bar Detection**
- Loads image with OpenCV
- Converts to grayscale, thresholds at pixel value 30 to find black regions
- Applies morphological closing to merge fragmented edges
- Finds contours and filters by: minimum width (40px), height range (8-40px), aspect ratio (≥2.0), and dark pixel density (>80%)
- Returns `RedactionBar` objects with x, y, width, height
- Status: ✅ Working well for clean digital bars

**Stage 2: OCR + Font Size Estimation**
- Runs Tesseract OCR via pytesseract to get visible text with bounding boxes
- Two font size estimation methods:
  - `estimate_font_size()`: Simple — takes median height of OCR bounding boxes. Less accurate because Tesseract boxes are tighter than actual font metrics.
  - `calibrate_font_size()`: Better — iterates through font sizes 8-40px, renders each OCR'd word at that size, and finds the size that minimizes total width error across all visible words. On the test image, this calibrated to 19px (actual was 20px).
- Context extraction: For each bar, finds visible text blocks on the same line (within bar height tolerance) to the left and right, assembling "context_before" and "context_after" strings.
- Status: ✅ Working. Calibration is solid. Context extraction works but the word ordering sometimes jumbles because Tesseract doesn't guarantee reading order within a line.

**Stage 3: Candidate Matching**
- Loads a TTF font file at the calibrated size using Pillow
- Renders each dictionary entry with `font.getbbox()` to get pixel width
- Compares rendered width to bar width within a tolerance (default ±6px)
- Returns candidates sorted by absolute pixel error
- Status: ✅ Working. Successfully narrows thousands of names to ~20 candidates per bar.

**Visualization:**
- Generates an annotated copy of the image with green rectangles around detected bars, bar numbers, and top candidate labels in red.
- Status: ✅ Working.

### Known Issues and Gaps

1. **Bar Padding Problem (HIGH PRIORITY)**
   - Redaction bars are always wider than the text they cover (typically 2-8px of padding on each side).
   - The test image has ~4px total padding, meaning bars are 4-5px wider than the actual text width.
   - This causes the correct answer to rank lower or fall outside the tolerance window.
   - The ground truth names render at 148px and 93px at 20pt, but the bars are 153px and 98px.
   - **Solution needed:** Estimate the padding and subtract it before matching, or match against a range of adjusted widths.

2. **Font Identification Not Implemented**
   - Currently the font path is either auto-detected from system fonts or manually specified.
   - No ML-based font identification from the image yet.
   - For Phase 1 this is fine (user can specify the font), but Phase 2 needs the `font-classify` model or WhatFontIs API.

3. **Dictionary Is Tiny**
   - Current dictionary is hardcoded: 72 first names × 65 last names = ~4,800 entries.
   - Real deployment needs US Census surname list (~150K names), SSA first names, and custom upload support.

4. **Context Extraction Is Noisy**
   - Tesseract sometimes returns words out of reading order.
   - Context strings can include words from adjacent lines.
   - Needs better line-grouping logic.

5. **Single Font Assumption**
   - Currently assumes the entire document uses one font at one size.
   - Real documents may have mixed fonts (headers, body, footnotes).

6. **No Kerning Compensation**
   - `font.getbbox()` does account for basic kerning, but sub-pixel positioning differences between rendering engines can cause ±1-2px drift.

---

## Architecture

```
deredactor/
├── deredactor.py              # Main pipeline (all-in-one for now)
├── generate_test_image.py     # Test image generator
├── test_redacted_doc.png      # Generated test image
├── test_redacted_doc_annotated.png  # Output with annotations
└── (future structure below)
```

### Target Project Structure

```
deredactor/
├── src/
│   ├── __init__.py
│   ├── cli.py                 # CLI entry point (argparse or click)
│   ├── pipeline.py            # Orchestrates the stages
│   ├── detection/
│   │   ├── __init__.py
│   │   ├── bars.py            # Redaction bar detection (OpenCV)
│   │   └── text.py            # OCR + text block extraction
│   ├── fonts/
│   │   ├── __init__.py
│   │   ├── identify.py        # Font identification (ML + API)
│   │   ├── calibrate.py       # Font size calibration
│   │   └── metrics.py         # Font rendering + width measurement
│   ├── matching/
│   │   ├── __init__.py
│   │   ├── brute_force.py     # Width-based candidate matching
│   │   ├── padding.py         # Bar padding estimation
│   │   └── ranking.py         # Context-aware candidate ranking
│   ├── dictionaries/
│   │   ├── __init__.py
│   │   ├── loader.py          # Dictionary loading + management
│   │   ├── us_census.py       # Census surname downloader/parser
│   │   └── ssa_names.py       # SSA baby names downloader/parser
│   ├── visualization/
│   │   ├── __init__.py
│   │   └── annotate.py        # Image annotation + output
│   └── models.py              # Pydantic/dataclass models
├── data/
│   ├── dictionaries/          # Downloaded name lists
│   └── fonts/                 # Common document fonts for matching
├── tests/
│   ├── test_detection.py
│   ├── test_calibration.py
│   ├── test_matching.py
│   ├── fixtures/              # Test images
│   └── generate_fixtures.py   # Generate test images with known ground truth
├── requirements.txt
├── pyproject.toml
└── README.md
```

---

## Implementation Plan (Prioritized)

### Phase 1.5: Fix Core Accuracy (Do This First)

#### 1. Bar Padding Estimation
The redaction bar is always wider than the actual text. We need to estimate and compensate for this padding.

**Approach A — Measure padding from visible text-bar gaps:**
Look at where visible text ends and the bar begins. If the last character of "defendant," ends at x=340 and the bar starts at x=343, there's 3px of left padding. Do the same on the right side with the text after the bar. Average across all bars for a global padding estimate.

```python
def estimate_bar_padding(bars: list[RedactionBar], text_blocks: list[TextBlock]) -> float:
    """
    Estimate the horizontal padding inside redaction bars by measuring
    the gap between adjacent visible text and the bar edges.
    """
    gaps = []
    for bar in bars:
        # Find text block immediately before bar (same line, closest to left edge)
        # Gap = bar.x - (text.x + text.width)
        # Find text block immediately after bar (same line, closest to right edge)
        # Gap = text.x - (bar.x + bar.width)
        # Each gap represents one side's padding
        ...
    return np.median(gaps) if gaps else 3.0  # default 3px
```

Then in matching: `effective_width = bar.width - (2 * estimated_padding)`

**Approach B — Match against a padding range:**
Instead of a single width, try matching against `bar.width - padding` for padding in [0, 2, 4, 6, 8, 10]. Score candidates by best match across all padding values, with a slight preference for lower padding values (most bars have 2-5px per side).

**Recommendation:** Implement both. Use Approach A when there's good text adjacency data. Fall back to Approach B when text context is sparse.

#### 2. Improve Context Extraction
Fix the word ordering issue in context strings.

**Approach:**
- Group OCR text blocks into lines by Y coordinate (cluster blocks where `abs(y_center_a - y_center_b) < line_height * 0.5`)
- Within each line, sort blocks strictly by X coordinate
- For each bar, find which line it belongs to, then grab N words to the left and right in correct reading order

#### 3. Download Real Dictionaries
- **US Census surnames:** Available at https://www2.census.gov/topics/genealogy/2010surnames/names.zip — contains ~162K surnames with frequency data
- **SSA baby names:** Available at https://www.ssa.gov/oact/babynames/names.zip — first names by year, going back to 1880
- Parse these into simple text files at startup
- Generate full name combinations dynamically (don't pre-compute all combos — that's 162K × 100K = billions. Instead, for each bar, compute width for all first names, all last names, then only combine first+last pairs whose individual widths sum close to the target)

**Smart matching optimization for full names:**
```
target_width = bar_width - padding
space_width = get_text_width(" ", font)

# Pre-compute all first name widths
first_widths = {name: get_text_width(name, font) for name in first_names}
# Pre-compute all last name widths  
last_widths = {name: get_text_width(name, font) for name in last_names}

# For each first name, compute what last name width we need
for first, fw in first_widths.items():
    needed_last_width = target_width - fw - space_width
    # Binary search or hash lookup for last names near that width
```

This avoids rendering all 16 billion combinations. Instead it's O(F + L) pre-computation then O(F × log(L)) matching.

### Phase 2: Font Identification

#### Option A: font-classify (Open Source, Local)
- Model: `storia/font-classify-onnx` on HuggingFace
- Classifies ~3,000 Google Fonts
- Run inference on a crop of visible text from the document
- Requires: `onnxruntime`, model download (~50MB)
- Limitation: Only knows Google Fonts. Many documents use fonts not in Google Fonts (Times New Roman, Calibri, etc). But the closest Google Font match is often metrically similar enough.

**Implementation:**
```python
# pip install onnxruntime huggingface_hub
from huggingface_hub import hf_hub_download
import onnxruntime as ort

model_path = hf_hub_download("storia/font-classify-onnx", "model.onnx")
session = ort.InferenceSession(model_path)

# Crop a region of visible text, preprocess, run inference
# Returns top-K font predictions with confidence scores
```

#### Option B: WhatFontIs API (Free for Personal Use)
- Endpoint: REST API that accepts an image and returns top 20 font matches
- Database: ~990K fonts
- Rate limit: 200 requests/day (free tier)
- Returns font names + links to download them
- Better coverage than font-classify but requires internet

#### Option C: Manual Font Specification
- For many use cases, the user knows (or can guess) the font.
- Common document fonts: Times New Roman, Arial, Calibri, Courier New, Garamond, Georgia
- Provide a CLI flag `--font` to specify the font file path
- Ship a small collection of common document fonts in `data/fonts/`

**Recommendation:** Implement Option C first (already partially done), then add Option A, with Option B as a fallback. In the CLI, the flow would be:
1. If `--font` is specified, use that
2. Else, try font-classify on visible text
3. If low confidence, try top 3-5 common document fonts and pick whichever gives the best calibration score

### Phase 3: API + Frontend

#### FastAPI Backend
```python
# Endpoints:
POST /api/upload              # Upload image, returns job_id
GET  /api/jobs/{id}/status    # Job status
GET  /api/jobs/{id}/results   # Full results with candidates
POST /api/jobs/{id}/analyze   # Re-run with different params (font, tolerance, dictionary)
GET  /api/dictionaries        # List available dictionaries
POST /api/dictionaries        # Upload custom dictionary
```

Use background tasks (or BullMQ if you want to keep it in the Node ecosystem with a Python worker) for the analysis pipeline since it can take a few seconds for large dictionaries.

#### React Frontend
- Drag-and-drop image upload zone
- Document viewer that renders the image with interactive overlays:
  - Green rectangles around detected bars (clickable)
  - Click a bar to see its candidates in a side panel
- Side panel showing:
  - Bar dimensions and context
  - Ranked candidate list with confidence scores
  - Ability to filter/search candidates
- Settings panel:
  - Font selection (dropdown of common fonts + custom upload)
  - Font size override
  - Tolerance slider
  - Dictionary selection (checkboxes for Census/SSA/Custom)
  - Padding estimation toggle

### Phase 4: Intelligence Layer

#### Context-Aware Ranking with NLP
Use spaCy or a small language model to rank candidates by contextual plausibility.

```python
import spacy
nlp = spacy.load("en_core_web_sm")

def rank_by_context(candidates, context_before, context_after):
    """
    Score each candidate by how well it fits the grammatical and semantic
    context of the surrounding text.
    """
    scores = []
    for candidate in candidates:
        sentence = f"{context_before} {candidate.text} {context_after}"
        doc = nlp(sentence)
        # Check: does the candidate parse as the expected entity type?
        # e.g., if context suggests a person name, does spaCy tag it as PERSON?
        for ent in doc.ents:
            if candidate.text in ent.text and ent.label_ == "PERSON":
                scores.append((candidate, 1.0))  # boost
                break
        else:
            scores.append((candidate, 0.5))  # neutral
    return sorted(scores, key=lambda x: (-x[1], x[0].error_px))
```

#### LLM-Assisted Ranking (Optional, Powerful)
Feed the context + candidate list to Claude API and ask it to rank by plausibility:
```
Given this sentence with a redacted word:
"The defendant, [REDACTED], was seen entering the building"

The redacted word is approximately 148 pixels wide in Times New Roman 12pt.
These names fit that width: [list of candidates]

Rank these by how likely they are to appear in this legal document context.
```

### Phase 5: Rust Optimization (Only If Needed)

The width matching math is the only part that might benefit from Rust. The core computation is:

```rust
// For each word in dictionary:
//   width = sum of glyph advance widths * scale factor + kerning adjustments
//   if abs(width - target) < tolerance: add to results
```

Libraries:
- `ab_glyph` or `rusttype` for TTF parsing and glyph metrics
- `pyo3` to expose as a Python extension module

Benchmark first. With `fontTools` in Python doing pure metric calculation (no rendering), processing 150K names takes <1 second. Only move to Rust if you're doing multi-word combinations (first × last) and it becomes slow.

---

## Dependencies

### Python (requirements.txt)
```
opencv-python-headless>=4.8.0
Pillow>=10.0.0
pytesseract>=0.3.10
fonttools>=4.40.0
numpy>=1.24.0
# Phase 2:
# onnxruntime>=1.16.0
# huggingface-hub>=0.20.0
# Phase 3:
# fastapi>=0.100.0
# uvicorn>=0.23.0
# python-multipart>=0.0.6
# Phase 4:
# spacy>=3.6.0
```

### System
```
tesseract-ocr (apt install tesseract-ocr)
```

### Fonts
The tool needs access to TTF/OTF font files for rendering. Common locations:
- Linux: `/usr/share/fonts/truetype/`
- macOS: `/Library/Fonts/`, `/System/Library/Fonts/`
- Windows: `C:\Windows\Fonts\`

Liberation fonts (Liberation Serif, Sans, Mono) are metrically compatible with Times New Roman, Arial, and Courier New respectively. They're a good default and are available on most Linux systems.

---

## Data Models

```python
@dataclass
class RedactionBar:
    x: int                    # Left edge in pixels
    y: int                    # Top edge in pixels
    width: int                # Bar width in pixels
    height: int               # Bar height in pixels
    context_before: str       # Visible text before the bar (same line)
    context_after: str        # Visible text after the bar (same line)
    estimated_padding: float  # Estimated per-side padding in pixels

@dataclass
class Candidate:
    text: str                 # The candidate word/name
    rendered_width: float     # Width when rendered in detected font+size
    bar_width: int            # The actual bar width
    effective_width: float    # Bar width minus estimated padding
    error_px: float           # abs(rendered_width - effective_width)
    error_pct: float          # Percentage error
    context_score: float      # NLP context plausibility (0-1), Phase 4

@dataclass
class TextBlock:
    text: str                 # OCR'd text content
    x: int                    # Left edge
    y: int                    # Top edge
    width: int                # Bounding box width
    height: int               # Bounding box height
    confidence: float         # OCR confidence (0-100)
    line_index: int           # Which line this belongs to (computed)

@dataclass
class AnalysisResult:
    image_path: str
    detected_font: str        # Font file path or name
    calibrated_size: float    # Font size in pixels
    estimated_padding: float  # Per-side bar padding
    bars: list[RedactionBar]
    candidates: dict[int, list[Candidate]]  # bar_index → candidates
```

---

## CLI Interface (Target)

```bash
# Basic usage — auto-detect everything
python -m deredactor analyze image.png

# Specify font
python -m deredactor analyze image.png --font /path/to/TimesNewRoman.ttf

# Adjust tolerance
python -m deredactor analyze image.png --tolerance 8

# Use specific dictionary
python -m deredactor analyze image.png --dict census --dict ssa

# Custom word list
python -m deredactor analyze image.png --wordlist my_names.txt

# Output options
python -m deredactor analyze image.png --output results.json --annotate annotated.png

# Download dictionaries
python -m deredactor download-dicts

# List available system fonts
python -m deredactor list-fonts
```

---

## Testing Strategy

### Test Image Generator
`generate_test_image.py` creates synthetic documents with known ground truth. Extend this to generate test cases for:
- Different fonts (serif, sans-serif, monospace)
- Different font sizes (8pt, 12pt, 16pt, 24pt)
- Different bar padding amounts (0px, 2px, 4px, 8px)
- Multiple bars per line
- Bars at start/end of lines (no context on one side)
- Very short redactions (single word) and very long ones (full name + title)

### Accuracy Metric
For each test image with known ground truth:
```
accuracy = (number of bars where ground truth appears in top-N candidates) / (total bars)
```

Target: Ground truth in top 5 candidates for ≥80% of bars at Phase 1.5, ≥90% at Phase 2+.

### Unit Tests
- `test_detection.py`: Bar detection on various images (clean bars, noisy backgrounds, multiple bars)
- `test_calibration.py`: Font size calibration accuracy across different fonts and sizes
- `test_matching.py`: Candidate matching with known widths, verify ground truth appears in results
- `test_padding.py`: Padding estimation accuracy

---

## Key Technical Decisions

1. **Python over Node.js for the core pipeline** — OpenCV, Pillow, Tesseract, ML models all have mature Python bindings. The CV/ML ecosystem is overwhelmingly Python. The eventual frontend/API can be Node if desired, calling Python workers.

2. **Pillow `getbbox()` for width measurement over fontTools glyph metrics** — `getbbox()` accounts for kerning and hinting automatically. fontTools gives raw advance widths which need manual kerning table lookups. Start with Pillow; switch to fontTools only if performance requires it.

3. **Calibration over direct size detection** — Measuring font size from OCR bounding box heights is unreliable (Tesseract boxes are tighter than font metrics). Width-based calibration against known visible words is much more accurate.

4. **Tolerance window over exact matching** — Due to sub-pixel rendering differences, anti-aliasing, and padding uncertainty, exact pixel matches are unreliable. A tolerance of ±5-8px balances precision vs recall.

5. **Smart dictionary combination over brute-force cartesian product** — For "First Last" name matching, pre-compute individual widths and combine algebraically rather than rendering all F×L combinations.

---

## References

- "Story Beyond the Eye: Glyph Positions Break PDF Text Redaction" (2022) — Academic paper on PDF deredaction using sub-pixel glyph positioning: https://arxiv.org/pdf/2206.02285
- Bishop Fox "Unredacter" — Tool for reversing pixelated redactions: https://bishopfox.com/blog/unredacter-tool-never-pixelation
- font-classify — Open-source font identification model: https://github.com/Storia-AI/font-classify
- WhatFontIs API — Font identification API: https://www.whatfontis.com/API-identify-fonts-from-image.html
- US Census surname data: https://www2.census.gov/topics/genealogy/2010surnames/
- SSA baby names: https://www.ssa.gov/oact/babynames/names.zip
