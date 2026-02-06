from __future__ import annotations

from dataclasses import dataclass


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
