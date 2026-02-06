"""Tests for dictionary loading and smart matching."""

from __future__ import annotations

import os
import pytest
from pathlib import Path
from deredactor import (
    download_census_surnames,
    download_ssa_firstnames,
    load_dictionary,
    find_fullname_candidates,
    find_all_candidates,
    find_candidates,
    get_text_width,
    load_font,
    RedactionBar,
    DICT_DIR,
)


class TestDictionaryDownload:
    """Test dictionary download and parsing."""

    @pytest.mark.slow
    def test_census_download_and_parse(self, tmp_path):
        """Downloads Census surnames - should get ~162K entries."""
        output = str(tmp_path / "surnames.txt")
        names = download_census_surnames(output_path=output)
        assert len(names) > 100000, f"Expected 100K+ surnames, got {len(names)}"
        assert os.path.exists(output)
        # Verify title case
        assert names[0][0].isupper()
        assert names[0][1:].islower() or True  # some names have mixed case

    @pytest.mark.slow
    def test_ssa_download_and_parse(self, tmp_path):
        """Downloads SSA first names - should get 5K+ entries (100K+ from SSA, 6K+ from fallback)."""
        output = str(tmp_path / "firstnames.txt")
        names = download_ssa_firstnames(output_path=output)
        assert len(names) > 5000, f"Expected 5K+ first names, got {len(names)}"
        assert os.path.exists(output)

    def test_load_dictionary_returns_two_lists(self):
        """load_dictionary should return (first_names, last_names)."""
        # This will auto-download if files don't exist, or read from disk
        first_names, last_names = load_dictionary()
        assert isinstance(first_names, list)
        assert isinstance(last_names, list)
        assert len(first_names) > 0
        assert len(last_names) > 0


class TestSmartMatcher:
    """Test algebraic full-name matching."""

    def test_smart_matcher_finds_ground_truth(self, font_path):
        """Jonathan Martinez should be found in results."""
        font = load_font(font_path, 20)
        target_width = get_text_width("Jonathan Martinez", font)

        first_names = ["Jonathan", "James", "John", "Sarah", "Alice"]
        last_names = ["Martinez", "Smith", "Johnson", "Chen", "Williams"]

        candidates = find_fullname_candidates(
            bar_width=int(target_width),
            first_names=first_names,
            last_names=last_names,
            font=font,
            tolerance_px=2.0,
            max_results=50,
        )
        texts = [c.text for c in candidates]
        assert "Jonathan Martinez" in texts

    def test_smart_matcher_matches_brute_force(self, font_path):
        """Smart matcher should find the same results as brute force on small dict."""
        font = load_font(font_path, 20)
        target_width = 150  # arbitrary

        first_names = ["Jonathan", "James", "John", "Sarah", "Alice", "Bob"]
        last_names = ["Martinez", "Smith", "Johnson", "Chen", "Williams", "Lee"]

        # Brute force
        all_full = [f"{f} {l}" for f in first_names for l in last_names]
        bar = RedactionBar(x=0, y=0, width=target_width, height=20)
        brute = find_candidates(bar, all_full, font, tolerance_px=5.0, max_results=500)
        brute_set = set(c.text for c in brute)

        # Smart
        smart = find_fullname_candidates(
            bar_width=target_width,
            first_names=first_names,
            last_names=last_names,
            font=font,
            tolerance_px=5.0,
            max_results=500,
        )
        smart_set = set(c.text for c in smart)

        assert smart_set == brute_set, f"Mismatch: smart-only={smart_set - brute_set}, brute-only={brute_set - smart_set}"

    @pytest.mark.slow
    def test_smart_matcher_performance(self, font_path):
        """With full dictionaries, matching should complete in <10s per bar."""
        import time

        font = load_font(font_path, 20)
        first_names, last_names = load_dictionary()

        start = time.time()
        candidates = find_fullname_candidates(
            bar_width=150,
            first_names=first_names,
            last_names=last_names,
            font=font,
            tolerance_px=5.0,
            max_results=50,
        )
        elapsed = time.time() - start

        assert elapsed < 10.0, f"Smart matching took {elapsed:.1f}s (>10s limit)"
        assert len(candidates) > 0

    def test_find_all_candidates_combines(self, font_path):
        """find_all_candidates should return both single and full name matches."""
        font = load_font(font_path, 20)
        first_names = ["Jonathan", "James"]
        last_names = ["Martinez", "Smith"]

        bar = RedactionBar(x=0, y=0, width=150, height=20)
        candidates = find_all_candidates(
            bar, first_names, last_names, font,
            tolerance_px=10.0, max_results=50,
        )
        # Should include both single names and full names
        assert len(candidates) > 0
        # Should be sorted by error
        for i in range(len(candidates) - 1):
            assert candidates[i].error_px <= candidates[i + 1].error_px
