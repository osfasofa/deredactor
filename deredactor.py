"""
Deredactor Phase 1 — Image-based redaction reversal via width matching.

Pipeline:
  1. Load rasterized image
  2. Detect black redaction bars (threshold + contour detection)
  3. OCR visible text to estimate font size from character heights
  4. Brute-force a name dictionary — render each name in the detected font+size,
     compare rendered width to bar width, rank by closeness
"""

import cv2
import numpy as np
from PIL import Image, ImageFont, ImageDraw
import pytesseract
import os
import sys
import bisect
import csv
import io
import zipfile
import urllib.request
from collections import defaultdict
from dataclasses import dataclass, field

DICT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "dictionaries")


# ═══════════════════════════════════════════════════════════
# Data Models
# ═══════════════════════════════════════════════════════════

@dataclass
class RedactionBar:
    """A detected black rectangle in the image."""
    x: int
    y: int
    width: int
    height: int
    context_before: str = ""
    context_after: str = ""
    estimated_padding: float = 0.0  # total horizontal padding (both sides)

    def __repr__(self):
        return f"Bar(x={self.x}, y={self.y}, w={self.width}, h={self.height})"


@dataclass
class Candidate:
    """A dictionary word that might fit behind a redaction bar."""
    text: str
    rendered_width: float
    bar_width: int
    error_px: float  # absolute difference in pixels
    error_pct: float  # percentage error
    effective_width: float = 0.0  # bar_width - estimated_padding

    def __repr__(self):
        return f'"{self.text}" (rendered={self.rendered_width:.1f}px, bar={self.bar_width}px, err={self.error_px:.1f}px / {self.error_pct:.1f}%)'


@dataclass
class TextBlock:
    """A block of visible text detected by OCR."""
    text: str
    x: int
    y: int
    width: int
    height: int
    confidence: float


# ═══════════════════════════════════════════════════════════
# Stage 1: Detect Redaction Bars
# ═══════════════════════════════════════════════════════════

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


# ═══════════════════════════════════════════════════════════
# Stage 2: OCR Visible Text + Estimate Font Size
# ═══════════════════════════════════════════════════════════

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


# ═══════════════════════════════════════════════════════════
# Stage 3: Candidate Matching
# ═══════════════════════════════════════════════════════════

def load_font(font_path: str, size_px: float) -> ImageFont.FreeTypeFont:
    """Load a TTF font at the given pixel size."""
    return ImageFont.truetype(font_path, size=int(round(size_px)))


def get_text_width(text: str, font: ImageFont.FreeTypeFont) -> float:
    """Get the rendered pixel width of text in the given font."""
    bbox = font.getbbox(text)
    return bbox[2] - bbox[0]


def find_candidates(
    bar: RedactionBar,
    dictionary: list[str],
    font: ImageFont.FreeTypeFont,
    tolerance_px: float = 5.0,
    max_results: int = 20,
) -> list[Candidate]:
    """
    Brute-force: render each dictionary word and compare width to the bar.
    Return candidates sorted by closeness of fit.
    """
    candidates = []

    for word in dictionary:
        rendered_width = get_text_width(word, font)
        error = abs(rendered_width - bar.width)

        if error <= tolerance_px:
            candidates.append(Candidate(
                text=word,
                rendered_width=rendered_width,
                bar_width=bar.width,
                error_px=error,
                error_pct=(error / bar.width) * 100,
            ))

    # Sort by error (closest match first)
    candidates.sort(key=lambda c: c.error_px)
    return candidates[:max_results]


