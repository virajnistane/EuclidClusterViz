#!/usr/bin/env python3
"""
Cut the full-resolution MER colour PNGs into pieces for hipsgen.

hipsgen cannot read part of a PNG: every time it needs a source image it decodes the
whole file, and its cache holds only a few decoded 19200x19200 tiles. Building a HiPS
from whole tiles therefore decodes each PNG dozens of times. Pieces of a few thousand
pixels are cheap to decode and many fit in the cache.

Each piece gets its own .hhh WCS header (CRPIX shifted by the piece offset). Pieces
overlap by a few pixels so hipsgen interpolation sees no gap at their borders; the
overlap holds identical pixels, which hipsgen averages. Fully transparent pieces are
skipped.

Usage:
    python split_color_tiles.py --input color_tiles/ --out color_tiles_pieces/ --preset nisp --all
    python split_color_tiles.py --input color_tiles/ --out color_tiles_pieces/ --tiles 102023979 --workers 8

Then build the HiPS from the pieces:
    python generate_color_hips.py --input color_tiles_pieces/ --preset nisp --output hips_rgb/
"""

import argparse
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, PngImagePlugin

from make_mer_color_tiles import HEADER_KEY, output_stem, read_png_header, write_hhh

# Allow decoding a whole 19200x19200 tile (PIL refuses images this large by default)
Image.MAX_IMAGE_PIXELS = None

_TILE_RE = re.compile(r"_TILE(\d+)\.png$")


def piece_bounds(size, n_pieces, overlap):
    """[(start, stop)] along one axis: n_pieces near-equal pieces, each extended by overlap."""
    edges = np.linspace(0, size, n_pieces + 1).round().astype(int)
    return [(int(a), int(min(b + overlap, size))) for a, b in zip(edges[:-1], edges[1:])]


def piece_header(header, rows, cols, ny):
    """Header of the piece at north-up PNG rows/cols of an image with ny rows."""
    out = header.copy()
    out["NAXIS1"] = cols[1] - cols[0]
    out["NAXIS2"] = rows[1] - rows[0]
    # The PNG is north-up: PNG row r is FITS row ny - 1 - r, so the piece's
    # bottom FITS row is ny - rows[1]
    out["CRPIX1"] = header["CRPIX1"] - cols[0]
    out["CRPIX2"] = header["CRPIX2"] - (ny - rows[1])
    return out


def tile_pngs(input_dir, preset, tiles=None):
    """Full-resolution PNGs of a preset, optionally limited to some tile IDs."""
    pngs = []
    for png in sorted(Path(input_dir).glob(f"{output_stem(preset, '')}*.png")):
        match = _TILE_RE.search(png.name)
        if match and (tiles is None or int(match.group(1)) in tiles):
            pngs.append(png)
    return pngs


def split_tile(png, out_dir, n_pieces=5, overlap=2, overwrite=False):
    """Write the pieces of one tile; returns the number written (0 if already done)."""
    out_dir = Path(out_dir)
    done_marker = out_dir / f"{png.stem}.split"
    if done_marker.exists() and not overwrite:
        return 0
    header = read_png_header(png)
    if header is None:
        print(f"Warning: no {HEADER_KEY} chunk in {png.name}, skipped")
        return 0

    with Image.open(png) as img:
        # convert() copies the whole tile; the PNGs are already RGBA
        rgba = np.asarray(img if img.mode == "RGBA" else img.convert("RGBA"))
    ny, nx = rgba.shape[:2]
    written = 0
    for i, rows in enumerate(piece_bounds(ny, n_pieces, overlap)):
        for j, cols in enumerate(piece_bounds(nx, n_pieces, overlap)):
            piece = rgba[rows[0] : rows[1], cols[0] : cols[1]]
            if not piece[..., 3].any():
                continue  # no data in any band
            hdr = piece_header(header, rows, cols, ny)
            stem = f"{png.stem}_P{i:02d}{j:02d}"
            info = PngImagePlugin.PngInfo()
            info.add_text(HEADER_KEY, hdr.tostring())
            # Fast compression: these are temporary hipsgen inputs
            Image.fromarray(piece).save(out_dir / f"{stem}.png", pnginfo=info, compress_level=1)
            write_hhh(hdr, out_dir / f"{stem}.hhh")
            written += 1
    done_marker.touch()
    return written


def _split_one(job):
    png, out_dir, n_pieces, overlap, overwrite = job
    try:
        return png.name, split_tile(png, out_dir, n_pieces, overlap, overwrite), None
    except Exception as exc:  # report and keep going with the other tiles
        return png.name, 0, exc


def main():
    parser = argparse.ArgumentParser(description="Cut MER colour PNGs into pieces for hipsgen.")
    parser.add_argument(
        "--input", required=True, help="Directory written by make_mer_color_tiles.py."
    )
    parser.add_argument("--out", required=True, help="Directory for the pieces.")
    parser.add_argument("--preset", default="nisp", help="Preset whose PNGs are split.")
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--tiles", nargs="+", type=int, help="MER tile IDs.")
    which.add_argument("--all", action="store_true", help="Every tile of the preset.")
    parser.add_argument(
        "--pieces", type=int, default=5, help="Pieces per side (5 gives 3840 px for MER)."
    )
    parser.add_argument("--overlap", type=int, default=2, help="Overlap between pieces in px.")
    parser.add_argument("--workers", type=int, default=1, help="Tiles split in parallel.")
    parser.add_argument("--overwrite", action="store_true", help="Split tiles already done.")
    args = parser.parse_args()

    pngs = tile_pngs(args.input, args.preset, None if args.all else set(args.tiles))
    if not pngs:
        sys.exit(f"Error: no {output_stem(args.preset, '')}*.png tiles found in {args.input}")
    Path(args.out).mkdir(parents=True, exist_ok=True)
    print(f"Splitting {len(pngs)} tile(s) into {args.pieces}x{args.pieces} pieces -> {args.out}")

    jobs = [(png, args.out, args.pieces, args.overlap, args.overwrite) for png in pngs]
    failed = 0
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for k, (name, written, error) in enumerate(pool.map(_split_one, jobs), 1):
            if error is not None:
                failed += 1
                print(f"[{k}/{len(jobs)}] {name}: FAILED: {error}")
            else:
                status = f"{written} pieces" if written else "already split"
                print(f"[{k}/{len(jobs)}] {name}: {status}")
    if failed:
        sys.exit(f"Error: {failed} tile(s) failed")


if __name__ == "__main__":
    main()
