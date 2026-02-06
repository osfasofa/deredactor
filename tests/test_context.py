"""Tests for context extraction and line clustering."""

from __future__ import annotations

import pytest
from deredactor import (
    TextBlock,
    RedactionBar,
    cluster_text_into_lines,
    get_context_for_bars,
)


class TestLineClustering:
    """Verify text blocks are grouped into lines correctly."""

    def test_single_line(self):
        """All blocks at same Y should form one line."""
        blocks = [
            TextBlock("world", x=100, y=50, width=40, height=15, confidence=90),
            TextBlock("hello", x=10, y=50, width=40, height=15, confidence=90),
        ]
        lines = cluster_text_into_lines(blocks)
        assert len(lines) == 1
        assert [b.text for b in lines[0]] == ["hello", "world"]

    def test_multiple_lines(self):
        """Blocks at different Y should form separate lines."""
        blocks = [
            TextBlock("line2", x=10, y=80, width=40, height=15, confidence=90),
            TextBlock("line1", x=10, y=30, width=40, height=15, confidence=90),
        ]
        lines = cluster_text_into_lines(blocks)
        assert len(lines) == 2
        assert lines[0][0].text == "line1"  # top line first
        assert lines[1][0].text == "line2"

    def test_within_tolerance_groups_together(self):
        """Blocks with Y within tolerance should be on the same line."""
        blocks = [
            TextBlock("a", x=10, y=50, width=20, height=15, confidence=90),
            TextBlock("b", x=50, y=55, width=20, height=15, confidence=90),  # 5px off
        ]
        lines = cluster_text_into_lines(blocks, line_tolerance=10)
        assert len(lines) == 1

    def test_beyond_tolerance_separates(self):
        """Blocks with Y beyond tolerance should be on different lines."""
        blocks = [
            TextBlock("a", x=10, y=50, width=20, height=15, confidence=90),
            TextBlock("b", x=50, y=80, width=20, height=15, confidence=90),  # 30px off
        ]
        lines = cluster_text_into_lines(blocks, line_tolerance=10)
        assert len(lines) == 2

    def test_empty_input(self):
        lines = cluster_text_into_lines([])
        assert lines == []

    def test_x_sorted_within_line(self):
        """Within a line, blocks should be sorted left to right."""
        blocks = [
            TextBlock("c", x=200, y=50, width=20, height=15, confidence=90),
            TextBlock("a", x=10, y=50, width=20, height=15, confidence=90),
            TextBlock("b", x=100, y=52, width=20, height=15, confidence=90),
        ]
        lines = cluster_text_into_lines(blocks)
        assert [b.text for b in lines[0]] == ["a", "b", "c"]


class TestContextExtraction:
    """Verify context is extracted in correct reading order."""

    def test_context_correct_reading_order(self):
        """Words before and after the bar should be in left-to-right order."""
        text_blocks = [
            TextBlock("The", x=10, y=50, width=30, height=15, confidence=90),
            TextBlock("defendant,", x=45, y=50, width=70, height=15, confidence=90),
            TextBlock("was", x=250, y=50, width=30, height=15, confidence=90),
            TextBlock("seen", x=285, y=50, width=35, height=15, confidence=90),
        ]
        bars = [RedactionBar(x=120, y=48, width=120, height=20)]
        get_context_for_bars(bars, text_blocks)
        assert bars[0].context_before == "The defendant,"
        assert bars[0].context_after == "was seen"

    def test_context_ignores_other_lines(self):
        """Context should only come from the same line as the bar."""
        text_blocks = [
            TextBlock("same_line", x=10, y=50, width=60, height=15, confidence=90),
            TextBlock("other_line", x=10, y=150, width=70, height=15, confidence=90),
        ]
        bars = [RedactionBar(x=100, y=48, width=80, height=20)]
        get_context_for_bars(bars, text_blocks)
        assert "same_line" in bars[0].context_before
        assert "other_line" not in bars[0].context_before
        assert "other_line" not in bars[0].context_after

    def test_context_with_no_text(self):
        """No crash when there are no text blocks."""
        bars = [RedactionBar(x=100, y=50, width=80, height=20)]
        get_context_for_bars(bars, [])
        assert bars[0].context_before == ""
        assert bars[0].context_after == ""
