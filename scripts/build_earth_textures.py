"""Build the cinematic Earth observation texture and seamless starfield tile.

Inputs are public NASA Blue Marble / Black Marble derivative textures mirrored in
`.cache/assets/` (see docs/DATA_SOURCES.md). Outputs:
  frontend/public/geo/earth-observation.webp
  frontend/public/geo/earth-observation.jpg   (fallback)
  frontend/public/geo/stars-tile.png
"""
from __future__ import annotations

import math
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache" / "assets"
OUT = ROOT / "frontend" / "public" / "geo"


def smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / (edge1 - edge0 + 1e-9), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def lerp(a, b, t):
    return a + (b - a) * t


def build_earth():
    blue = np.asarray(Image.open(CACHE / "earth-blue-marble.jpg").convert("RGB").resize((4096, 2048), Image.LANCZOS), dtype=np.float32) / 255.0
    night = np.asarray(Image.open(CACHE / "earth-night.jpg").convert("RGB").resize((4096, 2048), Image.LANCZOS), dtype=np.float32) / 255.0
    r, g, b = blue[..., 0], blue[..., 1], blue[..., 2]
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b

    # Ocean mask derived from the Blue Marble's blue-dominant water pixels.
    ocean = ((b > g * 1.16) & (b > r * 1.32) & (lum < 0.62)).astype(np.float32)
    ocean_img = Image.fromarray((ocean * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2.0))
    ocean = np.asarray(ocean_img, dtype=np.float32) / 255.0

    # --- Ocean: near-black abyss with restrained bathymetric teal detail.
    t_ocean = smoothstep(0.01, 0.3, lum) ** 0.9
    deep = np.array([6, 19, 38], dtype=np.float32) / 255.0
    shallow = np.array([22, 70, 104], dtype=np.float32) / 255.0
    ocean_col = deep + (shallow - deep) * t_ocean[..., None]
    ocean_col += (blue - lum[..., None]) * 0.12

    # --- Land: submarine-style cool satellite palette with delicate warm desert tone.
    t_land = np.clip(lum, 0, 1) ** 0.9
    shadow = np.array([15, 28, 42], dtype=np.float32) / 255.0
    mid = np.array([40, 80, 104], dtype=np.float32) / 255.0
    high = np.array([116, 162, 182], dtype=np.float32) / 255.0
    a = smoothstep(0.05, 0.42, t_land)[..., None]
    bb = smoothstep(0.42, 0.86, t_land)[..., None]
    land_col = shadow + (mid - shadow) * a
    land_col = land_col + (high - land_col) * bb
    chroma = blue - lum[..., None]
    land_col += chroma * 0.42
    # Warm desert accents (red/orange dominant terrain).
    warm = np.clip((r - b * 1.15) * 2.2, 0, 1)[..., None] * smoothstep(0.25, 0.6, lum)[..., None]
    land_col = land_col + (np.array([104, 88, 66], dtype=np.float32) / 255.0 - land_col) * warm * 0.5
    # Bright ice / snow gets a muted arctic blue-grey instead of pure white.
    ice = (smoothstep(0.66, 0.86, lum) * (1.0 - ocean))[..., None]
    ice_col = np.array([176, 208, 220], dtype=np.float32) / 255.0 * (0.74 + 0.26 * t_land[..., None])
    land_col = land_col + (ice_col - land_col) * ice * 0.78

    base = ocean_col * ocean[..., None] + land_col * (1.0 - ocean[..., None])

    # Fine topology contour texture (very subtle relief).
    topo = np.asarray(Image.open(CACHE / "earth-topology.png").convert("L").resize((4096, 2048), Image.LANCZOS), dtype=np.float32) / 255.0
    gy, gx = np.gradient(topo)
    relief = np.clip((gx * 0.7 + gy * 0.7) * 9.0, -0.07, 0.07)[..., None] * (1.0 - ocean[..., None])
    base = np.clip(base + relief, 0, 1)

    # --- City lights from Black Marble, softly bloomed on top of land.
    nr, ng, nb = night[..., 0], night[..., 1], night[..., 2]
    light_raw = np.clip((nr - nb * 1.08 - 0.03) * 2.6, 0, 1) * np.clip((nr - 0.14) * 3.2, 0, 1)
    light_img = Image.fromarray((np.clip(light_raw, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.9))
    lights = np.asarray(light_img, dtype=np.float32) / 255.0
    bloom_img = Image.fromarray((np.clip(light_raw * 0.85, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(7.0))
    bloom = np.asarray(bloom_img, dtype=np.float32) / 255.0
    lights = np.clip(lights * 0.95 + bloom * 0.9, 0, 1.4) * (1.0 - ocean * 0.72)
    warm_light = np.array([1.0, 0.77, 0.5], dtype=np.float32)
    core_light = np.array([1.0, 0.94, 0.84], dtype=np.float32)
    glow = lights[..., None] * lerp(warm_light, core_light, np.clip(lights[..., None] - 0.35, 0, 1))
    base = 1.0 - (1.0 - base) * (1.0 - np.clip(glow * 0.92, 0, 1))

    # Latitudinal falloff: poles sit slightly darker, equator a touch richer.
    yy = np.linspace(-1, 1, 2048, dtype=np.float32)[:, None]
    lat_falloff = 0.9 + 0.1 * np.clip(np.cos(yy * math.pi / 2), 0.0, 1.0) ** 0.7
    base = np.clip(base * lat_falloff[..., None], 0, 1)

    # Slight cinematic contrast curve.
    base = np.clip(np.clip(base, 0, 1) ** 0.86 * 1.04, 0, 1)
    img = Image.fromarray((base * 255).astype(np.uint8), mode="RGB")
    OUT.mkdir(parents=True, exist_ok=True)
    img.save(OUT / "earth-observation.jpg", quality=88, optimize=True)
    img.save(OUT / "earth-observation.webp", quality=86, method=6)
    # Small preview for documentation / tests.
    img.resize((1600, 800), Image.LANCZOS).save(ROOT / "docs" / "earth-texture-preview.jpg", quality=82)
    print("earth texture", (OUT / "earth-observation.webp").stat().st_size // 1024, "KB")


def build_stars():
    rng = random.Random(20261218)
    size = 1024
    base = Image.new("RGB", (size, size), (4, 7, 13))
    # Soft nebula clouds, wrapped for seamless tiling.
    nebula = Image.new("RGB", (size, size), (0, 0, 0))
    nd = ImageDraw.Draw(nebula)
    blobs = [
        (180, 240, 280, (10, 24, 46)),
        (820, 700, 330, (14, 18, 42)),
        (520, 120, 220, (8, 26, 38)),
        (330, 880, 260, (12, 16, 34)),
        (930, 230, 200, (8, 20, 40)),
    ]
    for cx, cy, rad, col in blobs:
        for ox in (-size, 0, size):
            for oy in (-size, 0, size):
                nd.ellipse((cx + ox - rad, cy + oy - rad, cx + ox + rad, cy + oy + rad), fill=col)
    nebula = nebula.filter(ImageFilter.GaussianBlur(90))
    base = Image.fromarray(np.clip(np.asarray(base, dtype=np.float32) + np.asarray(nebula, dtype=np.float32) * 0.85, 0, 255).astype(np.uint8))
    draw = ImageDraw.Draw(base, "RGBA")
    palette = [(214, 230, 255), (185, 214, 255), (255, 244, 226), (170, 225, 255), (255, 221, 190)]
    for i in range(1250):
        x = rng.random() * size
        y = rng.random() * size
        # Denser toward faint stars; a handful of bright anchors.
        mag = rng.random() ** 3.6
        radius = 0.35 + mag * 1.5
        alpha = int(55 + 185 * (0.25 + 0.75 * mag))
        col = rng.choice(palette)
        for ox in (-size, 0, size):
            for oy in (-size, 0, size):
                px, py = x + ox, y + oy
                if -4 < px < size + 4 and -4 < py < size + 4:
                    if radius > 1.35:
                        draw.ellipse((px - radius * 2.8, py - radius * 2.8, px + radius * 2.8, py + radius * 2.8), fill=(col[0], col[1], col[2], 18))
                    draw.ellipse((px - radius, py - radius, px + radius, py + radius), fill=(col[0], col[1], col[2], alpha))
    # A few tiny lens flares / cross glints.
    for _ in range(9):
        x, y = rng.random() * size, rng.random() * size
        col = rng.choice(palette)
        ln = rng.uniform(4.0, 9.0)
        for ox in (-size, 0, size):
            for oy in (-size, 0, size):
                px, py = x + ox, y + oy
                if 0 <= px < size and 0 <= py < size:
                    draw.line((px - ln, py, px + ln, py), fill=(col[0], col[1], col[2], 70), width=1)
                    draw.line((px, py - ln, px, py + ln), fill=(col[0], col[1], col[2], 70), width=1)
                    draw.ellipse((px - 1.5, py - 1.5, px + 1.5, py + 1.5), fill=(255, 255, 255, 235))
    OUT.mkdir(parents=True, exist_ok=True)
    base.save(OUT / "stars-tile.png", optimize=True)
    print("star tile", (OUT / "stars-tile.png").stat().st_size // 1024, "KB")


if __name__ == "__main__":
    build_earth()
    build_stars()
