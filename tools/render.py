#!/usr/bin/env python3
"""Render localized comic pages from an original page + translation data.

Usage:
    python tools/render.py --pages <orig_dir> --data data/pages --out _work/localized
    python tools/render.py --page b01-p02 --pages _work/pages --data data/pages --out _work/localized
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FONT = ROOT / "assets" / "fonts" / "NotoSansSC-Bold.otf"

NO_LINE_START = set("，。！？；：、）》」』”’…—,.!?;:)")


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def fill_holes(mask: np.ndarray) -> np.ndarray:
    """Fill holes of a binary (0/255) component mask."""
    h, w = mask.shape
    inv = cv2.bitwise_not(mask)
    n, lab = cv2.connectedComponents(inv, connectivity=4)
    border = set(lab[0, :].tolist()) | set(lab[-1, :].tolist())
    border |= set(lab[:, 0].tolist()) | set(lab[:, -1].tolist())
    outside = np.isin(lab, [b for b in border if b != 0])
    holes = (inv > 0) & ~outside
    out = mask.copy()
    out[holes] = 255
    return out


def find_bubble_region(gray: np.ndarray, rect, dark_ink: bool):
    """Locate the bubble / caption body enclosing a text block.

    Returns (bbox, interior_mask) where interior_mask is a full-page uint8
    mask of the filled bubble interior (text holes included), or (None, None)
    when the region leaks into the page margin (caller falls back to the text
    rectangle).
    """
    h, w = gray.shape
    x0, y0, x1, y1 = rect
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    pad = 70
    wx0, wy0 = max(0, x0 - pad), max(0, y0 - pad)
    wx1, wy1 = min(w, x1 + pad), min(h, y1 + pad)
    win = gray[wy0:wy1, wx0:wx1]
    m = (win >= 170) if dark_ink else (win <= 85)
    m = m.astype(np.uint8)
    if m.max() == 0:
        return None, None
    n, lab = cv2.connectedComponents(m, connectivity=8)
    # pick the background-coloured component with the largest overlap with the
    # text rectangle (avoids enclosed letter counters and stray white specks)
    sub = lab[max(0, y0 - wy0):max(0, y1 - wy0), max(0, x0 - wx0):max(0, x1 - wx0)]
    counts = np.bincount(sub.ravel(), minlength=n).astype(np.float64)
    counts[0] = 0
    if counts.max() <= 0:
        return None, None
    seed = int(np.argmax(counts))
    comp = (lab == seed).astype(np.uint8) * 255
    if comp[0, :].any() or comp[-1, :].any() or comp[:, 0].any() or comp[:, -1].any():
        return None, None  # leaked into the page margin
    interior = fill_holes(comp)
    ys, xs = np.where(interior > 0)
    if len(xs) == 0:
        return None, None
    bx0, by0, bx1, by1 = int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())
    if (bx1 - bx0 + 1) * (by1 - by0 + 1) > 0.22 * h * w:
        return None, None
    # isolate the bubble body from its tail
    dist = cv2.distanceTransform((interior > 0).astype(np.uint8), cv2.DIST_L2, 5)
    core = (dist >= 11).astype(np.uint8)
    if core.max() == 0:
        region = (wx0 + bx0, wy0 + by0, wx0 + bx1 + 1, wy0 + by1 + 1)
    else:
        n2, lab2 = cv2.connectedComponents(core, connectivity=8)
        seed2 = lab2[cy - wy0, cx - wx0]
        if seed2 == 0:
            sizes = np.bincount(lab2.ravel(), minlength=n2)
            sizes[0] = 0
            seed2 = int(np.argmax(sizes))
        cy2, cx2 = np.where(lab2 == seed2)
        if len(cx2) == 0:
            region = (wx0 + bx0, wy0 + by0, wx0 + bx1 + 1, wy0 + by1 + 1)
        else:
            t = 11
            rx0, ry0 = max(bx0, int(cx2.min()) - t), max(by0, int(cy2.min()) - t)
            rx1, ry1 = min(bx1, int(cx2.max()) + t), min(by1, int(cy2.max()) + t)
            region = (wx0 + rx0, wy0 + ry0, wx0 + rx1 + 1, wy0 + ry1 + 1)
    full = np.zeros_like(gray, dtype=np.uint8)
    full[wy0:wy1, wx0:wx1] = interior
    return region, full


def tokenize(text: str):
    return re.findall(r"[A-Za-z0-9]+|\s+|.", text)


def _wrap_para(text: str, font: ImageFont.FreeTypeFont, max_w: float):
    lines: list[str] = []
    cur = ""
    for tok in tokenize(text):
        if tok.isspace():
            if cur and not cur.endswith(" "):
                cur += " "
            continue
        trial = cur + tok
        if not cur or font.getlength(trial) <= max_w:
            cur = trial
            continue
        if tok in NO_LINE_START:
            cur = trial  # let trailing punctuation overflow a little
            continue
        lines.append(cur.rstrip())
        cur = tok
    if cur.strip():
        lines.append(cur.rstrip())
    # merge lines that ended up with only closing punctuation
    merged: list[str] = []
    for ln in lines:
        if merged and ln and ln[0] in NO_LINE_START:
            merged[-1] += ln
        else:
            merged.append(ln)
    return merged


def wrap_text(text: str, font: ImageFont.FreeTypeFont, max_w: float):
    lines: list[str] = []
    for para in text.split("\n"):
        if para == "":
            lines.append("")
        else:
            lines.extend(_wrap_para(para, font, max_w))
    return lines


def draw_block(draw: ImageDraw.ImageDraw, blk, region, font_path: Path):
    x0, y0, x1, y1 = region
    pad = int(blk.get("pad", 6))
    avail_w = max(8, (x1 - x0) - 2 * pad)
    avail_h = max(8, (y1 - y0) - 2 * pad)
    text = blk["zh"]
    ink = hex_to_rgb(blk.get("ink", "#000000"))
    max_size = int(blk.get("max_size", 40))
    min_size = int(blk.get("min_size", 9))
    line_gap = float(blk.get("line_gap", 0.12))
    chosen = None
    for size in range(max_size, min_size - 1, -1):
        font = ImageFont.truetype(str(font_path), size)
        lines = wrap_text(text, font, avail_w)
        lh = int(round(size * (1 + line_gap)))
        total_h = lh * len(lines) - int(round(size * line_gap))
        widest = max((font.getlength(s) for s in lines), default=0)
        if total_h <= avail_h and widest <= avail_w + 0.01:
            chosen = (font, lines, lh, total_h, size)
            break
    if chosen is None:
        size = min_size
        font = ImageFont.truetype(str(font_path), size)
        lines = wrap_text(text, font, avail_w)
        lh = int(round(size * (1 + line_gap)))
        total_h = lh * len(lines) - int(round(size * line_gap))
        chosen = (font, lines, lh, total_h, size)
    font, lines, lh, total_h, size = chosen

    cx = x0 + (x1 - x0) / 2
    cy = y0 + (y1 - y0) / 2
    top = cy - total_h / 2
    stroke = int(blk.get("stroke", 0))
    stroke_fill = hex_to_rgb(blk.get("stroke_color", "#ffffff"))
    align = blk.get("align", "center")

    if abs(float(blk.get("angle", 0))) > 0.01:
        layer = Image.new("RGBA", (x1 - x0 + 40, y1 - y0 + 40), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        for i, ln in enumerate(lines):
            lw = font.getlength(ln)
            if align == "left":
                lx = pad
            elif align == "right":
                lx = layer.width - pad - lw
            else:
                lx = (layer.width - lw) / 2
            ld.text((lx, pad + i * lh), ln, font=font, fill=ink + (255,), stroke_width=stroke,
                    stroke_fill=stroke_fill + (255,))
        layer = layer.rotate(float(blk["angle"]), expand=True, resample=Image.BICUBIC)
        return layer, (int(cx - layer.width / 2), int(cy - layer.height / 2))

    for i, ln in enumerate(lines):
        lw = font.getlength(ln)
        if align == "left":
            lx = x0 + pad
        elif align == "right":
            lx = x1 - pad - lw
        else:
            lx = cx - lw / 2
        draw.text((lx, top + i * lh), ln, font=font, fill=ink, stroke_width=stroke,
                  stroke_fill=stroke_fill)
    return None, None


def render_page(src_path: Path, page: dict, out_path: Path, font_path: Path | None = None):
    font_path = font_path or DEFAULT_FONT
    img = Image.open(src_path).convert("RGB")
    arr = np.asarray(img).copy()
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)

    regions = []
    for blk in page.get("blocks", []):
        zh = blk.get("zh", "")
        if not zh:
            continue
        ink_is_dark = hex_to_rgb(blk.get("ink", "#000000")) != (255, 255, 255)
        bg = hex_to_rgb(blk.get("bg", "#ffffff" if ink_is_dark else "#000000"))
        rect = [int(v) for v in blk["rect"]]
        region, interior = find_bubble_region(gray, rect, ink_is_dark)
        if interior is not None:
            arr[interior > 0] = bg
        else:
            # leaked page margin or art: wipe the text rectangle instead
            wp = int(blk.get("wipe_pad", 4))
            h, w = gray.shape
            rx0, ry0 = max(0, rect[0] - wp), max(0, rect[1] - wp - 10)
            rx1, ry1 = min(w, rect[2] + wp), min(h, rect[3] + wp + 6)
            arr[ry0:ry1, rx0:rx1] = bg
            for poly in blk.get("wipe", []):
                cv2.fillPoly(arr, [np.array(poly, dtype=np.int32)], bg)
            region = [rect[0] - 2, rect[1] - 2, rect[2] + 2, rect[3] + 2]
        regions.append((blk, region))
        gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)

    canvas = Image.fromarray(arr)
    draw = ImageDraw.Draw(canvas)
    for blk, region in regions:
        layer, pos = draw_block(draw, blk, region, font_path)
        if layer is not None:
            canvas.paste(layer, pos, layer)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, "PNG", optimize=True)
    return out_path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", required=True, help="directory with original page PNGs")
    ap.add_argument("--data", required=True, help="directory with per-page JSON")
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--page", help="single page id (optional)")
    ap.add_argument("--font", help="override font path")
    args = ap.parse_args(argv)

    pages_dir = Path(args.pages)
    data_dir = Path(args.data)
    out_dir = Path(args.out)
    font_path = Path(args.font) if args.font else DEFAULT_FONT
    ids = [args.page] if args.page else sorted(p.stem for p in data_dir.glob("*.json"))
    done = 0
    for pid in ids:
        data_file = data_dir / f"{pid}.json"
        if not data_file.exists():
            print(f"skip (no data): {pid}")
            continue
        page = json.loads(data_file.read_text(encoding="utf-8"))
        src = pages_dir / (page.get("image") or f"{pid}.png")
        if not src.exists():
            print(f"skip (no image): {src}")
            continue
        render_page(src, page, out_dir / f"{pid}.png", font_path)
        done += 1
    print(f"rendered {done} page(s) -> {out_dir}")


if __name__ == "__main__":
    main()
