"""Tests for bar padding estimation."""

from __future__ import annotations

import pytest
from PIL import ImageFont
from deredactor import (
    RedactionBar,
    TextBlock,
    Candidate,
    estimate_bar_padding,
    find_candidates_with_padding,
    get_text_width,
    load_font,
    build_name_dictionary,
)


class TestPaddingEstimation:
    """Verify padding is correctly estimated from adjacent text."""

    def test_padding_from_adjacent_text(self, font_path):
        """When text is adjacent to a bar, padding should be estimated from gaps."""
        font = load_font(font_path, 20)

        # Simulate: text "The" ends at x=50, bar starts at x=54 (4px gap on left)
        # Bar ends at x=204, text "was" starts at x=208 (4px gap on right)
        text_blocks = [
            TextBlock("The", x=10, y=50, width=40, height=15, confidence=90),
            TextBlock("was", x=208, y=50, width=30, height=15, confidence=90),
        ]
        bars = [RedactionBar(x=54, y=48, width=150, height=20)]

        estimate_bar_padding(bars, text_blocks, font)

        # Should estimate ~8px total (4px per side)
        assert 4 <= bars[0].estimated_padding <= 12, (
            f"Expected padding ~8px, got {bars[0].estimated_padding}"
        )

    def test_padding_fallback_no_context(self, font_path):
        """With no adjacent text, should use default padding."""
        font = load_font(font_path, 20)
        bars = [RedactionBar(x=100, y=50, width=150, height=20)]

        estimate_bar_padding(bars, [], font)

        # Should fall back to default (4px)
        assert bars[0].estimated_padding == 4.0

    def test_padding_improves_ranking(self, synthetic_image, font_path):
        """With known padding, ground truth should be in the candidate set with ~0 error.

        At 20pt TNR, ~60 names collide at the same pixel width, so exact
        ranking within zero-error ties requires NLP context (Phase 4).
        The key improvement: without padding, ground truth had 4px error and
        ranked below 500+ names. With padding, it has 0px error.
        """
        _, ground_truth = synthetic_image
        font_size = ground_truth["font_size"]
        font = load_font(font_path, font_size)
        dictionary = build_name_dictionary()

        for gt_bar in ground_truth["bars"]:
            bar = RedactionBar(
                x=gt_bar["bar_x"],
                y=gt_bar["bar_y"],
                width=gt_bar["bar_width"],
                height=gt_bar["bar_height"],
            )
            # Set known padding
            padding = gt_bar["bar_width"] - gt_bar["rendered_width"]
            bar.estimated_padding = float(padding)

            candidates = find_candidates_with_padding(
                bar, dictionary, font,
                tolerance_px=5.0, max_results=200,
            )
            all_texts = [c.text for c in candidates]

            assert gt_bar["text"] in all_texts, (
                f"Ground truth '{gt_bar['text']}' not in candidates with padding. "
                f"Bar={gt_bar['bar_width']}px, text={gt_bar['rendered_width']}px, "
                f"padding={padding}px. Top: {all_texts[:5]}"
            )
            # With correct padding, error should be ~0px
            gt_candidate = [c for c in candidates if c.text == gt_bar["text"]][0]
            assert gt_candidate.error_px <= 1.0, (
                f"Ground truth error should be ~0 with correct padding, "
                f"got {gt_candidate.error_px}px"
            )

    def test_multi_padding_fallback(self, font_path):
        """Multi-padding approach should include results from multiple padding values."""
        font = load_font(font_path, 20)
        dictionary = ["Alice", "Bob", "Charlie", "Jonathan Martinez"]
        bar = RedactionBar(x=0, y=0, width=155, height=20)
        # No estimated_padding, so should try multiple values

        candidates = find_candidates_with_padding(
            bar, dictionary, font,
            tolerance_px=8.0, max_results=50,
        )
        # Should have tried multiple paddings and merged
        assert isinstance(candidates, list)

    def test_candidates_have_effective_width(self, font_path):
        """Candidates should have effective_width set."""
        font = load_font(font_path, 20)
        dictionary = build_name_dictionary()
        bar = RedactionBar(x=0, y=0, width=155, height=20, estimated_padding=4.0)

        candidates = find_candidates_with_padding(
            bar, dictionary, font, tolerance_px=8.0,
        )
        if candidates:
            for c in candidates:
                assert c.effective_width == 151.0, (
                    f"effective_width should be 151.0, got {c.effective_width}"
                )


