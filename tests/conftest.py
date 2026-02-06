"""Shared test fixtures for deredactor tests."""

from __future__ import annotations

import json
import pytest
from pathlib import Path
from typing import Optional
from PIL import Image, ImageDraw, ImageFont

FIXTURES_DIR = Path(__file__).parent / "fixtures"
SYNTHETIC_DIR = FIXTURES_DIR / "synthetic"
REAL_DIR = FIXTURES_DIR / "real"

# macOS and Linux font search paths
FONT_CANDIDATES = [
    # macOS
    "/Library/Fonts/Times New Roman.ttf",
    "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
    "/Library/Fonts/Arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    # Linux
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def find_system_font() -> Optional[str]:
    """Find a usable TTF font on this system."""
    for fp in FONT_CANDIDATES:
        if Path(fp).exists():
            return fp
    return None


@pytest.fixture
def font_path():
    """Provide a usable TTF font path, skip if none found."""
    path = find_system_font()
    if path is None:
        pytest.skip("No suitable TTF font found on this system")
    return path


@pytest.fixture
def font_20pt(font_path):
    """Provide a loaded 20pt font."""
    return ImageFont.truetype(font_path, size=20)


def generate_test_image(
    output_path: Path,
    font_path: str,
    font_size: int = 20,
    redactions: list[tuple[str, str, str]] = None,
    bar_padding_x: int = 2,
    bar_padding_y: int = 2,
    image_width: int = 800,
    image_height: int = 400,
) -> dict:
    """
    Generate a synthetic test image with known redactions.

    Args:
        output_path: Where to save the PNG.
        font_path: Path to TTF font file.
        font_size: Font size in pixels.
        redactions: List of (prefix, redacted_text, suffix) tuples.
            Lines with redacted_text=None are plain text.
        bar_padding_x: Horizontal padding per side on redaction bars.
        bar_padding_y: Vertical padding per side on redaction bars.

    Returns:
        Ground truth dict with keys:
            font_path, font_size, bar_padding_x, bars (list of dicts with
            text, x, y, rendered_width, bar_width, bar_x, bar_y, bar_height)
    """
    if redactions is None:
        redactions = [
            ("The defendant, ", "Jonathan Martinez", ", was seen"),
            ("entering at 4:30 PM. The witness, ", "Sarah Chen", ", confirmed"),
            ("that the individual was carrying a large envelope.", None, None),
        ]

    font = ImageFont.truetype(font_path, size=font_size)
    img = Image.new("RGB", (image_width, image_height), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    margin = 50
    line_spacing = 8
    y = margin
    ground_truth_bars = []

    for prefix, redacted_text, suffix in redactions:
        x = margin
        draw.text((x, y), prefix, fill=(0, 0, 0), font=font)
        prefix_bbox = font.getbbox(prefix)
        prefix_width = prefix_bbox[2] - prefix_bbox[0]
        x += prefix_width

        if redacted_text:
            # Gap between prefix text and bar so morphological closing
            # doesn't merge them into one blob during contour detection
            x += 4

            name_bbox = font.getbbox(redacted_text)
            name_width = name_bbox[2] - name_bbox[0]
            name_height = name_bbox[3] - name_bbox[1]

            bar_x = x - bar_padding_x
            bar_y = y - bar_padding_y
            bar_w = name_width + 2 * bar_padding_x
            bar_h = name_height + 2 * bar_padding_y + 4  # +4 for descenders

            draw.rectangle(
                [bar_x, bar_y, bar_x + bar_w, bar_y + bar_h],
                fill=(0, 0, 0),
            )

            ground_truth_bars.append({
                "text": redacted_text,
                "text_x": x,
                "text_y": y,
                "rendered_width": name_width,
                "bar_x": bar_x,
                "bar_y": bar_y,
                "bar_width": bar_w,
                "bar_height": bar_h,
            })

            # Advance past the entire bar + gap so suffix doesn't overlap
            x = bar_x + bar_w + 4
            if suffix:
                draw.text((x, y), suffix, fill=(0, 0, 0), font=font)

        y += font_size + line_spacing

    img.save(str(output_path))

    ground_truth = {
        "font_path": font_path,
        "font_size": font_size,
        "bar_padding_x": bar_padding_x,
        "bar_padding_y": bar_padding_y,
        "bars": ground_truth_bars,
    }
    return ground_truth


@pytest.fixture
def synthetic_image(font_path, tmp_path):
    """Generate the default synthetic test image. Returns (image_path, ground_truth)."""
    image_path = tmp_path / "test_redacted.png"
    ground_truth = generate_test_image(image_path, font_path)
    return str(image_path), ground_truth


@pytest.fixture
def blank_image(tmp_path):
    """A blank white image with no bars."""
    path = tmp_path / "blank.png"
    img = Image.new("RGB", (400, 200), (255, 255, 255))
    img.save(str(path))
    return str(path)


@pytest.fixture
def single_bar_image(font_path, tmp_path):
    """Image with exactly one redaction bar."""
    image_path = tmp_path / "single_bar.png"
    ground_truth = generate_test_image(
        image_path,
        font_path,
        redactions=[
            ("Name: ", "Alice Johnson", " was present."),
            ("No redactions on this line.", None, None),
        ],
    )
    return str(image_path), ground_truth


def load_real_fixtures() -> list[tuple[str, dict]]:
    """
    Load real-world test images and their ground truth from tests/fixtures/real/.

    Each image should have a companion .json file with the same stem containing
    ground truth data in the format:
        {
            "font": "Times New Roman",
            "font_size": 12,
            "bars": [
                {"text": "John Doe", "bar_index": 0},
                ...
            ]
        }
    """
    fixtures = []
    if not REAL_DIR.exists():
        return fixtures

    for json_path in sorted(REAL_DIR.glob("*.json")):
        image_stem = json_path.stem
        # Find matching image (png, jpg, tiff)
        for ext in [".png", ".jpg", ".jpeg", ".tiff", ".tif"]:
            image_path = REAL_DIR / f"{image_stem}{ext}"
            if image_path.exists():
                with open(json_path) as f:
                    ground_truth = json.load(f)
                fixtures.append((str(image_path), ground_truth))
                break

    return fixtures
