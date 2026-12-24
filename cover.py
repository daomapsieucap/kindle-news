"""Draw the cover for each issue: a large date and the headlines on plain black.

It has the 2:3 shape of a normal book, so it is as tall as the others in the library.
The lock screen is wider, and a Kindle fills the gaps beside the cover with black, which
the background blends into. If a Kindle crops the cover instead, a 3:4 screen cuts 105
pixels from the top and the bottom, so all text stays clear of that.
"""
import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT = Path(__file__).parent / "fonts" / "Lora.ttf"
WIDTH, HEIGHT = 1264, 1896
MARGIN = 100
BLACK, WHITE, GRAY = 0, 255, 175


def font(size, weight=400):
    face = ImageFont.truetype(str(FONT), size)
    face.set_variation_by_axes([weight])
    return face


def wrap(draw, text, face, width, max_lines):
    lines, words = [""], text.split()
    for word in words:
        trial = f"{lines[-1]} {word}".strip()
        if draw.textlength(trial, font=face) <= width or not lines[-1]:
            lines[-1] = trial
        elif len(lines) < max_lines:
            lines.append(word)
        else:
            while draw.textlength(lines[-1] + "...", font=face) > width:
                lines[-1] = lines[-1].rsplit(" ", 1)[0]
            lines[-1] += "..."
            break
    return lines


def make_cover(day, headlines):
    """Return the cover as PNG bytes."""
    image = Image.new("L", (WIDTH, HEIGHT), BLACK)
    draw = ImageDraw.Draw(image)

    number, face = str(day.day), font(560)
    draw.text((MARGIN, 0), number, font=face, fill=WHITE)
    left, top, right, bottom = image.getbbox()  # the ink itself, to line up with the text below
    digits = image.crop((left, top, right, bottom))
    image.paste(BLACK, (0, 0, WIDTH, HEIGHT))
    image.paste(digits, (MARGIN, 300))
    draw.text((MARGIN, 820), f"{day:%A}", font=font(64, 600), fill=WHITE)
    draw.text((MARGIN, 908), f"{day:%B %Y}", font=font(44), fill=GRAY)

    y, face = 1330, font(36)
    for headline in headlines:
        lines = wrap(draw, headline, face, WIDTH - 2 * MARGIN, 2)
        if y + 46 * len(lines) > HEIGHT - 140:  # no room left
            break
        for line in lines:
            draw.text((MARGIN, y), line, font=face, fill=WHITE)
            y += 46
        y += 16

    output = io.BytesIO()
    image.save(output, "PNG")
    return output.getvalue()
