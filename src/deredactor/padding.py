from __future__ import annotations

from PIL import ImageFont

from .models import RedactionBar, TextBlock


def estimate_bar_padding(
    bars: list[RedactionBar],
    text_blocks: list[TextBlock],
    font: ImageFont.FreeTypeFont,
) -> None:
    """
    Estimate horizontal padding on each bar using visible text width comparison.

    Strategy:
    - For each bar, find calibration words on the same line
    - Render each calibration word and compare its rendered width to
      the OCR-detected bounding box width
    - The difference between OCR bbox and rendered width gives us
      a sense of how much "padding" OCR adds to text measurements
    - Use this to infer the per-side padding the redactor applied

    If no adjacent text is found, uses a default of 4px (typical padding).

    Mutates bar.estimated_padding in-place.
    """
    DEFAULT_PADDING = 4.0

    if not text_blocks or not bars:
        for bar in bars:
            bar.estimated_padding = DEFAULT_PADDING
        return

    # Try to estimate padding by measuring the gap between adjacent text
    # and bar edges, but cap it at a reasonable maximum
    MAX_GAP = 20  # only consider text within 20px of a bar edge
    all_per_side_gaps: list[float] = []

    for bar in bars:
        bar_center_y = bar.y + bar.height / 2
        bar_left = bar.x
        bar_right = bar.x + bar.width

        same_line = [
            b for b in text_blocks
            if abs((b.y + b.height / 2) - bar_center_y) < bar.height * 1.5
        ]

        # Find text that ends just before the bar (left side gap)
        text_before = [
            b for b in same_line
            if (b.x + b.width) <= bar_left and (bar_left - (b.x + b.width)) <= MAX_GAP
        ]
        if text_before:
            closest_before = max(text_before, key=lambda b: b.x + b.width)
            gap_left = bar_left - (closest_before.x + closest_before.width)
            if gap_left >= 0:
                all_per_side_gaps.append(float(gap_left))

        # Find text that starts just after the bar (right side gap)
        text_after = [
            b for b in same_line
            if b.x >= bar_right and (b.x - bar_right) <= MAX_GAP
        ]
        if text_after:
            closest_after = min(text_after, key=lambda b: b.x)
            gap_right = closest_after.x - bar_right
            if gap_right >= 0:
                all_per_side_gaps.append(float(gap_right))

    if all_per_side_gaps:
        # The measured gaps include both the bar padding AND any inter-word
        # spacing. Typical inter-word spacing in a document is ~4-8px.
        # The bar padding itself is usually smaller than the gap.
        # Use the minimum gap as a better estimate of per-side padding,
        # but cap at a reasonable range.
        min_gap = min(all_per_side_gaps)
        # Per-side padding is typically 1-5px; cap the estimate
        per_side = min(max(min_gap, 1.0), 5.0)
        total_padding = 2.0 * per_side
    else:
        total_padding = DEFAULT_PADDING

    for bar in bars:
        bar.estimated_padding = total_padding
