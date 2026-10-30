#!/usr/bin/env python3
"""
Make colour PNG images of whole MER tiles from the per-band BGSUB mosaics.

All MER bands of a tile share one 0.1"/px pixel grid, so no reprojection is needed.
Colours use astropy's Lupton asinh mapping with fixed cuts (no per-tile percentiles),
so adjacent tiles match and the outputs can be stitched into one HiPS by hipsgen.

Presets:
    nisp     R=NIR-H, G=NIR-J, B=NIR-Y (default; same PSF in all three bands)
    vis-lum  hue/saturation from the nisp image, brightness from VIS
    hjvis    R=NIR-H, G=NIR-J, B=VIS

Outputs per tile and preset, in --out:
    EUC_MER_COLOR-<PRESET>_TILE<id>.png         full resolution RGBA, north up
    EUC_MER_COLOR-<PRESET>_TILE<id>.hhh         WCS header text for hipsgen
    EUC_MER_COLOR-<PRESET>_TILE<id>_lowres.png  downsampled RGBA for the standard view

Every PNG carries its WCS twice: as a "FITS_HEADER" text chunk (read back with
read_png_header) and as AVM tags when pyavm is installed.

Usage:
    python make_mer_color_tiles.py --config config.ini --tiles 102023979 --out color_tiles/
    python make_mer_color_tiles.py --mosaic-dir /path/DpdMerBksMosaic --all --preset nisp vis-lum --out color_tiles/

Each tile reads three or four 19200x19200 float32 mosaics (~1.5 GB each); give the
batch job ~10 GB of memory.
"""

import argparse
import configparser
import glob
import os
import re
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from astropy.visualization import AsinhStretch, ImageNormalize, make_lupton_rgb
from astropy.wcs import WCS
from PIL import Image, PngImagePlugin

Image.MAX_IMAGE_PIXELS = None

FILE_PATTERN = "EUC_MER_BGSUB-MOSAIC-{band}_TILE{tile}*.fits*"
HEADER_KEY = "FITS_HEADER"
REF_BAND = "VIS"

# Lupton parameters from M. Kluge's get_jpgs.py, in the native MER units
# (NIR in ELECTRON/s, VIS in ADU/s). VIS is rescaled to NIR-H units by the
# MAGZERO difference (or --vis-scale) before it enters a NIR colour mix.
NISP_LUPTON = dict(stretch=10.0, Q=6.0, minimum=-1.0)
VIS_NORM = dict(vmin=-0.006, vmax=0.15)

PRESETS = {
    "nisp": dict(bands=("NIR-H", "NIR-J", "NIR-Y"), weights=(1.0, 1.0, 1.5), saturation=1.3),
    "hjvis": dict(bands=("NIR-H", "NIR-J", "VIS"), weights=(1.0, 1.0, 1.0), saturation=1.3),
    "vis-lum": dict(
        bands=("NIR-H", "NIR-J", "NIR-Y"),
        weights=(1.0, 1.0, 1.5),
        saturation=1.3,
        luminance="VIS",
    ),
}

_TIMESTAMP_RE = re.compile(r"_(\d{8}T\d{6}(?:\.\d+)?)Z")
_TILE_RE = re.compile(r"_TILE(\d+)")


def output_stem(preset, tile):
    return f"EUC_MER_COLOR-{preset.upper()}_TILE{tile}"


def find_band_file(mosaic_dir, band, tile):
    """Newest mosaic file of one band for one tile, searching mosaic_dir and its subdirs."""
    pattern = FILE_PATTERN.format(band=band, tile=tile)
    files = glob.glob(os.path.join(mosaic_dir, pattern))
    if not files:
        files = glob.glob(os.path.join(mosaic_dir, "*", pattern))
    if not files:
        return None

    def _stamp(path):
        m = _TIMESTAMP_RE.search(os.path.basename(path))
        return m.group(1) if m else ""

    return max(files, key=lambda p: (_stamp(p), os.path.basename(p)))


def discover_tiles(mosaic_dir):
    """Tile IDs that have a VIS mosaic."""
    pattern = FILE_PATTERN.format(band=REF_BAND, tile="")
    files = glob.glob(os.path.join(mosaic_dir, pattern))
    files += glob.glob(os.path.join(mosaic_dir, "*", pattern))
    tiles = set()
    for f in files:
        m = _TILE_RE.search(os.path.basename(f))
        if m:
            tiles.add(int(m.group(1)))
    return sorted(tiles)


def compact_header(header, shape):
    """WCS-only header for an image of the given (ny, nx) shape."""
    out = fits.Header()
    out["NAXIS"] = 2
    out["NAXIS1"] = shape[1]
    out["NAXIS2"] = shape[0]
    out.extend(WCS(header).celestial.to_header(), update=True)
    return out


