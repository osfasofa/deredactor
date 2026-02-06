from __future__ import annotations

from typing import Dict, List

import cv2

from .models import RedactionBar, Candidate


def create_annotated_image(
    image_path: str,
    bars: list[RedactionBar],
    results: Dict[int, List[Candidate]],
    output_path: str,
) -> None:
    """
    Create an annotated version of the image showing detected bars
    and top candidates.
    """
    img = cv2.imread(image_path)

    for i, bar in enumerate(bars):
        # Draw green rectangle around detected bar
        cv2.rectangle(
            img,
            (bar.x - 2, bar.y - 2),
            (bar.x + bar.width + 2, bar.y + bar.height + 2),
            (0, 255, 0), 2
        )

        # Label with bar number
        cv2.putText(
            img, f"#{i+1}",
            (bar.x, bar.y - 8),
            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1
        )

        # Show top candidate below the bar
        if i in results and results[i]:
            top = results[i][0]
            cv2.putText(
                img, f'"{top.text}" ({top.error_px:.1f}px err)',
                (bar.x, bar.y + bar.height + 18),
                cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 255), 1
            )

    cv2.imwrite(output_path, img)
