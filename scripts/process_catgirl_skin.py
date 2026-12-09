"""Process uploaded catgirl Gemini artwork into break-out transparent sprites, variants, avatar, and ICO."""

import math
import os
import shutil
from collections import deque
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPRITE_OUT_DIR = os.path.join(ROOT_DIR, "assets", "sprites")
ICO_OUT_PATH = os.path.join(ROOT_DIR, "assets", "gemini.ico")
SOURCE_COPY = os.path.join(SPRITE_OUT_DIR, "source_catgirl_gemini.jpg")
CHIBI_SOURCE_COPY = os.path.join(SPRITE_OUT_DIR, "source_chibi_peek.jpg")


def _is_bg_white(r: int, g: int, b: int, min_val: int = 230, max_diff: int = 24) -> bool:
    return min(r, g, b) >= min_val and (max(r, g, b) - min(r, g, b)) <= max_diff


def remove_outer_white_bg(img: Image.Image) -> Image.Image:
    """Flood-fill near-white background ONLY from image outer borders so white clothes stay intact."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    # Trim faint outer frame (~10px) if present
    margin = min(10, w // 40, h // 40)
    if margin > 0:
        rgba = rgba.crop((margin, margin, w - margin, h - margin))
        w, h = rgba.size

    px = rgba.load()
    bg = [[False] * w for _ in range(h)]
    q: deque[tuple[int, int]] = deque()

    # Seed from 4 outer edges
    for x in range(w):
        for y in (0, h - 1):
            r, g, b, _ = px[x, y]
            if _is_bg_white(r, g, b, min_val=215, max_diff=25):
                bg[y][x] = True
                q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if not bg[y][x]:
                r, g, b, _ = px[x, y]
                if _is_bg_white(r, g, b, min_val=215, max_diff=25):
                    bg[y][x] = True
                    q.append((x, y))

    # BFS flood-fill connected near-white background
    while q:
        cx, cy = q.popleft()
        for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
            if 0 <= nx < w and 0 <= ny < h and not bg[ny][nx]:
                r, g, b, _ = px[nx, ny]
                if _is_bg_white(r, g, b, min_val=234, max_diff=22):
                    bg[ny][nx] = True
                    q.append((nx, ny))

    # Clean small enclosed pure-white pockets in outer hair/arm gaps (avoiding central chest/skirt)
    visited = [[bg[y][x] for x in range(w)] for y in range(h)]
    for y in range(h):
        for x in range(w):
            if visited[y][x]:
                continue
            r, g, b, _ = px[x, y]
            if min(r, g, b) >= 246 and (max(r, g, b) - min(r, g, b)) <= 6:
                comp: list[tuple[int, int]] = []
                cq: deque[tuple[int, int]] = deque([(x, y)])
                visited[y][x] = True
                in_core = False
                while cq:
                    cx, cy = cq.popleft()
                    comp.append((cx, cy))
                    if 0.35 * w <= cx <= 0.64 * w and 0.22 * h <= cy <= 0.72 * h:
                        in_core = True
                    for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
                        if 0 <= nx < w and 0 <= ny < h and not visited[ny][nx]:
                            nr, ng, nb, _ = px[nx, ny]
                            if min(nr, ng, nb) >= 240 and (max(nr, ng, nb) - min(nr, ng, nb)) <= 10:
                                visited[ny][nx] = True
                                cq.append((nx, ny))
                if not in_core and len(comp) <= 2200:
                    for px_x, px_y in comp:
                        bg[px_y][px_x] = True

    # Apply transparency + smooth anti-aliased edge feathering (reduce white halo)
    for y in range(h):
        for x in range(w):
            if bg[y][x]:
                px[x, y] = (0, 0, 0, 0)
            else:
                near_bg = False
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h and bg[ny][nx]:
                        near_bg = True
                        break
                if near_bg:
                    r, g, b, a = px[x, y]
                    lum = (r + g + b) / 3.0
                    if lum > 205 and (max(r, g, b) - min(r, g, b)) < 26:
                        alpha_scale = max(0.25, 1.0 - (lum - 205.0) / 55.0)
                        px[x, y] = (int(r * 0.9), int(g * 0.9), int(b * 0.95), int(a * alpha_scale))

    bbox = rgba.getbbox()
    if bbox:
        rgba = rgba.crop((max(0, bbox[0] - 4), max(0, bbox[1] - 4), min(w, bbox[2] + 4), min(h, bbox[3] + 4)))
    return rgba


def _draw_four_point_star(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, fill, outline=None) -> None:
    inner = r * 0.28
    pts = [
        (cx, cy - r),
        (cx + inner, cy - inner),
        (cx + r, cy),
        (cx + inner, cy + inner),
        (cx, cy + r),
        (cx - inner, cy + inner),
        (cx - r, cy),
        (cx - inner, cy - inner),
    ]
    draw.polygon(pts, fill=fill, outline=outline)


def make_excited_variant(normal_img: Image.Image) -> Image.Image:
    base = normal_img.copy()
    w, h = base.size
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)

    stars = [
        (int(w * 0.12), int(h * 0.16), 13, (253, 224, 71, 235)),
        (int(w * 0.88), int(h * 0.14), 15, (244, 114, 182, 235)),
        (int(w * 0.08), int(h * 0.56), 10, (192, 132, 252, 230)),
        (int(w * 0.92), int(h * 0.52), 11, (253, 224, 71, 230)),
        (int(w * 0.24), int(h * 0.08), 8, (255, 255, 255, 230)),
        (int(w * 0.78), int(h * 0.72), 9, (244, 114, 182, 220)),
    ]
    for sx, sy, sr, col in stars:
        # Soft outer glow
        gd.ellipse((sx - sr * 1.4, sy - sr * 1.4, sx + sr * 1.4, sy + sr * 1.4), fill=(col[0], col[1], col[2], 70))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=4))
    gd = ImageDraw.Draw(glow)
    for sx, sy, sr, col in stars:
        _draw_four_point_star(gd, sx, sy, sr, fill=col, outline=(255, 255, 255, 220))

    return Image.alpha_composite(base, glow)


def make_english_variant(normal_img: Image.Image) -> Image.Image:
    base = normal_img.copy()
    w, h = base.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)

    # Cyan-violet floating star + supersampled EN starlight badge on bottom-right
    _draw_four_point_star(od, w * 0.87, h * 0.15, 13, fill=(125, 211, 252, 235), outline=(255, 255, 255, 220))
    scale = 2
    badge_w, badge_h = 54, 24
    badge_img = Image.new("RGBA", (badge_w * scale, badge_h * scale), (0, 0, 0, 0))
    bd = ImageDraw.Draw(badge_img)
    bd.rounded_rectangle(
        (2, 2, badge_w * scale - 3, badge_h * scale - 3),
        radius=12 * scale,
        fill=(79, 70, 229, 235),
        outline=(253, 224, 71, 240),
        width=3,
    )
    try:
        font = ImageFont.truetype("msyhbd.ttc", 13 * scale)
    except Exception:
        font = ImageFont.load_default()
    tb = bd.textbbox((0, 0), "EN", font=font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    tx = (badge_w * scale - tw) / 2 - tb[0]
    ty = (badge_h * scale - th) / 2 - tb[1]
    bd.text((tx, ty), "EN", fill=(255, 255, 255, 255), font=font)
    badge_small = badge_img.resize((badge_w, badge_h), Image.Resampling.LANCZOS)
    overlay.paste(badge_small, (w - badge_w - 10, h - badge_h - 16), badge_small)
    return Image.alpha_composite(base, overlay)


def make_avatar(full_cutout: Image.Image, size: int = 128) -> Image.Image:
    w, h = full_cutout.size
    # Crop centered on cat ears + heterochromia face + hair
    cx = int(w * 0.50)
    cy = int(h * 0.18)
    half = int(min(w, h) * 0.25)
    x0 = max(0, cx - half)
    y0 = max(0, cy - half)
    x1 = min(w, x0 + half * 2)
    y1 = min(h, y0 + half * 2)
    face = full_cutout.crop((x0, y0, x1, y1)).resize((size, size), Image.Resampling.LANCZOS)

    # Rich cosmic pink-violet gradient circle backdrop
    bg = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bpx = bg.load()
    for y in range(size):
        t = y / max(1, size - 1)
        r = int(34 + t * 54)
        g = int(24 + t * 18)
        b = int(78 + t * 62)
        for x in range(size):
            bpx[x, y] = (r, g, b, 255)
    bd = ImageDraw.Draw(bg)
    _draw_four_point_star(bd, size * 0.18, size * 0.22, 6, fill=(253, 224, 71, 210))
    _draw_four_point_star(bd, size * 0.84, size * 0.78, 5, fill=(125, 211, 252, 210))

    composed = Image.alpha_composite(bg, face)
    mask = Image.new("L", (size * 2, size * 2), 0)
    md = ImageDraw.Draw(mask)
    md.ellipse((2, 2, size * 2 - 2, size * 2 - 2), fill=255)
    mask = mask.resize((size, size), Image.Resampling.LANCZOS)

    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(composed, (0, 0), mask)
    return out


def _extract_face_portrait(
    full_cutout: Image.Image,
    x0_r: float,
    x1_r: float,
    y0_r: float,
    y1_r: float,
    target_h: int,
    feather_cap: int,
    feather_div: int,
) -> Image.Image:
    """Shared catgirl head/bust crop, resize, and left-edge feathering helper."""
    fw, fh = full_cutout.size
    x0 = max(0, int(fw * x0_r))
    x1 = min(fw, int(fw * x1_r))
    y0 = max(0, int(fh * y0_r))
    y1 = min(fh, int(fh * y1_r))

    portrait = full_cutout.crop((x0, y0, x1, y1))
    scale = target_h / max(1, portrait.height)
    pw = max(1, int(round(portrait.width * scale)))
    ph = max(1, int(round(portrait.height * scale)))
    portrait = portrait.resize((pw, ph), Image.Resampling.LANCZOS)

    ppx = portrait.load()
    feather_w = min(feather_cap, pw // feather_div)
    for py in range(ph):
        for px_x in range(feather_w):
            r, g, b, a = ppx[px_x, py]
            if a > 0:
                ppx[px_x, py] = (r, g, b, int(a * (px_x / float(max(1, feather_w)))))
    return portrait


def make_status_bg(full_cutout: Image.Image, width: int = 276, height: int = 156) -> Image.Image:
    """Create 2x Sogou-style compact status backdrop with large catgirl face closeup filling right side."""
    bg = Image.new("RGBA", (width, height), (0, 0, 0, 255))
    px = bg.load()
    for y in range(height):
        ty = y / max(1, height - 1)
        for x in range(width):
            tx = x / max(1, width - 1)
            # Soft dreamy lavender-periwinkle gradient matching Sogou figure 2
            r = int(122 - tx * 48 + ty * 26)
            g = int(134 - tx * 66 + (1 - ty) * 16)
            b = int(206 - tx * 42 + ty * 18)
            px[x, y] = (max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)), 255)

    portrait = _extract_face_portrait(full_cutout, 0.27, 0.72, 0.025, 0.315, int(round(height * 1.06)), 28, 5)
    paste_x = width - portrait.width + 10
    paste_y = -2
    bg.alpha_composite(portrait, (paste_x, paste_y))
    return bg


def make_status_bg_dark(full_cutout: Image.Image, width: int = 276, height: int = 156) -> Image.Image:
    """Create 2x cosmic midnight violet-indigo status backdrop with luminous catgirl closeup."""
    bg = Image.new("RGBA", (width, height), (0, 0, 0, 255))
    px = bg.load()
    aura_cx, aura_cy = width * 0.72, height * 0.48
    max_dist = width * 0.45
    for y in range(height):
        ty = y / max(1, height - 1)
        for x in range(width):
            tx = x / max(1, width - 1)
            r = 24.0 + tx * 18.0 + ty * 6.0
            g = 20.0 + tx * 8.0 + (1.0 - ty) * 6.0
            b = 52.0 + tx * 26.0 + ty * 8.0
            dist = math.hypot(x - aura_cx, y - aura_cy)
            if dist < max_dist:
                glow = ((1.0 - dist / max_dist) ** 2) * 0.85
                r += 58.0 * glow
                g += 34.0 * glow
                b += 84.0 * glow
            px[x, y] = (max(0, min(255, int(r))), max(0, min(255, int(g))), max(0, min(255, int(b))), 255)

    portrait = _extract_face_portrait(full_cutout, 0.27, 0.72, 0.025, 0.315, int(round(height * 1.06)), 28, 5)
    paste_x = width - portrait.width + 10
    paste_y = -2
    bg.alpha_composite(portrait, (paste_x, paste_y))
    return bg


def make_cand_portrait(full_cutout: Image.Image, size: int = 200) -> Image.Image:
    """Create 2x candidate window right-side portrait seamlessly cropped on catgirl face."""
    bg = Image.new("RGBA", (size, size), (0, 0, 0, 255))
    px = bg.load()
    for y in range(size):
        ty = y / max(1, size - 1)
        for x in range(size):
            tx = x / max(1, size - 1)
            r = int(146 - tx * 52 + ty * 24)
            g = int(158 - tx * 72 + (1 - ty) * 14)
            b = int(226 - tx * 36 + ty * 14)
            px[x, y] = (max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)), 255)

    portrait = _extract_face_portrait(full_cutout, 0.30, 0.70, 0.025, 0.325, int(round(size * 1.06)), 10, 10)
    paste_x = (size - portrait.width) // 2 - 2
    paste_y = -2
    bg.alpha_composite(portrait, (paste_x, paste_y))
    return bg


def make_cand_portrait_dark(full_cutout: Image.Image, size: int = 200) -> Image.Image:
    """Create 2x cosmic midnight purple-indigo candidate portrait with soft nebula aura."""
    bg = Image.new("RGBA", (size, size), (0, 0, 0, 255))
    px = bg.load()
    aura_cx, aura_cy = size * 0.52, size * 0.48
    max_dist = size * 0.62
    for y in range(size):
        ty = y / max(1, size - 1)
        for x in range(size):
            tx = x / max(1, size - 1)
            r = 38.0 - tx * 14.0 + ty * 6.0
            g = 30.0 - tx * 12.0 + (1.0 - ty) * 4.0
            b = 76.0 - tx * 24.0 + ty * 8.0
            dist = math.hypot(x - aura_cx, y - aura_cy)
            if dist < max_dist:
                glow = ((1.0 - dist / max_dist) ** 2) * 0.90
                r += 66.0 * glow
                g += 38.0 * glow
                b += 92.0 * glow
            px[x, y] = (max(0, min(255, int(r))), max(0, min(255, int(g))), max(0, min(255, int(b))), 255)

    portrait = _extract_face_portrait(full_cutout, 0.30, 0.70, 0.025, 0.325, int(round(size * 1.06)), 10, 10)
    paste_x = (size - portrait.width) // 2 - 2
    paste_y = -2
    bg.alpha_composite(portrait, (paste_x, paste_y))
    return bg


def process_chibi_peek(src_path: str, target_h: int = 120) -> Image.Image:
    """Cut out the peeking chibi catgirl cleanly on white and resize to 2x retina sprite."""
    os.makedirs(SPRITE_OUT_DIR, exist_ok=True)
    if os.path.abspath(src_path) != os.path.abspath(CHIBI_SOURCE_COPY):
        shutil.copy2(src_path, CHIBI_SOURCE_COPY)

    img = Image.open(CHIBI_SOURCE_COPY)
    cutout = remove_outer_white_bg(img)
    bbox = cutout.getbbox()
    if bbox:
        cutout = cutout.crop(bbox)
    cw, ch = cutout.size
    out_w = max(1, int(round(cw * (target_h / max(1, ch)))))
    chibi = cutout.resize((out_w, target_h), Image.Resampling.LANCZOS)
    out_path = os.path.join(SPRITE_OUT_DIR, "gemini_chibi_peek.png")
    chibi.save(out_path, "PNG")
    return chibi


def process(src_path: str) -> None:
    os.makedirs(SPRITE_OUT_DIR, exist_ok=True)
    if os.path.abspath(src_path) != os.path.abspath(SOURCE_COPY):
        shutil.copy2(src_path, SOURCE_COPY)

    img = Image.open(SOURCE_COPY)
    full_cutout = remove_outer_white_bg(img)
    fw, fh = full_cutout.size

    # Half-body / above-thigh break-out crop (keep cat ears, floating stars, skirt upper)
    crop_h = int(fh * 0.65)
    half_body = full_cutout.crop((0, 0, fw, crop_h)).copy()

    # Smooth bottom 18px linear alpha feathering
    hw, hh = half_body.size
    hpx = half_body.load()
    fade_h = min(20, hh // 10)
    for y in range(hh - fade_h, hh):
        ratio = max(0.0, (hh - 1 - y) / float(max(1, fade_h)))
        for x in range(hw):
            r, g, b, a = hpx[x, y]
            if a > 0:
                hpx[x, y] = (r, g, b, int(a * ratio))

    # Resize to target height 300px for crisp high-DPI break-out rendering
    target_h = 300
    target_w = max(1, int(round(hw * (target_h / hh))))
    normal_img = half_body.resize((target_w, target_h), Image.Resampling.LANCZOS)

    excited_img = make_excited_variant(normal_img)
    english_img = make_english_variant(normal_img)

    normal_img.save(os.path.join(SPRITE_OUT_DIR, "gemini_normal.png"), "PNG")
    excited_img.save(os.path.join(SPRITE_OUT_DIR, "gemini_excited.png"), "PNG")
    english_img.save(os.path.join(SPRITE_OUT_DIR, "gemini_english.png"), "PNG")

    avatar_128 = make_avatar(full_cutout, size=128)
    avatar_128.save(os.path.join(SPRITE_OUT_DIR, "gemini_avatar.png"), "PNG")

    avatar_256 = make_avatar(full_cutout, size=256)
    avatar_256.save(
        ICO_OUT_PATH,
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )

    status_bg = make_status_bg(full_cutout, width=276, height=156)
    status_bg.save(os.path.join(SPRITE_OUT_DIR, "gemini_status_bg.png"), "PNG")

    status_bg_dark = make_status_bg_dark(full_cutout, width=276, height=156)
    status_bg_dark.save(os.path.join(SPRITE_OUT_DIR, "gemini_status_bg_dark.png"), "PNG")

    cand_portrait = make_cand_portrait(full_cutout, size=200)
    cand_portrait.save(os.path.join(SPRITE_OUT_DIR, "gemini_cand_portrait.png"), "PNG")

    cand_portrait_dark = make_cand_portrait_dark(full_cutout, size=200)
    cand_portrait_dark.save(os.path.join(SPRITE_OUT_DIR, "gemini_cand_portrait_dark.png"), "PNG")

    chibi_info = ""
    if os.path.exists(CHIBI_SOURCE_COPY):
        chibi = process_chibi_peek(CHIBI_SOURCE_COPY)
        chibi_info = f", chibi_peek={chibi.size}"

    print(
        f"Processed catgirl skin: normal={normal_img.size}, avatar={avatar_128.size}, "
        f"status_bg={status_bg.size}, cand_portrait={cand_portrait.size}, "
        f"status_bg_dark={status_bg_dark.size}, cand_portrait_dark={cand_portrait_dark.size}{chibi_info}"
    )


if __name__ == "__main__":
    import sys

    src = sys.argv[1] if len(sys.argv) > 1 else SOURCE_COPY
    process(src)