def scale_header(header, factor, shape):
    """Header of an image downsampled by an integer factor to the given (ny, nx) shape."""
    out = header.copy()
    out["NAXIS1"] = shape[1]
    out["NAXIS2"] = shape[0]
    for axis in (1, 2):
        out[f"CRPIX{axis}"] = (header[f"CRPIX{axis}"] - 0.5) / factor + 0.5
    cd_keys = [k for k in ("CD1_1", "CD1_2", "CD2_1", "CD2_2") if k in header]
    if cd_keys:
        for k in cd_keys:
            out[k] = header[k] * factor
    else:
        for axis in (1, 2):
            out[f"CDELT{axis}"] = header.get(f"CDELT{axis}", 1.0) * factor
    return out


def vis_to_nir_scale(vis_header, nir_header):
    """Factor converting VIS ADU/s into NIR-H e/s flux units from the MAGZERO keywords."""
    zp_vis = vis_header.get("MAGZERO")
    zp_nir = nir_header.get("MAGZERO")
    if zp_vis is None or zp_nir is None:
        return None
    return 10.0 ** (0.4 * (float(zp_nir) - float(zp_vis)))


def _boost_saturation(rgb_uint8, saturation):
    """Scale HSV saturation, keeping hue and value (each channel moves away from the max)."""
    if saturation == 1.0:
        return rgb_uint8
    rgb = rgb_uint8.astype(np.float64) / 255.0
    v = rgb.max(axis=-1, keepdims=True)
    s = np.where(v > 0, 1.0 - rgb.min(axis=-1, keepdims=True) / np.where(v > 0, v, 1.0), 0.0)
    factor = np.where(s > 0, np.clip(s * saturation, 0, 1) / np.where(s > 0, s, 1.0), 1.0)
    return ((v - (v - rgb) * factor) * 255.0).astype(np.uint8)


def _replace_value(rgb_uint8, value):
    """Set HSV value to `value` (0..1), keeping hue and saturation."""
    rgb = rgb_uint8.astype(np.float64) / 255.0
    v = rgb.max(axis=-1)
    out = rgb * np.where(v > 0, value / np.where(v > 0, v, 1.0), 0.0)[..., None]
    grey = v == 0
    out[grey] = value[grey][:, None]
    return (np.clip(out, 0, 1) * 255.0).astype(np.uint8)


def color_strip(planes, preset, scales, luminance=None):
    """RGBA uint8 for one block of rows.

    planes: three float arrays (R, G, B bands) in native units; scales: per-plane
    factors applied before the weights; luminance: optional VIS block for vis-lum.
    Every step is per pixel, so strips can be processed independently.
    """
    spec = PRESETS[preset]
    used = [np.nan_to_num(p, nan=0.0) for p in planes]
    blank = np.all([p == 0 for p in used], axis=0)
    r, g, b = (p * s * w for p, s, w in zip(used, scales, spec["weights"]))
    rgb = make_lupton_rgb(r, g, b, **NISP_LUPTON)
    rgb = _boost_saturation(rgb, spec["saturation"])

    if luminance is not None:
        lum = np.nan_to_num(luminance, nan=0.0)
        norm = ImageNormalize(stretch=AsinhStretch(), clip=True, **VIS_NORM)
        rgb = _replace_value(rgb, np.asarray(norm(lum), dtype=float))
        blank &= lum == 0

    alpha = np.where(blank, 0, 255).astype(np.uint8)
    return np.dstack([rgb, alpha])


def make_color_image(band_data, preset, scales, strip_rows=2048):
    """Full RGBA image (FITS row order) from {band: array}, processed in row strips."""
    spec = PRESETS[preset]
    lum_band = spec.get("luminance")
    ny, nx = band_data[spec["bands"][0]].shape
    out = np.empty((ny, nx, 4), dtype=np.uint8)
    for y0 in range(0, ny, strip_rows):
        y1 = min(y0 + strip_rows, ny)
        planes = [band_data[b][y0:y1] for b in spec["bands"]]
        lum = band_data[lum_band][y0:y1] if lum_band else None
        out[y0:y1] = color_strip(planes, preset, scales, luminance=lum)
    return out


def downsample(rgba, factor):
    """Area-average an RGBA uint8 image by an integer factor (edge rows/cols dropped)."""
    ny, nx = rgba.shape[0] // factor, rgba.shape[1] // factor
    img = Image.fromarray(np.ascontiguousarray(rgba[: ny * factor, : nx * factor]))
    return np.asarray(img.resize((nx, ny), Image.Resampling.BOX))


def write_png(rgba_north_up, header, path):
    """Save RGBA with the header as a FITS_HEADER text chunk, plus AVM tags if pyavm exists."""
    info = PngImagePlugin.PngInfo()
    info.add_text(HEADER_KEY, header.tostring())
    path = Path(path)
    tmp = path.with_name(path.stem + ".tmp.png")
    Image.fromarray(np.ascontiguousarray(rgba_north_up)).save(tmp, pnginfo=info, compress_level=6)
    try:
        from pyavm import AVM
    except ImportError:
        os.replace(tmp, path)
        return False
    AVM.from_header(header).embed(str(tmp), str(path))
    tmp.unlink()
    return True


