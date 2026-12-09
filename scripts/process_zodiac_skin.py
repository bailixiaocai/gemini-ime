"""Process HD Gemini Zodiac Goddess portrait and Q-chibi sticker into 4x retina theme sprites."""

import math
import os
import shutil
import sys
from collections import deque
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from scripts.process_catgirl_skin import _draw_four_point_star, remove_outer_white_bg

SPRITE_OUT_DIR = os.path.join(ROOT_DIR, "assets", "sprites")
SOURCE_ART = os.path.join(SPRITE_OUT_DIR, "source_gemini_zodiac.jpg")
SOURCE_ART_HD = os.path.join(SPRITE_OUT_DIR, "source_gemini_zodiac_hd.jpg")
SOURCE_CHIBI = os.path.join(SPRITE_OUT_DIR, "source_chibi_peek_zodiac.jpg")


def make_cand_portrait_zodiac(src_img: Image.Image, size: int = 600) -> Image.Image:
    """Create 4x close-up candidate portrait framed on the Gemini Goddess halo, face, and glowing star."""
    rgba = src_img.convert("RGBA")
    w, h = rgba.size
    if w == h and w >= 800:
        # Native 1:1 HD close-up bust source
        x0 = int(round(w * 0.05))
        y0 = int(round(h * 0.01))
        side = int(round(w * 0.94))
        crop = rgba.crop((x0, y0, min(w, x0 + side), min(h, y0 + side)))
    else:
        # Fallback for 16:9 full-body source
        x0 = int(round(w * 0.376))
        y0 = int(round(h * 0.024))
        side = int(round(w * 0.258))
        crop = rgba.crop((x0, y0, min(w, x0 + side), min(h, y0 + side)))

    portrait = crop.resize((size, size), Image.Resampling.LANCZOS)
    portrait = portrait.filter(ImageFilter.UnsharpMask(radius=0.8, percent=55, threshold=2))

    # Smooth subtle midnight-blue left-edge blend for seamless card transition
    px = portrait.load()
    blend_w = max(24, size // 12)
    edge_rgb = (18, 28, 66)
    for y in range(size):
        for x in range(blend_w):
            t = x / float(blend_w)
            t = t * t * (3.0 - 2.0 * t)
            r, g, b, a = px[x, y]
            nr = int(edge_rgb[0] * (1.0 - t) + r * t)
            ng = int(edge_rgb[1] * (1.0 - t) + g * t)
            nb = int(edge_rgb[2] * (1.0 - t) + b * t)
            px[x, y] = (nr, ng, nb, a)
    return portrait


def make_status_bg_zodiac(src_img: Image.Image, width: int = 828, height: int = 468) -> Image.Image:
    """Create 4x cold starry-blue status backdrop with large close-up Gemini Goddess bust & halo on the right."""
    bg = Image.new("RGBA", (width, height), (0, 0, 0, 255))
    px = bg.load()
    aura_cx, aura_cy = width * 0.72, height * 0.46
    max_dist = width * 0.48
    for y in range(height):
        ty = y / max(1, height - 1)
        for x in range(width):
            tx = x / max(1, width - 1)
            r = 10.0 + tx * 14.0 + ty * 4.0
            g = 17.0 + tx * 22.0 + (1.0 - ty) * 6.0
            b = 40.0 + tx * 48.0 + ty * 8.0
            dist = math.hypot(x - aura_cx, y - aura_cy)
            if dist < max_dist:
                glow = ((1.0 - dist / max_dist) ** 2) * 0.85
                r += 24.0 * glow
                g += 46.0 * glow
                b += 88.0 * glow
            px[x, y] = (max(0, min(255, int(r))), max(0, min(255, int(g))), max(0, min(255, int(b))), 255)

    rgba = src_img.convert("RGBA")
    sw, sh = rgba.size
    if sw == sh and sw >= 800:
        crop = rgba.crop((int(sw * 0.08), int(sh * 0.01), int(sw * 0.96), int(sh * 0.89)))
    else:
        crop = rgba.crop((int(sw * 0.386), int(sh * 0.030), int(sw * 0.640), int(sh * 0.392)))

    target_h = int(round(height * 1.02))
    target_w = max(1, int(round(crop.width * (target_h / max(1, crop.height)))))
    crop = crop.resize((target_w, target_h), Image.Resampling.LANCZOS)
    crop = crop.filter(ImageFilter.UnsharpMask(radius=0.8, percent=55, threshold=2))

    # Wide smooth horizontal fade on the left edge so it melts into the dark starry-blue grid side
    cpx = crop.load()
    fade_w = min(126, target_w // 3)
    for y in range(target_h):
        for x in range(fade_w):
            t = x / float(max(1, fade_w))
            t = t * t * (3.0 - 2.0 * t)
            r, g, b, a = cpx[x, y]
            cpx[x, y] = (r, g, b, int(a * t))

    paste_x = width - target_w + 15
    paste_y = -3
    bg.alpha_composite(crop, (paste_x, paste_y))
    return bg


def make_chibi_peek_zodiac(src_path: str, target_h: int = 300) -> Image.Image:
    """Cut out the peeking Gemini Goddess chibi cleanly on white (including halo interior) and resize to 4x."""
    img = Image.open(src_path)
    cutout = remove_outer_white_bg(img)
    cw, ch = cutout.size
    px = cutout.load()

    # Clear enclosed white/warm-white pockets inside the floating halo (top 22%) and outer hair loops,
    # while keeping eye sclera (center 24%..72%, y 40%..74%) and bottom collar/sleeves (y >= 78%) intact.
    visited = [[px[x, y][3] == 0 for x in range(cw)] for y in range(ch)]
    for y in range(int(ch * 0.80)):
        for x in range(cw):
            if visited[y][x]:
                continue
            r, g, b, a = px[x, y]
            in_halo_zone = y < int(ch * 0.22)
            is_white_pocket = (
                (min(r, g, b) >= 224 and r >= 244)
                if in_halo_zone
                else (min(r, g, b) >= 242 and (max(r, g, b) - min(r, g, b)) <= 14)
            )
            if not is_white_pocket:
                continue
            comp: list[tuple[int, int]] = []
            q: deque[tuple[int, int]] = deque([(x, y)])
            visited[y][x] = True
            touches_eyes_or_face = False
            while q:
                cx, cy = q.popleft()
                comp.append((cx, cy))
                if (0.24 * cw <= cx <= 0.72 * cw and 0.40 * ch <= cy <= 0.74 * ch) or cy >= 0.78 * ch:
                    touches_eyes_or_face = True
                for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
                    if 0 <= nx < cw and 0 <= ny < ch and not visited[ny][nx]:
                        nr, ng, nb, na = px[nx, ny]
                        if na == 0:
                            continue
                        n_halo = ny < int(ch * 0.22)
                        ok = (
                            (min(nr, ng, nb) >= 218 and nr >= 238)
                            if n_halo
                            else (min(nr, ng, nb) >= 238 and (max(nr, ng, nb) - min(nr, ng, nb)) <= 16)
                        )
                        if ok:
                            visited[ny][nx] = True
                            q.append((nx, ny))
            if not touches_eyes_or_face and (in_halo_zone or len(comp) <= 12000):
                for px_x, px_y in comp:
                    px[px_x, px_y] = (0, 0, 0, 0)

    bbox = cutout.getbbox()
    if bbox:
        cutout = cutout.crop(bbox)
    cw, ch = cutout.size
    out_w = max(1, int(round(cw * (target_h / max(1, ch)))))
    return cutout.resize((out_w, target_h), Image.Resampling.LANCZOS)


def make_excited_zodiac(portrait: Image.Image) -> Image.Image:
    """Create cold starry-blue excited memory-hit variant of the Gemini Goddess portrait."""
    base = portrait.copy()
    w, h = base.size
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)

    stars = [
        (int(w * 0.11), int(h * 0.14), 24, (125, 211, 252, 240)),
        (int(w * 0.89), int(h * 0.13), 28, (253, 230, 138, 240)),
        (int(w * 0.08), int(h * 0.50), 18, (167, 139, 250, 235)),
        (int(w * 0.92), int(h * 0.54), 20, (125, 211, 252, 235)),
        (int(w * 0.22), int(h * 0.08), 14, (255, 255, 255, 235)),
        (int(w * 0.14), int(h * 0.80), 18, (253, 230, 138, 230)),
    ]
    for sx, sy, sr, col in stars:
        gd.ellipse((sx - sr * 1.4, sy - sr * 1.4, sx + sr * 1.4, sy + sr * 1.4), fill=(col[0], col[1], col[2], 80))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=8))
    gd = ImageDraw.Draw(glow)
    for sx, sy, sr, col in stars:
        _draw_four_point_star(gd, sx, sy, sr, fill=col, outline=(255, 255, 255, 225))
    return Image.alpha_composite(base, glow)


