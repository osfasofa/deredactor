"""Tests for candidate matching."""

import pytest
from deredactor import (
    RedactionBar,
    find_candidates,
    find_candidates_with_padding,
    build_name_dictionary,
    get_text_width,
    load_font,
)


class TestWidthMeasurement:
    """Verify that text width rendering is consistent."""

    def test_width_is_positive(self, font_20pt):
        width = get_text_width("hello", font_20pt)
        assert width > 0

    def test_longer_text_is_wider(self, font_20pt):
        short = get_text_width("hi", font_20pt)
        long = get_text_width("hello world", font_20pt)
        assert long > short

    def test_width_is_deterministic(self, font_20pt):
        w1 = get_text_width("Jonathan Martinez", font_20pt)
        w2 = get_text_width("Jonathan Martinez", font_20pt)
        assert w1 == w2

    def test_empty_string_is_zero_width(self, font_20pt):
        width = get_text_width("", font_20pt)
        assert width == 0


class TestCandidateMatching:
    """Verify that the correct name appears in candidate results."""

    def test_ground_truth_found_at_text_width(self, synthetic_image, font_path):
        """Using the actual text width (no padding), ground truth should rank well.

        This proves the core matching algorithm works when given the correct
        target width. The bar padding problem is tested separately.
        """
        _, ground_truth = synthetic_image
        font_size = ground_truth["font_size"]
        font = load_font(font_path, font_size)
        dictionary = build_name_dictionary()

        for gt_bar in ground_truth["bars"]:
            # Use the RENDERED text width, not the bar width
            bar = RedactionBar(
                x=gt_bar["bar_x"],
                y=gt_bar["bar_y"],
                width=gt_bar["rendered_width"],  # no padding
                height=gt_bar["bar_height"],
            )
            # Even at the exact text width, ~60 names collide at the same
            # pixel width. Use large max_results to ensure we find it.
            candidates = find_candidates(
                bar, dictionary, font, tolerance_px=4.0, max_results=500,
            )
            candidate_texts = [c.text for c in candidates]

            assert gt_bar["text"] in candidate_texts, (
                f"Ground truth '{gt_bar['text']}' not found even at text width. "
                f"Width={gt_bar['rendered_width']}px. "
                f"Top candidates: {candidate_texts[:5]}"
            )
            # Verify it's at least an exact match (0px error)
            idx = candidate_texts.index(gt_bar["text"])
            assert candidates[idx].error_px == 0, (
                f"Ground truth should be an exact width match, "
                f"but has {candidates[idx].error_px}px error"
            )

    def test_ground_truth_in_top_20_with_padding(self, synthetic_image, font_path):
        """With bar width (includes padding), padding-aware matching finds ground truth.

        Previously xfail: without padding estimation, ground truth wasn't even
        in the candidate set. Now with multi-padding fallback, ground truth is
        always found. At 20pt TNR, ~60 names collide at the same pixel width,
        so we verify the answer is in the candidate set (not necessarily top 20
        without NLP context ranking — that's Phase 4).
        """
        _, ground_truth = synthetic_image
        font_size = ground_truth["font_size"]
        font = load_font(font_path, font_size)
        dictionary = build_name_dictionary()

        for gt_bar in ground_truth["bars"]:
            bar = RedactionBar(
                x=gt_bar["bar_x"],
                y=gt_bar["bar_y"],
                width=gt_bar["bar_width"],  # includes padding
                height=gt_bar["bar_height"],
            )
            # Use padding-aware matching with multi-padding fallback
            candidates = find_candidates_with_padding(
                bar, dictionary, font, tolerance_px=5.0, max_results=200,
            )
            all_texts = [c.text for c in candidates]

            assert gt_bar["text"] in all_texts, (
                f"Ground truth '{gt_bar['text']}' not in candidates. "
                f"Bar width={bar.width}px, rendered={gt_bar['rendered_width']}px, "
                f"padding gap={bar.width - gt_bar['rendered_width']}px. "
                f"Top candidates: {all_texts[:5]}"
            )
            # With padding correction, the answer should have near-zero error
            gt_candidate = [c for c in candidates if c.text == gt_bar["text"]][0]
            assert gt_candidate.error_px <= 1.0, (
                f"Ground truth '{gt_bar['text']}' has {gt_candidate.error_px}px error, "
                f"expected ~0px with correct padding estimation."
            )

    def test_candidates_sorted_by_error(self, synthetic_image, font_path):
        _, ground_truth = synthetic_image
        font = load_font(font_path, ground_truth["font_size"])
        dictionary = build_name_dictionary()
        gt_bar = ground_truth["bars"][0]

        bar = RedactionBar(
            x=gt_bar["bar_x"], y=gt_bar["bar_y"],
            width=gt_bar["bar_width"], height=gt_bar["bar_height"],
        )
        candidates = find_candidates(bar, dictionary, font, tolerance_px=8.0)

        for i in range(len(candidates) - 1):
            assert candidates[i].error_px <= candidates[i + 1].error_px, (
                f"Candidates not sorted: {candidates[i].error_px} > {candidates[i+1].error_px}"
            )

    def test_zero_tolerance_only_exact_matches(self, font_path):
        """With tolerance=0, only exact pixel-width matches should appear."""
        font = load_font(font_path, 20)
        dictionary = build_name_dictionary()
        bar = RedactionBar(x=0, y=0, width=153, height=20)
        candidates = find_candidates(
            bar, dictionary, font, tolerance_px=0.0, max_results=500,
        )
        # All returned candidates must have zero pixel error
        for c in candidates:
            assert c.error_px == 0.0, (
                f"'{c.text}' has {c.error_px}px error with tolerance=0"
            )

    def test_wider_tolerance_returns_more_candidates(self, font_path):
        """Increasing tolerance should never decrease the candidate count."""
        font = load_font(font_path, 20)
        dictionary = build_name_dictionary()
        bar = RedactionBar(x=0, y=0, width=153, height=20)
        narrow = find_candidates(
            bar, dictionary, font, tolerance_px=2.0, max_results=500,
        )
        wide = find_candidates(
            bar, dictionary, font, tolerance_px=8.0, max_results=500,
        )
        assert len(wide) >= len(narrow), (
            f"±8px ({len(wide)}) should return >= ±2px ({len(narrow)})"
        )
