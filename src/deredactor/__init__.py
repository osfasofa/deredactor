"""
Deredactor — Image-based redaction reversal via width matching.

Pipeline:
  1. Load rasterized image
  2. Detect black redaction bars (threshold + contour detection)
  3. OCR visible text to estimate font size from character heights
  4. Brute-force a name dictionary — render each name in the detected font+size,
     compare rendered width to bar width, rank by closeness
"""
from __future__ import annotations

# Models
from .models import RedactionBar, Candidate, TextBlock

# Detection & OCR
from .detection import (
    detect_redaction_bars,
    ocr_visible_text,
    cluster_text_into_lines,
    get_context_for_bars,
)

# Fonts
from .fonts import load_font, get_text_width, estimate_font_size, calibrate_font_size

# Padding
from .padding import estimate_bar_padding

# Matching
from .matching import (
    find_candidates,
    find_candidates_with_padding,
    find_fullname_candidates,
    find_all_candidates,
)

# Dictionaries
from .dictionaries import (
    DICT_DIR,
    build_name_dictionary,
    download_census_surnames,
    download_ssa_firstnames,
    load_dictionary,
)

# Visualization
from .visualization import create_annotated_image

# Pipeline
from .pipeline import run

__all__ = [
    # Models
    "RedactionBar",
    "Candidate",
    "TextBlock",
    # Detection
    "detect_redaction_bars",
    "ocr_visible_text",
    "cluster_text_into_lines",
    "get_context_for_bars",
    # Fonts
    "load_font",
    "get_text_width",
    "estimate_font_size",
    "calibrate_font_size",
    # Padding
    "estimate_bar_padding",
    # Matching
    "find_candidates",
    "find_candidates_with_padding",
    "find_fullname_candidates",
    "find_all_candidates",
    # Dictionaries
    "DICT_DIR",
    "build_name_dictionary",
    "download_census_surnames",
    "download_ssa_firstnames",
    "load_dictionary",
    # Visualization
    "create_annotated_image",
    # Pipeline
    "run",
]