def make_english_zodiac(portrait: Image.Image) -> Image.Image:
    """Create cold starry-blue English-mode variant of the Gemini Goddess portrait with EN badge."""
    base = portrait.copy()
    w, h = base.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)

    _draw_four_point_star(od, w * 0.87, h * 0.14, 24, fill=(125, 211, 252, 240), outline=(255, 255, 255, 225))
    scale = 2
    badge_w, badge_h = 116, 50
    badge_img = Image.new("RGBA", (badge_w * scale, badge_h * scale), (0, 0, 0, 0))
    bd = ImageDraw.Draw(badge_img)
    bd.rounded_rectangle(
        (3, 3, badge_w * scale - 4, badge_h * scale - 4),
        radius=25 * scale,
        fill=(29, 78, 216, 240),
        outline=(125, 211, 252, 245),
        width=6,
    )
    try:
        font = ImageFont.truetype("msyhbd.ttc", 28 * scale)
    except Exception:
        font = ImageFont.load_default()
    tb = bd.textbbox((0, 0), "EN", font=font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    tx = (badge_w * scale - tw) / 2 - tb[0]
    ty = (badge_h * scale - th) / 2 - tb[1]
    bd.text((tx, ty), "EN", fill=(255, 255, 255, 255), font=font)
    badge_small = badge_img.resize((badge_w, badge_h), Image.Resampling.LANCZOS)
    overlay.paste(badge_small, (w - badge_w - 20, h - badge_h - 22), badge_small)
    return Image.alpha_composite(base, overlay)


def process(art_path: str = "", chibi_path: str = SOURCE_CHIBI) -> None:
    os.makedirs(SPRITE_OUT_DIR, exist_ok=True)
    if not art_path:
        art_path = SOURCE_ART_HD if os.path.exists(SOURCE_ART_HD) else SOURCE_ART
    if os.path.abspath(chibi_path) != os.path.abspath(SOURCE_CHIBI):
        shutil.copy2(chibi_path, SOURCE_CHIBI)

    art_img = Image.open(art_path)
    cand_portrait = make_cand_portrait_zodiac(art_img, size=600)
    cand_portrait.save(os.path.join(SPRITE_OUT_DIR, "gemini_cand_portrait_zodiac.png"), "PNG")

    excited_zodiac = make_excited_zodiac(cand_portrait)
    excited_zodiac.save(os.path.join(SPRITE_OUT_DIR, "gemini_excited_zodiac.png"), "PNG")

    english_zodiac = make_english_zodiac(cand_portrait)
    english_zodiac.save(os.path.join(SPRITE_OUT_DIR, "gemini_english_zodiac.png"), "PNG")

    status_bg = make_status_bg_zodiac(art_img, width=828, height=468)
    status_bg.save(os.path.join(SPRITE_OUT_DIR, "gemini_status_bg_zodiac.png"), "PNG")

    chibi = make_chibi_peek_zodiac(SOURCE_CHIBI, target_h=300)
    chibi.save(os.path.join(SPRITE_OUT_DIR, "gemini_chibi_peek_zodiac.png"), "PNG")

    print(
        f"Processed HD zodiac skin: cand_portrait={cand_portrait.size}, "
        f"excited={excited_zodiac.size}, english={english_zodiac.size}, "
        f"status_bg={status_bg.size}, chibi_peek={chibi.size}"
    )


if __name__ == "__main__":
    process()
