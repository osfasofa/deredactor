from __future__ import annotations

import bisect

from PIL import ImageFont

from .models import RedactionBar, Candidate
from .fonts import get_text_width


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