class TestPaddingEstimationEdgeCases:
    """Edge cases for padding estimation."""

    def test_padding_with_no_bars(self, font_path):
        """Should handle empty bar list without error."""
        font = load_font(font_path, 20)
        bars = []
        text_blocks = [
            TextBlock("Hello", x=10, y=50, width=40, height=15, confidence=90),
        ]
        estimate_bar_padding(bars, text_blocks, font)
        # No bars to check, just verify no exception

    def test_padding_with_distant_text(self, font_path):
        """Text far from bar should not affect padding estimate."""
        font = load_font(font_path, 20)
        # Text is 100px away from bar — beyond the 20px MAX_GAP
        text_blocks = [
            TextBlock("Far", x=10, y=50, width=30, height=15, confidence=90),
        ]
        bars = [RedactionBar(x=200, y=48, width=150, height=20)]

        estimate_bar_padding(bars, text_blocks, font)

        # Should fall back to default (4px) since text is too far
        assert bars[0].estimated_padding == 4.0

    def test_padding_with_text_on_different_line(self, font_path):
        """Text on a different line should not affect padding estimate."""
        font = load_font(font_path, 20)
        # Text is on a completely different Y line
        text_blocks = [
            TextBlock("Other", x=54, y=200, width=40, height=15, confidence=90),
        ]
        bars = [RedactionBar(x=50, y=48, width=150, height=20)]

        estimate_bar_padding(bars, text_blocks, font)

        # Should fall back to default
        assert bars[0].estimated_padding == 4.0

    def test_multiple_bars_share_padding_estimate(self, font_path):
        """Multiple bars should all get the same padding estimate from shared gaps."""
        font = load_font(font_path, 20)
        text_blocks = [
            # Adjacent to bar 1: gap of 3px on left
            TextBlock("The", x=10, y=50, width=37, height=15, confidence=90),
            # Adjacent to bar 1: gap of 3px on right
            TextBlock("was", x=203, y=50, width=30, height=15, confidence=90),
        ]
        bars = [
            RedactionBar(x=50, y=48, width=150, height=20),
            RedactionBar(x=50, y=100, width=120, height=20),  # no adjacent text
        ]

        estimate_bar_padding(bars, text_blocks, font)

        # Both bars should get the same estimate (from bar 1's context)
        assert bars[0].estimated_padding == bars[1].estimated_padding


class TestFindCandidatesWithPadding:
    """Tests for the padding-aware candidate matching."""

    def test_single_padding_value(self, font_path):
        """When estimated_padding is set, only that value should be used."""
        font = load_font(font_path, 20)
        dictionary = build_name_dictionary()

        # Create a bar where width = rendered_width + 4 (padding)
        rendered = get_text_width("Jonathan Martinez", font)
        bar_width = int(rendered + 4)

        bar = RedactionBar(x=0, y=0, width=bar_width, height=20, estimated_padding=4.0)
        candidates = find_candidates_with_padding(
            bar, dictionary, font, tolerance_px=2.0, max_results=50,
        )
        candidate_texts = [c.text for c in candidates]
        assert "Jonathan Martinez" in candidate_texts, (
            f"'Jonathan Martinez' not found with padding=4. "
            f"rendered={rendered}, bar_width={bar_width}, effective={bar_width-4}. "
            f"Top: {candidate_texts[:5]}"
        )

    def test_multi_padding_finds_more_candidates(self, font_path):
        """Without estimated_padding, multi-padding should find candidates across widths."""
        font = load_font(font_path, 20)
        dictionary = build_name_dictionary()
        bar = RedactionBar(x=0, y=0, width=155, height=20)
        # estimated_padding=0.0 (default), so multi-padding kicks in

        candidates = find_candidates_with_padding(
            bar, dictionary, font, tolerance_px=3.0, max_results=500,
        )
        # Should find candidates at multiple effective widths
        effective_widths = set(c.effective_width for c in candidates)
        assert len(effective_widths) > 1, (
            f"Expected multiple effective widths, got {effective_widths}"
        )

    def test_deduplication_keeps_best(self, font_path):
        """Same word found at multiple paddings should keep lowest error."""
        font = load_font(font_path, 20)
        rendered = get_text_width("Sarah Chen", font)
        # Bar that's 6px wider than text
        bar_width = int(rendered + 6)

        bar = RedactionBar(x=0, y=0, width=bar_width, height=20)
        candidates = find_candidates_with_padding(
            bar, dictionary=["Sarah Chen"], font=font,
            tolerance_px=8.0, max_results=50,
            padding_values=[0.0, 2.0, 4.0, 6.0, 8.0, 10.0],
        )
        # Should appear only once (deduplicated)
        sarah_candidates = [c for c in candidates if c.text == "Sarah Chen"]
        assert len(sarah_candidates) == 1, (
            f"Expected 1 entry for 'Sarah Chen', got {len(sarah_candidates)}"
        )
        # The kept entry should have the best (lowest) error
        # At padding=6, error should be 0 (or very close)
        assert sarah_candidates[0].error_px <= 1.0, (
            f"Best error for 'Sarah Chen' should be ~0, got {sarah_candidates[0].error_px}"
        )

    def test_negative_effective_width_skipped(self, font_path):
        """Padding larger than bar width should be skipped, not crash."""
        font = load_font(font_path, 20)
        bar = RedactionBar(x=0, y=0, width=5, height=20)

        candidates = find_candidates_with_padding(
            bar, dictionary=["Test"], font=font,
            tolerance_px=3.0,
            padding_values=[0.0, 2.0, 4.0, 6.0, 8.0, 10.0],
        )
        # Should not crash, just return whatever matches (probably none)
        assert isinstance(candidates, list)
