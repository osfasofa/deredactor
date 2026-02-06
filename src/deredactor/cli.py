from __future__ import annotations

import os
import sys

from .dictionaries import DICT_DIR, download_census_surnames, download_ssa_firstnames
from .pipeline import run


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "download-dicts":
        print("Downloading dictionaries...")
        os.makedirs(DICT_DIR, exist_ok=True)
        surnames = download_census_surnames()
        print(f"  Downloaded {len(surnames):,} surnames")
        firstnames = download_ssa_firstnames()
        print(f"  Downloaded {len(firstnames):,} first names")
        print("Done!")
        sys.exit(0)

    image = sys.argv[1] if len(sys.argv) > 1 else "/home/claude/test_redacted_doc.png"
    font = sys.argv[2] if len(sys.argv) > 2 else None
    run(image, font_path=font, tolerance_px=6.0)


if __name__ == "__main__":
    main()
