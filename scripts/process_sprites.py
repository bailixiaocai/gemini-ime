"""Process generated Gemini-chan raw images into clean transparent RGBA PNG sprites and multi-size ICO."""

import os
from collections import deque
from PIL import Image, ImageDraw

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPRITE_OUT_DIR = os.path.join(ROOT_DIR, "assets", "sprites")
ICO_OUT_PATH = os.path.join(ROOT_DIR, "assets", "gemini.ico")


def _is_chroma_green(r: int, g: int, b: int, tol: int = 60) -> bool:
    """Detect pure/near chroma-key green background pixels safely without touching blue/purple."""
    if g < 110:
        return False
    return (g - r >= tol) and (g - b >= tol)


def chroma_key_floodfill(img: Image.Image) -> Image.Image:
    """Remove outer and enclosed #00FF00 background pockets, with edge despill."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    px = rgba.load()

    bg = [[False] * w for _ in range(h)]
    q: deque[tuple[int, int]] = deque()

    # Seed from all 4 borders AND strong chroma-green interior pockets
    for y in range(h):
        for x in range(w):
            r, g, b, _ = px[x, y]
            is_border = x == 0 or x == w - 1 or y == 0 or y == h - 1
            if (is_border and _is_chroma_green(r, g, b, tol=55)) or _is_chroma_green(r, g, b, tol=65):
                bg[y][x] = True
                q.append((x, y))

    # Flood-fill connected anti-aliased green fringe
    while q:
        cx, cy = q.popleft()
        for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
            if 0 <= nx < w and 0 <= ny < h and not bg[ny][nx]:
                r, g, b, _ = px[nx, ny]
                if (
                    (g > 90 and (g - r >= 38) and (g - b >= 38))
                    or (g > 150 and g > r * 1.32 and g > b * 1.32)
                    or (g > 45 and g > r * 1.22 and g > b * 1.22)
                ):
                    bg[ny][nx] = True
                    q.append((nx, ny))

    # Apply transparency + green spill suppression on 1-2px border around background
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
                    max_rb = max(r, b)
                    if g > max_rb:
                        spill = g - max_rb
                        new_g = max_rb
                        fade = max(0.30, 1.0 - spill / 170.0)
                        px[x, y] = (r, new_g, b, int(a * fade))

    # Trim transparent margins with tiny 4px padding
    bbox = rgba.getbbox()
    if bbox:
        x0 = max(0, bbox[0] - 4)
        y0 = max(0, bbox[1] - 4)
        x1 = min(w, bbox[2] + 4)
        y1 = min(h, bbox[3] + 4)
        rgba = rgba.crop((x0, y0, x1, y1))
    return rgba


def resize_to_height(img: Image.Image, target_h: int = 240) -> Image.Image:
    w, h = img.size
    if h <= 0:
        return img
    target_w = max(1, int(round(w * (target_h / h))))
    return img.resize((target_w, target_h), Image.Resampling.LANCZOS)


def make_circular_avatar(img: Image.Image, size: int = 128) -> Image.Image:
    """Crop focused upper-body portrait and mask cleanly to a circle."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    # Focus on head + hairpin + face in upper-center region
    x0 = int(w * 0.14)
    y0 = int(h * 0.04)
    side = int(min(w, h) * 0.72)
    cropped = rgba.crop((x0, y0, x0 + side, y0 + side)).resize(
        (size, size), Image.Resampling.LANCZOS
    )
    mask = Image.new("L", (size * 2, size * 2), 0)
    draw = ImageDraw.Draw(mask)
    draw.ellipse((2, 2, size * 2 - 2, size * 2 - 2), fill=255)
    mask = mask.resize((size, size), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(cropped, (0, 0), mask)
    return out


def process_all(raw_paths: dict[str, str]) -> None:
    os.makedirs(SPRITE_OUT_DIR, exist_ok=True)
    for state in ("normal", "excited", "english"):
        src = raw_paths.get(state, "")
        if not src or not os.path.exists(src):
            raise FileNotFoundError(f"Missing raw sprite for {state}: {src}")
        img = Image.open(src)
        keyed = chroma_key_floodfill(img)
        resized = resize_to_height(keyed, target_h=240)
        out_path = os.path.join(SPRITE_OUT_DIR, f"gemini_{state}.png")
        resized.save(out_path, "PNG")
        print(f"Saved {out_path} ({resized.size})")

    avatar_src = raw_paths.get("avatar", "")
    if not avatar_src or not os.path.exists(avatar_src):
        raise FileNotFoundError(f"Missing raw avatar: {avatar_src}")
    av_img = Image.open(avatar_src)
    avatar_128 = make_circular_avatar(av_img, size=128)
    av_out = os.path.join(SPRITE_OUT_DIR, "gemini_avatar.png")
    avatar_128.save(av_out, "PNG")
    print(f"Saved {av_out} ({avatar_128.size})")

    avatar_256 = make_circular_avatar(av_img, size=256)
    avatar_256.save(
        ICO_OUT_PATH,
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Saved {ICO_OUT_PATH}")


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 5:
        print("Usage: python process_sprites.py <normal> <excited> <english> <avatar>")
        sys.exit(1)
    process_all(
        {
            "normal": sys.argv[1],
            "excited": sys.argv[2],
            "english": sys.argv[3],
            "avatar": sys.argv[4],
        }
    )
