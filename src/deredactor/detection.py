from __future__ import annotations

import cv2
import numpy as np
import pytesseract

from .models import RedactionBar, TextBlock


def detect_redaction_bars(
    image_path: str,
    black_threshold: int = 30,
    min_width: int = 40,
    min_height: int = 8,
    max_height: int = 40,
    min_aspect_ratio: float = 2.0,
) -> list[RedactionBar]:
    """
    Find black rectangles in the image that look like redaction bars.

    Strategy:
    - Convert to grayscale
    - Threshold to find very dark pixels
    - Find contours
    - Filter by size and aspect ratio (bars are wide and short)
    """
    img = cv2.imread(image_path)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # Threshold: anything darker than black_threshold becomes white (foreground)
    _, binary = cv2.threshold(gray, black_threshold, 255, cv2.THRESH_BINARY_INV)

    # Optional: clean up with morphological operations
    # This helps merge slightly disconnected bar fragments
    kernel = np.ones((3, 3), np.uint8)
    binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel, iterations=2)

    # Find contours
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    bars = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        aspect_ratio = w / max(h, 1)

        # Filter: must be wide enough, tall enough (but not too tall), and rectangular
        if (w >= min_width
            and min_height <= h <= max_height
            and aspect_ratio >= min_aspect_ratio):

            # Extra check: the region should be mostly black (>80% dark pixels)
            roi = gray[y:y+h, x:x+w]
            dark_ratio = np.sum(roi < black_threshold) / max(roi.size, 1)

            if dark_ratio > 0.8:
                bars.append(RedactionBar(x=x, y=y, width=w, height=h))

    # Sort by position (top to bottom, left to right)
    bars.sort(key=lambda b: (b.y, b.x))
    return bars


def ocr_visible_text(image_path: str, min_confidence: int = 60) -> list[TextBlock]:
    """
    Run Tesseract OCR to get visible text with bounding boxes.
    We use this to estimate the font size.
    """
    img = cv2.imread(image_path)
    data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)

    blocks = []
    n = len(data["text"])
    for i in range(n):
        text = data["text"][i].strip()
        conf = int(data["conf"][i])

        if text and conf >= min_confidence:
            blocks.append(TextBlock(
                text=text,
                x=data["left"][i],
                y=data["top"][i],
                width=data["width"][i],
                height=data["height"][i],
                confidence=conf,
            ))

    return blocks


def cluster_text_into_lines(
    text_blocks: list[TextBlock],
    line_tolerance: int = 10,
) -> list[list[TextBlock]]:
    """
    Group text blocks into lines by Y coordinate, sorted by X within each line.

    Blocks whose Y centers are within ``line_tolerance`` pixels of the first
    block in the cluster are placed on the same line.  Lines are returned in
    top-to-bottom order, and blocks within each line are sorted left-to-right.
    """
    if not text_blocks:
        return []

    # Sort all blocks by their Y center so we can sweep top-to-bottom
    sorted_blocks = sorted(text_blocks, key=lambda b: b.y + b.height / 2)

    lines: list[list[TextBlock]] = []
    current_line: list[TextBlock] = [sorted_blocks[0]]
    current_y = sorted_blocks[0].y + sorted_blocks[0].height / 2

    for block in sorted_blocks[1:]:
        block_center_y = block.y + block.height / 2
        if abs(block_center_y - current_y) <= line_tolerance:
            current_line.append(block)
        else:
            # Finish the current line and start a new one
            current_line.sort(key=lambda b: b.x)
            lines.append(current_line)
            current_line = [block]
            current_y = block_center_y

    # Don't forget the last line
    current_line.sort(key=lambda b: b.x)
    lines.append(current_line)

    return lines


def get_context_for_bars(
    bars: list[RedactionBar],
    text_blocks: list[TextBlock],
    proximity_px: int = 300,
) -> None:
    """
    For each redaction bar, find the nearest visible text before and after it
    on the same line (similar y coordinate).

    Text is first clustered into lines so that context words are always
    returned in correct left-to-right reading order, even when the OCR
    engine reports them out of order.
    """
    lines = cluster_text_into_lines(text_blocks)

    for bar in bars:
        bar_center_y = bar.y + bar.height / 2

        # Find the line this bar belongs to (best Y overlap)
        best_line: list[TextBlock] = []
        best_distance = float("inf")
        for line in lines:
            # Use the average Y center of the line for comparison
            line_center_y = sum(b.y + b.height / 2 for b in line) / len(line)
            distance = abs(line_center_y - bar_center_y)
            if distance < best_distance and distance < bar.height * 1.5:
                best_distance = distance
                best_line = line

        # Text before the bar (to its left, within proximity)
        before = [
            b for b in best_line
            if (b.x + b.width) <= bar.x and (bar.x - b.x) < proximity_px
        ]
        bar.context_before = " ".join(b.text for b in before[-5:])  # last 5 words

        # Text after the bar (to its right, within proximity)
        after = [
            b for b in best_line
            if b.x >= (bar.x + bar.width) and (b.x - bar.x) < proximity_px
        ]
        bar.context_after = " ".join(b.text for b in after[:5])  # first 5 words
