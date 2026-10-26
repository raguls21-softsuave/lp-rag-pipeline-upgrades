"""
"Scanned" contracts: each page is rendered to an image, degraded the way a
photocopy-then-scan degrades it (slight skew, blur, toner speckle, JPEG
compression), and saved as an IMAGE-ONLY PDF -- no text layer at all.

The extraction side is real: ingest runs Tesseract over these pages, so the
OCR error rate reported in the taxonomy is measured, not assumed. Scan
quality varies by document (an archive is a mix of clean and bad copies);
each document's tier and artefacts come from a fixed seed, so a rebuild gives
the same scans and the same error rate.

Tiers, tuned once against real Tesseract output on an MSA page:
  good  ~0.1% character error      fair  ~2-4%      poor  ~8%
"""

from __future__ import annotations
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from capstone.corpus.pdfwriter import paginate

DPI = 150
PAGE_W, PAGE_H = int(8.5 * DPI), int(11 * DPI)
FONT_PATH = "C:/Windows/Fonts/times.ttf"
MARGIN = 95

TIERS = {
    # font px, blur radius, jpeg quality, speckle count
    "good": (19, 0.8, 38, 400),
    "fair": (16, 0.95, 28, 750),
    "poor": (15, 1.0, 25, 900),
}


def pick_tier(rng):
    roll = rng.random()
    return "good" if roll < 0.4 else "fair" if roll < 0.8 else "poor"


def _font(size):
    try:
        return ImageFont.truetype(FONT_PATH, size)
    except OSError:
        return ImageFont.load_default()


def render_page(lines, rng, tier):
    size, blur, _, speckle = TIERS[tier]
    img = Image.new("L", (PAGE_W, PAGE_H), 255)
    draw = ImageDraw.Draw(img)
    font = _font(size)
    y = MARGIN
    for line in lines:
        draw.text((MARGIN + rng.randint(-1, 1), y), line, fill=rng.randint(30, 90), font=font)
        y += int(size * 1.32)
    for _ in range(speckle):
        draw.point((rng.randrange(PAGE_W), rng.randrange(PAGE_H)), fill=rng.randint(60, 170))
    img = img.rotate(rng.uniform(-1.2, 1.2), resample=Image.BICUBIC, fillcolor=255)
    return img.filter(ImageFilter.GaussianBlur(radius=blur))


def write_scanned_pdf(path, text, seed):
    """Returns (pages, tier)."""
    rng = random.Random(seed)
    tier = pick_tier(rng)
    pages = [render_page(lines, rng, tier).convert("RGB") for lines in paginate(text)]
    pages[0].save(path, "PDF", resolution=DPI, save_all=True, append_images=pages[1:], quality=TIERS[tier][2])
    return len(pages), tier