def find_candidates_with_padding(
    bar: RedactionBar,
    dictionary: list[str],
    font: ImageFont.FreeTypeFont,
    tolerance_px: float = 5.0,
    max_results: int = 20,
    padding_values: list[float] = None,
) -> list[Candidate]:
    """
    Find candidates using padding-aware matching.

    If bar.estimated_padding > 0, uses that single padding value.
    Otherwise, tries multiple padding values and merges results,
    keeping the best match for each word.

    Args:
        bar: The redaction bar to match against.
        dictionary: List of candidate words/phrases.
        font: Font to render candidates with.
        tolerance_px: Maximum allowed pixel error.
        max_results: Maximum number of candidates to return.
        padding_values: Override padding values to try. Default: [0, 2, 4, 6, 8, 10]
    """
    if padding_values is None:
        padding_values = [0.0, 2.0, 4.0, 6.0, 8.0, 10.0]

    # Determine which padding values to use
    if bar.estimated_padding > 0:
        paddings_to_try = [bar.estimated_padding]
    else:
        paddings_to_try = padding_values

    # Pre-compute rendered widths once (the expensive part)
    word_widths = [(word, get_text_width(word, font)) for word in dictionary]

    # best_candidates: word -> Candidate with lowest error
    best_candidates: dict[str, Candidate] = {}

    for padding in paddings_to_try:
        effective_width = bar.width - padding
        if effective_width <= 0:
            continue

        for word, rendered_width in word_widths:
            error = abs(rendered_width - effective_width)

            if error <= tolerance_px:
                candidate = Candidate(
                    text=word,
                    rendered_width=rendered_width,
                    bar_width=bar.width,
                    error_px=error,
                    error_pct=(error / max(effective_width, 1)) * 100,
                    effective_width=effective_width,
                )

                # Keep the best (lowest error) match for each word
                if word not in best_candidates or error < best_candidates[word].error_px:
                    best_candidates[word] = candidate

    # Sort by error (closest match first)
    result = sorted(best_candidates.values(), key=lambda c: c.error_px)
    return result[:max_results]


# ═══════════════════════════════════════════════════════════
# Dictionary
# ═══════════════════════════════════════════════════════════

def build_name_dictionary() -> list[str]:
    """
    Build a dictionary of names to test against.
    In a real app, this would load from census data, custom lists, etc.
    For now, a hardcoded sample to prove the concept works.
    """
    first_names = [
        "James", "John", "Robert", "Michael", "David", "William", "Richard",
        "Joseph", "Thomas", "Charles", "Christopher", "Daniel", "Matthew",
        "Anthony", "Mark", "Donald", "Steven", "Andrew", "Paul", "Joshua",
        "Mary", "Patricia", "Jennifer", "Linda", "Barbara", "Elizabeth",
        "Susan", "Jessica", "Sarah", "Karen", "Lisa", "Nancy", "Betty",
        "Margaret", "Sandra", "Ashley", "Dorothy", "Kimberly", "Emily",
        "Donna", "Michelle", "Carol", "Amanda", "Melissa", "Deborah",
        "Jonathan", "Benjamin", "Samuel", "Alexander", "Nicholas", "Tyler",
        "Nathan", "Peter", "George", "Edward", "Brian", "Jason", "Ryan",
        "Jacob", "Gary", "Timothy", "Jose", "Larry", "Jeffrey", "Frank",
        "Scott", "Eric", "Stephen", "Raymond", "Gregory", "Kevin", "Patrick",
    ]

    last_names = [
        "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia",
        "Miller", "Davis", "Rodriguez", "Martinez", "Hernandez", "Lopez",
        "Gonzalez", "Wilson", "Anderson", "Thomas", "Taylor", "Moore",
        "Jackson", "Martin", "Lee", "Perez", "Thompson", "White",
        "Harris", "Sanchez", "Clark", "Ramirez", "Lewis", "Robinson",
        "Walker", "Young", "Allen", "King", "Wright", "Scott", "Torres",
        "Nguyen", "Hill", "Flores", "Green", "Adams", "Nelson", "Baker",
        "Hall", "Rivera", "Campbell", "Mitchell", "Carter", "Roberts",
        "Chen", "Wang", "Li", "Zhang", "Liu", "Kim", "Park", "Choi",
        "Patel", "Shah", "Singh", "Kumar", "Das", "Ali", "Khan",
    ]

    # Generate "First Last" combinations
    full_names = []
    for first in first_names:
        for last in last_names:
            full_names.append(f"{first} {last}")

    # Also include individual names for single-word redactions
    all_entries = first_names + last_names + full_names
    print(f"  Dictionary size: {len(all_entries):,} entries "
          f"({len(first_names)} first × {len(last_names)} last = {len(full_names):,} full names)")

    return all_entries


