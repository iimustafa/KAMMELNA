"""PNG images for the wallet cards, drawn with Pillow in KAMMELNA's colors and fonts.

The brand mark is the site's logo (static/img/logo-mark.svg): a slanted violet-to-mint tile with «ك».
The player picture is their profile photo cropped square, or their initials when there's no photo.
"""
import io
from functools import lru_cache

from PIL import Image, ImageDraw, ImageOps

from posters.render import BG, MINT, PANEL, VIO, ar, font


def _png(image):
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()


def _gradient(size, start, end):
    w, h = size
    a, b = Image.new("RGB", size, start), Image.new("RGB", size, end)
    mask = Image.linear_gradient("L").rotate(-45, expand=True).resize(size)
    return Image.composite(b, a, mask) if w and h else a


@lru_cache(maxsize=16)
def brand_mark(px, background=None):
    """The logo tile, px × px. Transparent around the tile unless a background is given."""
    scale = 4
    big = px * scale
    canvas = Image.new("RGBA", (big, big), background or (0, 0, 0, 0))
    tile = Image.new("L", (big, big), 0)
    ImageDraw.Draw(tile).polygon([(0.2 * big, 0), (big, 0), (0.8 * big, big), (0, big)], fill=255)
    canvas.paste(_gradient((big, big), VIO, MINT), (0, 0), tile)
    face = font("bold", big * 0.62)
    d = ImageDraw.Draw(canvas)
    d.text((big / 2, big * 0.47), ar("ك"), font=face, fill="white", anchor="mm")
    return _png(canvas.resize((px, px), Image.LANCZOS))


def _initials(text, px):
    canvas = Image.new("RGB", (px, px), PANEL)
    d = ImageDraw.Draw(canvas)
    d.ellipse([px * .04, px * .04, px * .96, px * .96], outline=MINT, width=max(2, px // 40))
    d.text((px / 2, px * .5), ar(text or "ك"), font=font("bold", px * .38), fill="white", anchor="mm")
    return canvas


def player_picture(avatar_file, initials, px):
    """Square photo (or initials tile), px × px."""
    if avatar_file:
        try:
            with avatar_file.open("rb") as handle:
                photo = Image.open(handle)
                photo = ImageOps.exif_transpose(photo).convert("RGB")
            return _png(ImageOps.fit(photo, (px, px), Image.LANCZOS, centering=(0.5, 0.35)))
        except (OSError, ValueError):
            pass  # unreadable or missing file: fall back to initials
    return _png(_initials(initials, px))


@lru_cache(maxsize=4)
def hero_banner(width=1032, height=336):
    """Wide banner for Google Wallet: the brand on the site's dark background."""
    canvas = Image.new("RGB", (width, height), BG)
    glow = _gradient((width, height), VIO, MINT).convert("RGBA")
    glow.putalpha(70)
    canvas.paste(glow, (0, 0), glow)
    mark = Image.open(io.BytesIO(brand_mark(int(height * .42))))
    canvas.paste(mark, (width - mark.width - 48, (height - mark.height) // 2), mark)
    d = ImageDraw.Draw(canvas)
    d.text((width - mark.width - 76, height * .42), ar("كملنا"), font=font("bold", height * .2), fill="white", anchor="rm")
    d.text((width - mark.width - 76, height * .66), "PLAYER PASSPORT", font=font("digits", height * .1), fill=MINT, anchor="rm")
    return _png(canvas)


@lru_cache(maxsize=4)
def app_icon(px):
    """Home-screen icon: the brand mark on the site's dark background (iOS rounds the corners itself)."""
    canvas = Image.new("RGB", (px, px), BG)
    mark = Image.open(io.BytesIO(brand_mark(int(px * .62))))
    canvas.paste(mark, ((px - mark.width) // 2, (px - mark.height) // 2), mark)
    return _png(canvas)
