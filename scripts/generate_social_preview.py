# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "pillow>=10.0.0",
# ]
# ///
"""Generate 1280x640 GitHub Social Preview cards from an application screenshot.

Supports two layouts:
- ``framed``: Full screenshot centered on a dark Windows 11 slate/blue gradient
  with rounded corners and a soft drop shadow.
- ``hero``: Split layout with app icon, title, tagline, feature pills, and a
  large crisp screenshot bleeding cleanly off the right/bottom edge.

Usage:
    uv run scripts/generate_social_preview.py --input media/GUI.png
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Sequence

from PIL import Image, ImageDraw, ImageFilter, ImageFont

CANVAS_WIDTH = 1280
CANVAS_HEIGHT = 640
DEFAULT_TITLE = "Network Device Monitor"
DEFAULT_TAGLINE = "100% local Windows 11 LAN scanner,\nport & DHCP monitor, and MAC catalog."
DEFAULT_BADGES = ("Windows 11", "Portable", "No Telemetry", "MIT")
DEFAULT_URL = "github.com/alos-source/net-device-monitor"

LOGGER = logging.getLogger(__name__)


def _load_font(
    candidates: Sequence[str],
    size: int,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load the first available TrueType font from Windows Fonts.

    :param candidates: Ordered font filenames to try (e.g. ``seguisb.ttf``).
    :param size: Font size in pixels.
    :return: Loaded TrueType font, or Pillow's default bitmap font as fallback.
    """
    fonts_dir = Path(r"C:\Windows\Fonts")
    for name in candidates:
        font_path = fonts_dir / name
        if font_path.exists():
            try:
                return ImageFont.truetype(str(font_path), size)
            except OSError:
                LOGGER.warning("Could not load font %s; trying next fallback.", font_path)
    return ImageFont.load_default()


def _create_gradient_background(width: int, height: int) -> Image.Image:
    """Create a dark Windows 11 slate-to-blue gradient with subtle accent glows.

    :param width: Canvas width in pixels.
    :param height: Canvas height in pixels.
    :return: RGBA background image.
    """
    background = Image.new("RGBA", (width, height))
    pixels = background.load()
    r1, g1, b1 = 15, 23, 42
    r2, g2, b2 = 24, 52, 92

    for y in range(height):
        ty = y / max(height - 1, 1)
        for x in range(width):
            tx = x / max(width - 1, 1)
            factor = 0.55 * tx + 0.45 * ty
            pixels[x, y] = (
                int(r1 + (r2 - r1) * factor),
                int(g1 + (g2 - g1) * factor),
                int(b1 + (b2 - b1) * factor),
                255,
            )

    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    glow_draw.ellipse(
        (width * 0.45, -height * 0.35, width * 1.15, height * 0.85),
        fill=(0, 120, 212, 42),
    )
    glow_draw.ellipse(
        (-width * 0.15, height * 0.45, width * 0.45, height * 1.25),
        fill=(56, 189, 248, 22),
    )
    glow = glow.filter(ImageFilter.GaussianBlur(radius=90))
    return Image.alpha_composite(background, glow)


def _apply_rounded_corners(image: Image.Image, radius: int) -> Image.Image:
    """Apply anti-aliased rounded corners to an RGBA image.

    :param image: Source image.
    :param radius: Corner radius in pixels.
    :return: RGBA image with rounded alpha mask.
    """
    width, height = image.size
    supersample = 4
    mask = Image.new("L", (width * supersample, height * supersample), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle(
        (0, 0, width * supersample - 1, height * supersample - 1),
        radius=radius * supersample,
        fill=255,
    )
    mask = mask.resize((width, height), Image.Resampling.LANCZOS)
    rounded = image.convert("RGBA")
    rounded.putalpha(mask)
    return rounded


def _paste_with_shadow(
    canvas: Image.Image,
    foreground: Image.Image,
    position: tuple[int, int],
    radius: int = 12,
    shadow_offset: tuple[int, int] = (0, 14),
    shadow_blur: int = 28,
    shadow_alpha: int = 135,
) -> Image.Image:
    """Composite a rounded foreground image onto a canvas with a soft drop shadow.

    :param canvas: Target RGBA background canvas.
    :param foreground: Foreground image to round and paste.
    :param position: Top-left ``(x, y)`` coordinates on the canvas.
    :param radius: Corner radius in pixels.
    :param shadow_offset: ``(dx, dy)`` shadow offset in pixels.
    :param shadow_blur: Gaussian blur radius for the shadow.
    :param shadow_alpha: Opacity (0-255) of the shadow rectangle before blur.
    :return: Composited RGBA image.
    """
    rounded = _apply_rounded_corners(foreground, radius)

    shadow_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    shadow_box = Image.new("RGBA", foreground.size, (0, 0, 0, shadow_alpha))
    shadow_box = _apply_rounded_corners(shadow_box, radius)
    shadow_pos = (position[0] + shadow_offset[0], position[1] + shadow_offset[1])
    shadow_layer.paste(shadow_box, shadow_pos, shadow_box)
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=shadow_blur))

    composited = Image.alpha_composite(canvas, shadow_layer)
    fg_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fg_layer.paste(rounded, position, rounded)
    return Image.alpha_composite(composited, fg_layer)


