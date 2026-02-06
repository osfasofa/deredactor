"""
Generate a fake redacted document image for testing the deredactor pipeline.
Creates a realistic-looking document with known text and known redactions
so we can verify our detection + matching works.
"""
from PIL import Image, ImageDraw, ImageFont
import os

# --- Config ---
WIDTH = 800
HEIGHT = 400
BG_COLOR = (255, 255, 255)
TEXT_COLOR = (0, 0, 0)
REDACT_COLOR = (0, 0, 0)
FONT_SIZE = 20
PADDING = 50

# Try to use a common font, fall back to default
FONT_PATHS = [
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]

font = None
font_path_used = None
for fp in FONT_PATHS:
    if os.path.exists(fp):
        font = ImageFont.truetype(fp, FONT_SIZE)
        font_path_used = fp
        break

if font is None:
    font = ImageFont.load_default()
    font_path_used = "default"

print(f"Using font: {font_path_used}")

# --- Build the document ---
img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR)
draw = ImageDraw.Draw(img)

# The "ground truth" — what's actually behind the redactions
# We'll use these to verify our matching works
REDACTED_NAMES = ["Jonathan Martinez", "Sarah Chen"]

lines = [
    ("On January 15, 2024, the defendant, ", REDACTED_NAMES[0], ", was seen"),
    ("entering the building at 4:30 PM. The witness, ", REDACTED_NAMES[1], ", confirmed"),
    ("that the individual was carrying a large envelope.", None, None),
    ("The investigation remains ongoing as of this date.", None, None),
]

y = PADDING
line_spacing = 8

for prefix, redacted_name, suffix in lines:
    x = PADDING

    # Draw prefix text
    draw.text((x, y), prefix, fill=TEXT_COLOR, font=font)
    prefix_bbox = font.getbbox(prefix)
    prefix_width = prefix_bbox[2] - prefix_bbox[0]
    x += prefix_width

    if redacted_name:
        # Draw the redaction bar (black rectangle where the name would be)
        name_bbox = font.getbbox(redacted_name)
        name_width = name_bbox[2] - name_bbox[0]
        name_height = name_bbox[3] - name_bbox[1]

        # Add a little padding to the bar
        bar_padding_x = 2
        bar_padding_y = 2
        draw.rectangle(
            [
                x - bar_padding_x,
                y - bar_padding_y,
                x + name_width + bar_padding_x,
                y + name_height + bar_padding_y + 4,  # +4 for descenders
            ],
            fill=REDACT_COLOR,
        )

        print(f"  Redacted: '{redacted_name}' at x={x}, width={name_width}px")

        x += name_width

        # Draw suffix text
        if suffix:
            draw.text((x, y), suffix, fill=TEXT_COLOR, font=font)

    y += FONT_SIZE + line_spacing

# Save
output_path = "/home/claude/test_redacted_doc.png"
img.save(output_path)
print(f"\nSaved test image to: {output_path}")
print(f"Image size: {WIDTH}x{HEIGHT}")
print(f"Font size: {FONT_SIZE}pt")
print(f"\nGround truth redacted names: {REDACTED_NAMES}")