# ═══════════════════════════════════════════════════════════
# Dictionary Downloaders & Loaders
# ═══════════════════════════════════════════════════════════

def download_census_surnames(output_path: str = None) -> list:
    """
    Download US Census 2010 surnames and return sorted list.

    The Census zip contains a CSV (Names_2010Census.csv) with columns:
        name, rank, count, prop100k, cum_prop100k, pctwhite, pctblack, ...
    Names are stored UPPERCASE; we title-case them for display.
    """
    if output_path is None:
        output_path = os.path.join(DICT_DIR, "surnames.txt")

    url = "https://www2.census.gov/topics/genealogy/2010surnames/names.zip"

    try:
        print(f"  Downloading Census surnames from {url} ...")
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (deredactor research tool)",
        })
        response = urllib.request.urlopen(req, timeout=60)
        zip_data = response.read()
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError(f"Failed to download Census surnames: {e}") from e

    names = []
    with zipfile.ZipFile(io.BytesIO(zip_data)) as zf:
        # Find the CSV file inside the zip
        csv_names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
        if not csv_names:
            raise RuntimeError(f"No CSV file found in Census zip. Contents: {zf.namelist()}")

        with zf.open(csv_names[0]) as csv_file:
            # The Census CSV uses latin-1 encoding for some entries
            text_wrapper = io.TextIOWrapper(csv_file, encoding="latin-1")
            reader = csv.reader(text_wrapper)
            header = next(reader)  # skip header row

            for row in reader:
                if row and row[0].strip():
                    # Column 0 is the name (UPPERCASE) -- title-case it
                    name = row[0].strip().title()
                    names.append(name)

    names.sort()

    # Write to file
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        for name in names:
            f.write(name + "\n")

    return names


def download_ssa_firstnames(output_path: str = None) -> list:
    """
    Download SSA baby names and return deduplicated sorted list.

    The SSA zip contains files named yobXXXX.txt (one per year).
    Each file has lines: name,sex,count (e.g. "Mary,F,7065").
    We aggregate across all years and deduplicate.
    """
    if output_path is None:
        output_path = os.path.join(DICT_DIR, "firstnames.txt")

    urls = [
        "https://www.ssa.gov/oact/babynames/names.zip",
        "https://github.com/hadley/data-baby-names/raw/master/baby-names.csv",
    ]

    zip_data = None
    csv_fallback = None

    for url in urls:
        try:
            print(f"  Downloading SSA first names from {url} ...")
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                              "AppleWebKit/537.36 (KHTML, like Gecko) "
                              "Chrome/120.0.0.0 Safari/537.36",
                "Accept": "*/*",
            })
            response = urllib.request.urlopen(req, timeout=60)
            data = response.read()
            if url.endswith(".csv"):
                csv_fallback = data
            else:
                zip_data = data
            break
        except (urllib.error.URLError, OSError) as e:
            print(f"  Warning: Failed to download from {url}: {e}")
            continue

    if zip_data is None and csv_fallback is None:
        raise RuntimeError("Failed to download SSA first names from all URLs")

    seen = set()

    if zip_data is not None:
        with zipfile.ZipFile(io.BytesIO(zip_data)) as zf:
            for filename in zf.namelist():
                if not filename.lower().startswith("yob") or not filename.lower().endswith(".txt"):
                    continue
                with zf.open(filename) as data_file:
                    text_wrapper = io.TextIOWrapper(data_file, encoding="utf-8")
                    for line in text_wrapper:
                        line = line.strip()
                        if not line:
                            continue
                        parts = line.split(",")
                        if len(parts) >= 3:
                            name = parts[0].strip().title()
                            if name:
                                seen.add(name)
    elif csv_fallback is not None:
        # CSV fallback format: year,name,percent,sex
        text = csv_fallback.decode("utf-8")
        for line in text.splitlines()[1:]:  # skip header
            parts = line.split(",")
            if len(parts) >= 2:
                name = parts[1].strip().strip('"').title()
                if name and name.isalpha():
                    seen.add(name)

    names = sorted(seen)

    # Write to file
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        for name in names:
            f.write(name + "\n")

    return names