def read_png_header(path):
    """FITS header stored in a PNG written by write_png (no pixel decode)."""
    with Image.open(path) as img:
        text = img.text.get(HEADER_KEY)
    return fits.Header.fromstring(text) if text else None


def write_hhh(header, path):
    Path(path).write_text(header.tostring(sep="\n", endcard=True, padding=False) + "\n")


def _read_band(path):
    with fits.open(path, memmap=False) as hdul:
        return np.asarray(hdul[0].data, dtype=np.float32), hdul[0].header.copy()


def process_tile(
    mosaic_dir,
    tile,
    presets,
    out_dir,
    lowres_factor=10,
    vis_scale=None,
    overwrite=False,
    strip_rows=2048,
):
    todo = []
    for preset in presets:
        stem = out_dir / output_stem(preset, tile)
        if overwrite or not (
            stem.with_suffix(".png").exists() and Path(f"{stem}_lowres.png").exists()
        ):
            todo.append(preset)
    if not todo:
        print(f"Tile {tile}: outputs exist, skipping")
        return

    needed = {REF_BAND}
    for preset in todo:
        needed.update(PRESETS[preset]["bands"])
        if PRESETS[preset].get("luminance"):
            needed.add(PRESETS[preset]["luminance"])

    data, headers = {}, {}
    for band in sorted(needed):
        path = find_band_file(mosaic_dir, band, tile)
        if path is None:
            print(f"Tile {tile}: no {band} mosaic, skipping tile")
            return
        print(f"Tile {tile}: reading {os.path.basename(path)}")
        data[band], headers[band] = _read_band(path)

    if vis_scale is None and "NIR-H" in headers:
        vis_scale = vis_to_nir_scale(headers[REF_BAND], headers["NIR-H"])
        if vis_scale is None:
            vis_scale = 1.0
            print(f"Tile {tile}: no MAGZERO keywords, VIS scale 1.0 (set --vis-scale to tune)")

    header = compact_header(headers[REF_BAND], data[REF_BAND].shape)
    for preset in todo:
        scales = [vis_scale if b == REF_BAND else 1.0 for b in PRESETS[preset]["bands"]]
        rgba = make_color_image(data, preset, scales, strip_rows=strip_rows)[::-1]
        stem = out_dir / output_stem(preset, tile)
        avm = write_png(rgba, header, stem.with_suffix(".png"))
        write_hhh(header, stem.with_suffix(".hhh"))
        small = downsample(rgba[::-1], lowres_factor)[::-1]
        small_header = scale_header(header, lowres_factor, small.shape[:2])
        write_png(np.ascontiguousarray(small), small_header, f"{stem}_lowres.png")
        print(f"Tile {tile}: wrote {stem.name} ({preset}{', AVM' if avm else ''})")
        del rgba, small


def _mosaic_dir_from_config(config_path):
    cfg = configparser.ConfigParser(interpolation=configparser.ExtendedInterpolation())
    cfg.read(config_path)
    if not cfg.has_option("paths", "mosaic_dir"):
        sys.exit(f"Error: [paths] mosaic_dir is missing in {config_path}")
    return os.path.expandvars(os.path.expanduser(cfg.get("paths", "mosaic_dir").strip()))


def main():
    parser = argparse.ArgumentParser(
        description="Make colour PNGs of MER tiles for HiPS and the standard view."
    )
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--config", help="Config .ini file; reads [paths] mosaic_dir.")
    src.add_argument("--mosaic-dir", help="Directory with EUC_MER_BGSUB-MOSAIC-*.fits.gz files.")
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--tiles", nargs="+", type=int, help="MER tile IDs.")
    which.add_argument("--all", action="store_true", help="Every tile with a VIS mosaic.")
    parser.add_argument("--preset", nargs="+", choices=sorted(PRESETS), default=["nisp"])
    parser.add_argument("--out", required=True, help="Output directory.")
    parser.add_argument("--lowres-factor", type=int, default=10)
    parser.add_argument(
        "--vis-scale",
        type=float,
        default=None,
        help="VIS to NIR-H flux factor (default: from MAGZERO keywords).",
    )
    parser.add_argument("--strip-rows", type=int, default=2048)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    mosaic_dir = _mosaic_dir_from_config(args.config) if args.config else args.mosaic_dir
    if not os.path.isdir(mosaic_dir):
        sys.exit(f"Error: mosaic directory not found: {mosaic_dir}")
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    tiles = discover_tiles(mosaic_dir) if args.all else args.tiles
    print(f"{len(tiles)} tile(s), presets {', '.join(args.preset)}, output {out_dir}")
    for tile in tiles:
        process_tile(
            mosaic_dir,
            tile,
            args.preset,
            out_dir,
            lowres_factor=args.lowres_factor,
            vis_scale=args.vis_scale,
            overwrite=args.overwrite,
            strip_rows=args.strip_rows,
        )


if __name__ == "__main__":
    main()
