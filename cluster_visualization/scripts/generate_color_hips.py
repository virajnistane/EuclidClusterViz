#!/usr/bin/env python3
"""
Build one colour HiPS for Aladin from the per-tile PNGs of make_mer_color_tiles.py.

Only the full-resolution PNGs of one preset (with their .hhh WCS sidecars) are linked
into a staging directory, so hipsgen does not pick up the low-res copies or the other
presets. hipsgen then mosaics all tiles into a single PNG-tile HiPS.

Usage:
    python generate_color_hips.py --input color_tiles/ --preset nisp --config config.ini
    python generate_color_hips.py --input color_tiles/ --preset nisp --output hips_rgb/ --xmx 16g

The default hipsgen parameter is color=png (see java -jar Aladin.jar -hipsgen -man color);
override it with --hipsgen-args if needed.

After generation, set [paths] color_hips = <output_dir> in your config.ini.
"""

import argparse
import configparser
import os
import shutil
import sys
from pathlib import Path

from generate_mask_hips import (
    _find_aladin_jar,
    _fix_properties,
    _remove_fits_tiles,
    _run_hipsgen,
)
from make_mer_color_tiles import output_stem

# hipsgen -man color: color=jpeg|png sets the tile format of a colour HiPS
DEFAULT_HIPSGEN_ARGS = ("color=png",)


def select_inputs(input_dir, preset):
    """(png, hhh) pairs of the full-resolution images of one preset."""
    prefix = output_stem(preset, "")
    pairs = []
    for png in sorted(Path(input_dir).glob(f"{prefix}*.png")):
        if png.stem.endswith("_lowres") or png.stem.endswith(".tmp"):
            continue
        hhh = png.with_suffix(".hhh")
        if hhh.is_file():
            pairs.append((png, hhh))
        else:
            print(f"Warning: no .hhh header for {png.name}, skipped")
    return pairs


def stage_inputs(pairs, staging_dir):
    """Symlink the selected images and headers into a fresh staging directory."""
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True)
    for png, hhh in pairs:
        for f in (png, hhh):
            (staging_dir / f.name).symlink_to(f.resolve())
    return staging_dir


def check_output_dir(hips_out):
    """A rebuild replaces an existing HiPS; any other non-empty folder is refused."""
    if not hips_out.exists() or not any(hips_out.iterdir()):
        return
    if not (hips_out / "properties").is_file():
        sys.exit(f"Error: {hips_out} is not empty and is not a HiPS; choose another output.")
    print(f"Existing HiPS at {hips_out} will be replaced once the new one is built.")


def _output_from_config(config_path):
    cfg = configparser.ConfigParser(interpolation=configparser.ExtendedInterpolation())
    cfg.read(config_path)
    value = cfg.get("paths", "color_hips", fallback="").strip()
    if not value:
        sys.exit(f"Error: [paths] color_hips is missing or empty in {config_path}.")
    return Path(os.path.expandvars(os.path.expanduser(value)))


def main():
    parser = argparse.ArgumentParser(description="Build a colour HiPS from MER colour tile PNGs.")
    parser.add_argument(
        "--input", required=True, help="Directory written by make_mer_color_tiles.py."
    )
    parser.add_argument("--preset", default="nisp", help="Preset whose PNGs go into the HiPS.")
    out = parser.add_mutually_exclusive_group(required=True)
    out.add_argument("--config", help="Config .ini file; reads [paths] color_hips.")
    out.add_argument("--output", help="Output directory for the HiPS.")
    parser.add_argument(
        "--aladin-jar", help="Path to Aladin.jar (default: ALADIN_JAR or ./Aladin.jar)."
    )
    parser.add_argument("--order", type=int, help="HiPS order (12 is about 0.1 arcsec/px).")
    parser.add_argument("--xmx", default="8g", help="Java heap size, e.g. 16g.")
    parser.add_argument(
        "--hipsgen-args",
        nargs="*",
        default=list(DEFAULT_HIPSGEN_ARGS),
        help="Extra hipsgen key=value parameters.",
    )
    args = parser.parse_args()

    if shutil.which("java") is None:
        sys.exit("Error: 'java' not found on PATH. Install Java to run hipsgen.")
    pairs = select_inputs(args.input, args.preset)
    if not pairs:
        sys.exit(f"Error: no {output_stem(args.preset, '')}*.png with .hhh in {args.input}")

    hips_out = _output_from_config(args.config) if args.config else Path(args.output)
    hips_out = hips_out.resolve()
    if not hips_out.parent.exists():
        sys.exit(f"Error: Output parent directory does not exist: {hips_out.parent}")
    check_output_dir(hips_out)
    aladin_jar = _find_aladin_jar(args.aladin_jar)

    staging = stage_inputs(pairs, hips_out.parent / f".{hips_out.name}_input")
    extra = list(args.hipsgen_args)
    if args.order is not None:
        extra.append(f"order={args.order}")

    print(f"Inputs     : {len(pairs)} tile(s), preset {args.preset}")
    print(f"HiPS output: {hips_out}")
    print(f"Aladin.jar : {aladin_jar}")
    print()

    try:
        _run_hipsgen(
            aladin_jar,
            staging,
            hips_out,
            extra_args=extra,
            out_name=f"{hips_out.name}_tmp",
            java_opts=[f"-Xmx{args.xmx}"],
        )
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    _remove_fits_tiles(hips_out)
    _fix_properties(hips_out)

    print()
    print(f"Done. HiPS tiles at: {hips_out}")
    print(f"Set [paths] color_hips = {hips_out} in your config.ini")


if __name__ == "__main__":
    main()