def generate_framed_card(screenshot: Image.Image, output_path: Path) -> Path:
    """Generate a 1280x640 framed full-window social preview card.

    :param screenshot: Source RGBA screenshot image.
    :param output_path: Destination PNG file path.
    :return: Path to the saved PNG file.
    """
    canvas = _create_gradient_background(CANVAS_WIDTH, CANVAS_HEIGHT)
    pad_x, pad_y = 44, 34
    max_width = CANVAS_WIDTH - 2 * pad_x
    max_height = CANVAS_HEIGHT - 2 * pad_y

    src_w, src_h = screenshot.size
    scale = min(max_width / src_w, max_height / src_h)
    new_size = (int(round(src_w * scale)), int(round(src_h * scale)))
    resized = screenshot.resize(new_size, Image.Resampling.LANCZOS)

    pos = ((CANVAS_WIDTH - new_size[0]) // 2, (CANVAS_HEIGHT - new_size[1]) // 2)
    result = _paste_with_shadow(
        canvas,
        resized,
        pos,
        radius=12,
        shadow_offset=(0, 16),
        shadow_blur=28,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result.convert("RGB").save(output_path, format="PNG", optimize=True)
    LOGGER.info(
        "Wrote framed social preview to %s (%d KB).",
        output_path,
        output_path.stat().st_size // 1024,
    )
    return output_path


def generate_hero_card(
    screenshot: Image.Image,
    output_path: Path,
    icon_path: Path | None = None,
    title: str = DEFAULT_TITLE,
    tagline: str = DEFAULT_TAGLINE,
    badges: Sequence[str] = DEFAULT_BADGES,
    url: str = DEFAULT_URL,
) -> Path:
    """Generate a 1280x640 split hero social preview card.

    :param screenshot: Source RGBA screenshot image.
    :param output_path: Destination PNG file path.
    :param icon_path: Optional path to an app icon (``.ico`` or ``.png``).
    :param title: Application title; splits across two lines if it has multiple words.
    :param tagline: Short description (supports newline ``\\n`` line breaks).
    :param badges: Short feature pill labels rendered under the tagline.
    :param url: Subtle footer URL at bottom-left.
    :return: Path to the saved PNG file.
    """
    canvas = _create_gradient_background(CANVAS_WIDTH, CANVAS_HEIGHT)
    draw = ImageDraw.Draw(canvas)

    font_title = _load_font(("seguisb.ttf", "segoeuib.ttf", "arialbd.ttf"), 46)
    font_sub = _load_font(("segoeui.ttf", "arial.ttf"), 22)
    font_pill = _load_font(("seguisb.ttf", "segoeui.ttf", "arial.ttf"), 17)
    font_url = _load_font(("segoeui.ttf", "arial.ttf"), 17)

    left_x = 58
    cursor_y = 76

    if icon_path is not None and icon_path.exists():
        icon_size = 64
        with Image.open(icon_path) as raw_icon:
            icon_img = raw_icon.convert("RGBA").resize(
                (icon_size, icon_size),
                Image.Resampling.LANCZOS,
            )
        canvas.alpha_composite(icon_img, (left_x, cursor_y))
        cursor_y += icon_size + 24

    words = title.strip().split()
    if len(words) >= 2:
        line_one = " ".join(words[:-1])
        line_two = words[-1]
        draw.text((left_x, cursor_y), line_one, font=font_title, fill=(248, 250, 252, 255))
        draw.text((left_x, cursor_y + 54), line_two, font=font_title, fill=(96, 165, 250, 255))
        cursor_y += 130
    else:
        draw.text((left_x, cursor_y), title, font=font_title, fill=(248, 250, 252, 255))
        cursor_y += 76

    for line in tagline.replace("\\n", "\n").splitlines():
        draw.text((left_x, cursor_y), line, font=font_sub, fill=(203, 213, 225, 255))
        cursor_y += 32

    pill_x = left_x
    pill_y = cursor_y + 40
    for label in badges:
        bbox = draw.textbbox((0, 0), label, font=font_pill)
        pill_w = (bbox[2] - bbox[0]) + 26
        pill_h = (bbox[3] - bbox[1]) + 16
        if pill_x + pill_w > 515:
            pill_x = left_x
            pill_y += pill_h + 12
        draw.rounded_rectangle(
            (pill_x, pill_y, pill_x + pill_w, pill_y + pill_h),
            radius=pill_h // 2,
            fill=(30, 58, 102, 210),
            outline=(96, 165, 250, 110),
            width=1,
        )
        draw.text((pill_x + 13, pill_y + 6), label, font=font_pill, fill=(224, 242, 254, 255))
        pill_x += pill_w + 10

    if url:
        draw.text(
            (left_x, CANVAS_HEIGHT - 72),
            url,
            font=font_url,
            fill=(148, 163, 184, 255),
        )

    src_w, src_h = screenshot.size
    target_w = 1040
    scale = target_w / src_w
    resized = screenshot.resize(
        (int(round(src_w * scale)), int(round(src_h * scale))),
        Image.Resampling.LANCZOS,
    )

    result = _paste_with_shadow(
        canvas,
        resized,
        (528, 62),
        radius=12,
        shadow_offset=(-8, 16),
        shadow_blur=30,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result.convert("RGB").save(output_path, format="PNG", optimize=True)
    LOGGER.info(
        "Wrote hero social preview to %s (%d KB).",
        output_path,
        output_path.stat().st_size // 1024,
    )
    return output_path


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments.

    :param argv: Optional argument list; defaults to ``sys.argv[1:]``.
    :return: Parsed CLI namespace.
    """
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        description="Generate 1280x640 GitHub Social Preview PNGs from a screenshot.",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=repo_root / "media" / "GUI.png",
        help="Path to the source screenshot (default: media/GUI.png).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=repo_root / "media",
        help="Output directory for generated PNGs (default: media/).",
    )
    parser.add_argument(
        "--mode",
        choices=("framed", "hero", "both"),
        default="both",
        help="Which layout(s) to generate (default: both).",
    )
    parser.add_argument(
        "--icon",
        type=Path,
        default=repo_root / "assets" / "app_icon.ico",
        help="App icon path used in hero mode (default: assets/app_icon.ico).",
    )
    parser.add_argument("--title", default=DEFAULT_TITLE, help="Title text for hero mode.")
    parser.add_argument("--tagline", default=DEFAULT_TAGLINE, help="Tagline text for hero mode.")
    parser.add_argument(
        "--badges",
        nargs="*",
        default=list(DEFAULT_BADGES),
        help="Feature badges for hero mode.",
    )
    parser.add_argument("--url", default=DEFAULT_URL, help="Footer URL for hero mode.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the social preview generator CLI.

    :param argv: Optional CLI arguments.
    :return: Process exit code (0 on success, 1 on error).
    """
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = _parse_args(argv)

    if not args.input.exists():
        LOGGER.error("Source screenshot not found: %s", args.input)
        return 1

    try:
        with Image.open(args.input) as raw_screenshot:
            screenshot = raw_screenshot.convert("RGBA")
    except OSError as exc:
        LOGGER.error("Failed to open screenshot %s: %s", args.input, exc)
        return 1

    LOGGER.info("Loaded screenshot %s (%dx%d).", args.input, screenshot.size[0], screenshot.size[1])

    if args.mode in ("framed", "both"):
        generate_framed_card(screenshot, args.output_dir / "social-preview-framed.png")
    if args.mode in ("hero", "both"):
        generate_hero_card(
            screenshot=screenshot,
            output_path=args.output_dir / "social-preview-hero.png",
            icon_path=args.icon,
            title=args.title,
            tagline=args.tagline,
            badges=args.badges,
            url=args.url,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
