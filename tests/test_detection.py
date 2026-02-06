"""Tests for redaction bar detection."""

from deredactor import detect_redaction_bars


class TestBarDetection:
    """Verify that black bars are correctly identified in images."""

    def test_detects_correct_number_of_bars(self, synthetic_image):
        image_path, ground_truth = synthetic_image
        bars = detect_redaction_bars(image_path)
        expected = len(ground_truth["bars"])
        assert len(bars) == expected, (
            f"Expected {expected} bars, detected {len(bars)}"
        )

    def test_no_bars_in_blank_image(self, blank_image):
        bars = detect_redaction_bars(blank_image)
        assert len(bars) == 0

    def test_bar_widths_are_reasonable(self, synthetic_image):
        image_path, ground_truth = synthetic_image
        bars = detect_redaction_bars(image_path)

        for i, bar in enumerate(bars):
            gt = ground_truth["bars"][i]
            # Detected width should be close to the actual bar width
            assert abs(bar.width - gt["bar_width"]) <= 4, (
                f"Bar {i}: detected width {bar.width} vs actual {gt['bar_width']}"
            )

    def test_bar_positions_match(self, synthetic_image):
        image_path, ground_truth = synthetic_image
        bars = detect_redaction_bars(image_path)

        for i, bar in enumerate(bars):
            gt = ground_truth["bars"][i]
            assert abs(bar.x - gt["bar_x"]) <= 4, (
                f"Bar {i}: detected x={bar.x} vs actual x={gt['bar_x']}"
            )
            assert abs(bar.y - gt["bar_y"]) <= 4, (
                f"Bar {i}: detected y={bar.y} vs actual y={gt['bar_y']}"
            )

    def test_single_bar_image(self, single_bar_image):
        image_path, ground_truth = single_bar_image
        bars = detect_redaction_bars(image_path)
        assert len(bars) == 1

    def test_bars_sorted_top_to_bottom(self, synthetic_image):
        image_path, _ = synthetic_image
        bars = detect_redaction_bars(image_path)
        if len(bars) > 1:
            for i in range(len(bars) - 1):
                assert bars[i].y <= bars[i + 1].y, (
                    f"Bars not sorted: bar {i} at y={bars[i].y}, "
                    f"bar {i+1} at y={bars[i+1].y}"
                )
