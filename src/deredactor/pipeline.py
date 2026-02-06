from __future__ import annotations

import os
import sys

from .detection import detect_redaction_bars, ocr_visible_text, get_context_for_bars
from .fonts import load_font, estimate_font_size, calibrate_font_size
from .padding import estimate_bar_padding
from .matching import find_all_candidates
from .dictionaries import load_dictionary
from .visualization import create_annotated_image


def run(image_path: str, font_path: str = None, tolerance_px: float = 5.0):
    """Run the full deredaction pipeline on an image."""

    print("=" * 60)
    print("  DEREDACTOR — Phase 1 Proof of Concept")
    print("=" * 60)

    # --- Check inputs ---
    if not os.path.exists(image_path):
        print(f"Error: Image not found: {image_path}")
        sys.exit(1)

    # --- Stage 1: Detect redaction bars ---
    print(f"\n[Stage 1] Detecting redaction bars in: {image_path}")
    bars = detect_redaction_bars(image_path)
    print(f"  Found {len(bars)} redaction bar(s):")
    for i, bar in enumerate(bars):
        print(f"    #{i+1}: {bar}")

    if not bars:
        print("  No bars detected. Try adjusting detection parameters.")
        return

    # --- Stage 2: OCR + font size estimation ---
    print(f"\n[Stage 2] Running OCR to estimate font size...")
    text_blocks = ocr_visible_text(image_path)
    print(f"  Detected {len(text_blocks)} text blocks")

    estimated_size = estimate_font_size(text_blocks)
    print(f"  Estimated font height (OCR boxes): {estimated_size:.1f}px")

    # Get context for each bar
    get_context_for_bars(bars, text_blocks)
    for i, bar in enumerate(bars):
        print(f"    Bar #{i+1} context: \"{bar.context_before}\" [REDACTED] \"{bar.context_after}\"")

    # --- Load font ---
    # Try to find a good font to use for width measurement
    if font_path is None:
        font_candidates = [
            "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
        for fp in font_candidates:
            if os.path.exists(fp):
                font_path = fp
                break

    if font_path is None:
        print("  Error: No suitable font found for rendering.")
        return

    print(f"  Using font: {font_path}")

    # Calibrate font size using visible word widths (more accurate than box heights)
    calibrated_size = calibrate_font_size(text_blocks, font_path)
    font = load_font(font_path, calibrated_size)

    # --- Stage 2.5: Estimate bar padding ---
    print(f"\n[Stage 2.5] Estimating bar padding...")
    estimate_bar_padding(bars, text_blocks, font)
    for i, bar in enumerate(bars):
        print(f"    Bar #{i+1}: estimated padding = {bar.estimated_padding:.1f}px")

    # --- Stage 3: Candidate matching ---
    print(f"\n[Stage 3] Loading dictionary and matching candidates...")
    first_names, last_names = load_dictionary()
    print(f"  Dictionary: {len(first_names):,} first names, {len(last_names):,} last names")

    # Use find_all_candidates for combined single + algebraic full-name matching
    results = {}
    for i, bar in enumerate(bars):
        print(f"\n  --- Bar #{i+1}: width={bar.width}px, padding={bar.estimated_padding:.1f}px ---")
        print(f"  Context: \"{bar.context_before}\" [???] \"{bar.context_after}\"")

        padding_half = bar.estimated_padding / 2 if bar.estimated_padding > 0 else 2.0
        candidates = find_all_candidates(
            bar=bar,
            first_names=first_names,
            last_names=last_names,
            font=font,
            padding=padding_half,
            tolerance_px=tolerance_px,
            max_results=20,
        )

        results[i] = candidates

        if candidates:
            print(f"  Found {len(candidates)} candidate(s) within ±{tolerance_px}px:")
            for j, c in enumerate(candidates[:10]):
                marker = " ◄ BEST" if j == 0 else ""
                print(f"    {j+1:3d}. {c}{marker}")
            if len(candidates) > 10:
                print(f"    ... and {len(candidates) - 10} more")
        else:
            print(f"  No candidates found within ±{tolerance_px}px tolerance.")
            print(f"  Try increasing tolerance or expanding dictionary.")

    # --- Generate annotated image ---
    output_path = image_path.rsplit(".", 1)[0] + "_annotated.png"
    create_annotated_image(image_path, bars, results, output_path)
    print(f"\n[Output] Annotated image saved to: {output_path}")

    print("\n" + "=" * 60)
    print("  Done!")
    print("=" * 60)

    return bars, results, output_path
