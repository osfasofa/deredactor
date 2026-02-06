"""End-to-end pipeline tests."""

import os
import pytest
from deredactor import run


@pytest.mark.slow
class TestPipeline:
    """Full pipeline integration tests."""

    def test_pipeline_runs_without_error(self, synthetic_image, font_path):
        image_path, _ = synthetic_image
        result = run(image_path, font_path=font_path, tolerance_px=6.0)
        assert result is not None
        bars, results, output_path = result
        assert len(bars) > 0
        assert os.path.exists(output_path)

    def test_pipeline_finds_both_bars(self, synthetic_image, font_path):
        image_path, ground_truth = synthetic_image
        bars, results, _ = run(image_path, font_path=font_path, tolerance_px=8.0)
        assert len(bars) == len(ground_truth["bars"])

    def test_pipeline_produces_candidates_for_each_bar(self, synthetic_image, font_path):
        image_path, ground_truth = synthetic_image
        bars, results, _ = run(image_path, font_path=font_path, tolerance_px=8.0)
        for i in range(len(bars)):
            assert i in results, f"No results for bar {i}"
            assert len(results[i]) > 0, f"No candidates for bar {i}"
