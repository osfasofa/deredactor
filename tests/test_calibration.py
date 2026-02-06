"""Tests for font size calibration."""

from deredactor import ocr_visible_text, calibrate_font_size, estimate_font_size


class TestFontCalibration:
    """Verify that font size is accurately estimated from visible text."""

    def test_calibration_within_2px(self, synthetic_image, font_path):
        image_path, ground_truth = synthetic_image
        actual_size = ground_truth["font_size"]

        text_blocks = ocr_visible_text(image_path)
        calibrated = calibrate_font_size(text_blocks, font_path)

        assert abs(calibrated - actual_size) <= 2, (
            f"Calibrated {calibrated}px, actual {actual_size}px "
            f"(off by {abs(calibrated - actual_size)}px)"
        )

    def test_height_estimate_is_ballpark(self, synthetic_image):
        image_path, ground_truth = synthetic_image
        actual_size = ground_truth["font_size"]

        text_blocks = ocr_visible_text(image_path)
        estimated = estimate_font_size(text_blocks)

        # Height estimate is inherently less accurate (Tesseract boxes are
        # tighter than font metrics). Allow ±8px — this test documents the
        # limitation; calibrate_font_size is the accurate method.
        assert abs(estimated - actual_size) <= 8, (
            f"Height estimate {estimated}px, actual {actual_size}px"
        )

    def test_ocr_finds_text(self, synthetic_image):
        image_path, _ = synthetic_image
        text_blocks = ocr_visible_text(image_path)
        assert len(text_blocks) > 0, "OCR found no text in the image"

    def test_ocr_finds_known_words(self, synthetic_image):
        image_path, _ = synthetic_image
        text_blocks = ocr_visible_text(image_path)
        detected_text = " ".join(b.text.lower() for b in text_blocks)

        # These words should be visible (not redacted) in the default test image
        # Note: "witness" is sometimes missed by Tesseract when adjacent to a bar
        for word in ["defendant", "individual", "envelope"]:
            assert word in detected_text, (
                f"Expected visible word '{word}' not found in OCR output"
            )