def load_dictionary() -> tuple:
    """
    Load first names and last names from disk. Auto-download if missing.
    Falls back to the hardcoded dictionary from build_name_dictionary() if
    downloads fail.

    Returns:
        (first_names, last_names) -- two separate lists
    """
    firstnames_path = os.path.join(DICT_DIR, "firstnames.txt")
    surnames_path = os.path.join(DICT_DIR, "surnames.txt")

    # Auto-download if files don't exist
    if not os.path.exists(firstnames_path):
        os.makedirs(DICT_DIR, exist_ok=True)
        try:
            download_ssa_firstnames(output_path=firstnames_path)
        except RuntimeError as e:
            print(f"  Warning: {e}. Using hardcoded dictionary.")

    if not os.path.exists(surnames_path):
        os.makedirs(DICT_DIR, exist_ok=True)
        try:
            download_census_surnames(output_path=surnames_path)
        except RuntimeError as e:
            print(f"  Warning: {e}. Using hardcoded dictionary.")

    # Read from files if they exist
    first_names = []
    last_names = []

    if os.path.exists(firstnames_path):
        with open(firstnames_path, "r", encoding="utf-8") as f:
            first_names = [line.strip() for line in f if line.strip()]

    if os.path.exists(surnames_path):
        with open(surnames_path, "r", encoding="utf-8") as f:
            last_names = [line.strip() for line in f if line.strip()]

    # Fall back to hardcoded dictionary if download failed
    if not first_names or not last_names:
        all_entries = build_name_dictionary()
        # Extract individual names (not full names) from the hardcoded dict
        if not first_names:
            first_names = [n for n in all_entries if " " not in n and n[0].isupper()][:72]
        if not last_names:
            last_names = [n for n in all_entries if " " not in n and n[0].isupper()][72:137]

    return first_names, last_names


# ═══════════════════════════════════════════════════════════
# Smart Full-Name Matcher (Algebraic Approach)
# ═══════════════════════════════════════════════════════════

def find_fullname_candidates(
    bar_width: int,
    first_names: list,
    last_names: list,
    font: ImageFont.FreeTypeFont,
    padding: float = 0.0,
    tolerance_px: float = 5.0,
    max_results: int = 20,
) -> list:
    """
    Find full-name candidates using algebraic width matching.

    Instead of rendering all F*L combinations (potentially billions), we:
    1. Pre-compute width of each first name: O(F)
    2. Pre-compute width of each last name and sort by width: O(L log L)
    3. For each first name, binary search for last names that complete
       the target width: O(F log L)

    Target = bar_width - (2 * padding)
    For each first_name with width fw:
        needed_last_width = target - fw - space_width
        Binary search last_widths for entries within +/- tolerance of needed_last_width
    """
    target = bar_width - (2 * padding)

    # Width of a space character in this font
    space_width = get_text_width(" ", font)

    # Step 1: Pre-compute first name widths
    first_widths = []
    for name in first_names:
        w = get_text_width(name, font)
        first_widths.append((name, w))

    # Step 2: Pre-compute last name widths and sort by width
    last_widths = []
    for name in last_names:
        w = get_text_width(name, font)
        last_widths.append((name, w))
    last_widths.sort(key=lambda x: x[1])

    # Extract just the widths for binary search
    last_width_values = [lw[1] for lw in last_widths]

    # Step 3: For each first name, binary search for matching last names
    candidates = []
    for first_name, fw in first_widths:
        # The last name needs to fill: target - first_width - space_width
        needed = target - fw - space_width

        if needed <= 0:
            continue

        # Binary search for the range [needed - tolerance, needed + tolerance]
        lo = bisect.bisect_left(last_width_values, needed - tolerance_px)
        hi = bisect.bisect_right(last_width_values, needed + tolerance_px)

        for idx in range(lo, hi):
            last_name, _ = last_widths[idx]
            full_name = f"{first_name} {last_name}"

            # Render the actual full name to get the true width
            # (accounts for kerning between the space and adjacent characters)
            rendered_width = get_text_width(full_name, font)
            error = abs(rendered_width - target)

            if error <= tolerance_px:
                candidates.append(Candidate(
                    text=full_name,
                    rendered_width=rendered_width,
                    bar_width=bar_width,
                    error_px=error,
                    error_pct=(error / bar_width) * 100 if bar_width > 0 else 0.0,
                ))

    # Sort by error (closest match first)
    candidates.sort(key=lambda c: c.error_px)
    return candidates[:max_results]


