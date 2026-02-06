from __future__ import annotations

import numpy as np
from PIL import ImageFont

from .models import TextBlock


def load_font(font_path: str, size_px: float) -> ImageFont.FreeTypeFont:
    """Load a TTF font at the given pixel size."""
    return ImageFont.truetype(font_path, size=int(round(size_px)))


def get_text_width(text: str, font: ImageFont.FreeTypeFont) -> float:
    """Get the rendered pixel width of text in the given font."""
    bbox = font.getbbox(text)
    return bbox[2] - bbox[0]


def estimate_font_size(text_blocks: list[TextBlock]) -> float:
    """
    Estimate the font size in pixels by looking at the height of detected text blocks.

    We take the median height of word-level bounding boxes as our best guess
    for the font's rendered height in pixels.
    """
    if not text_blocks:
        return 20.0  # fallback

    heights = [b.height for b in text_blocks if len(b.text) > 2]  # skip tiny words
    if not heights:
        return 20.0

    return float(np.median(heights))


def calibrate_font_size(
    text_blocks: list[TextBlock],
    font_path: str,
    size_range: tuple[int, int] = (8, 40),
) -> float:
    """
    More accurate font size estimation: use the WIDTHS of known visible words.

    For each candidate font size, render the OCR'd words and compare their
    rendered widths to the OCR-measured widths. The size that minimizes the
    total width error across all words is our best estimate.

    This is way more reliable than using bounding box heights, because
    Tesseract's height boxes are often tighter than the actual font metrics.
    """
    # Use longer words for more reliable width comparison
    calibration_words = [
        b for b in text_blocks
        if len(b.text) >= 4 and b.text.isalpha() and b.confidence >= 80
    ]

    if len(calibration_words) < 3:
        print("  Warning: Not enough calibration words, falling back to height estimation")
        return estimate_font_size(text_blocks)

    best_size = 12.0
    best_error = float("inf")

    for size in range(size_range[0], size_range[1] + 1):
        font = ImageFont.truetype(font_path, size=size)
        total_error = 0
        count = 0

        for block in calibration_words:
            rendered_width = get_text_width(block.text, font)
            error = abs(rendered_width - block.width)
            total_error += error
            count += 1

        avg_error = total_error / max(count, 1)

        if avg_error < best_error:
            best_error = avg_error
            best_size = float(size)

    # Also try half-point sizes around the winner
    for half in [best_size - 0.5, best_size + 0.5]:
        if half < size_range[0] or half > size_range[1]:
            continue
        font = ImageFont.truetype(font_path, size=int(round(half)))
        total_error = sum(
            abs(get_text_width(b.text, font) - b.width) for b in calibration_words
        )
        avg_error = total_error / len(calibration_words)
        if avg_error < best_error:
            best_error = avg_error
            best_size = half

    print(f"  Calibrated font size: {best_size}px (avg width error: {best_error:.1f}px across {len(calibration_words)} words)")
    return best_size