def find_all_candidates(
    bar: RedactionBar,
    first_names: list,
    last_names: list,
    font: ImageFont.FreeTypeFont,
    padding: float = 0.0,
    tolerance_px: float = 5.0,
    max_results: int = 20,
) -> list:
    """
    Find candidates for a bar -- both single names and full names.

    Combines:
    1. Single first names matching bar width
    2. Single last names matching bar width
    3. Full "First Last" names via algebraic matching

    Deduplicates and sorts by error.
    """
    target_width = bar.width - (2 * padding)

    seen = set()
    all_candidates = []

    # 1. Single first names
    for name in first_names:
        rendered_width = get_text_width(name, font)
        error = abs(rendered_width - target_width)
        if error <= tolerance_px and name not in seen:
            seen.add(name)
            all_candidates.append(Candidate(
                text=name,
                rendered_width=rendered_width,
                bar_width=bar.width,
                error_px=error,
                error_pct=(error / bar.width) * 100 if bar.width > 0 else 0.0,
            ))

    # 2. Single last names
    for name in last_names:
        rendered_width = get_text_width(name, font)
        error = abs(rendered_width - target_width)
        if error <= tolerance_px and name not in seen:
            seen.add(name)
            all_candidates.append(Candidate(
                text=name,
                rendered_width=rendered_width,
                bar_width=bar.width,
                error_px=error,
                error_pct=(error / bar.width) * 100 if bar.width > 0 else 0.0,
            ))

    # 3. Full names via algebraic matching
    full_candidates = find_fullname_candidates(
        bar_width=bar.width,
        first_names=first_names,
        last_names=last_names,
        font=font,
        padding=padding,
        tolerance_px=tolerance_px,
        max_results=max_results * 2,  # get extra so we still have enough after dedup
    )
    for c in full_candidates:
        if c.text not in seen:
            seen.add(c.text)
            all_candidates.append(c)

    # Sort by error (closest match first)
    all_candidates.sort(key=lambda c: c.error_px)
    return all_candidates[:max_results]


# ═══════════════════════════════════════════════════════════
# Visualization
# ═══════════════════════════════════════════════════════════

def create_annotated_image(
    image_path: str,
    bars: list[RedactionBar],
    results: dict[int, list[Candidate]],
    output_path: str,
) -> None:
    """
    Create an annotated version of the image showing detected bars
    and top candidates.
    """
    img = cv2.imread(image_path)

    for i, bar in enumerate(bars):
        # Draw green rectangle around detected bar
        cv2.rectangle(
            img,
            (bar.x - 2, bar.y - 2),
            (bar.x + bar.width + 2, bar.y + bar.height + 2),
            (0, 255, 0), 2
        )

        # Label with bar number
        cv2.putText(
            img, f"#{i+1}",
            (bar.x, bar.y - 8),
            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1
        )

        # Show top candidate below the bar
        if i in results and results[i]:
            top = results[i][0]
            cv2.putText(
                img, f'"{top.text}" ({top.error_px:.1f}px err)',
                (bar.x, bar.y + bar.height + 18),
                cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 255), 1
            )

    cv2.imwrite(output_path, img)


# ═══════════════════════════════════════════════════════════
# Main Pipeline
# ═══════════════════════════════════════════════════════════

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


# ═══════════════════════════════════════════════════════════
if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "download-dicts":
        print("Downloading dictionaries...")
        os.makedirs(DICT_DIR, exist_ok=True)
        surnames = download_census_surnames()
        print(f"  Downloaded {len(surnames):,} surnames")
        firstnames = download_ssa_firstnames()
        print(f"  Downloaded {len(firstnames):,} first names")
        print("Done!")
        sys.exit(0)

    image = sys.argv[1] if len(sys.argv) > 1 else "/home/claude/test_redacted_doc.png"
    font = sys.argv[2] if len(sys.argv) > 2 else None
    run(image, font_path=font, tolerance_px=6.0)
