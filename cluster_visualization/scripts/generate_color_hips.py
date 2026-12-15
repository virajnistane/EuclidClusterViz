#!/usr/bin/env python3
"""
Build one colour HiPS for Aladin from the per-tile PNGs of make_mer_color_tiles.py.

Only the full-resolution PNGs of one preset are linked into a staging directory, so
hipsgen does not pick up the low-res copies or the other presets. hipsgen reads each
WCS from the PNG's FITS_HEADER text chunk; the .hhh sidecars are not staged, since
hipsgen would index each one as a duplicate of its image. hipsgen then mosaics all
tiles into a single PNG-tile HiPS.

Usage:
    python generate_color_hips.py --input color_tiles/ --preset nisp --config config.ini
    python generate_color_hips.py --input color_tiles/ --preset nisp --output hips_rgb/ --xmx 16g

Large builds can be split into batches that each fit in a batch-system time limit:
batch 0 builds a new HiPS; every later batch is built as its own HiPS at the same order
and merged in with hipsgen CONCAT (APPEND is not used: it merges only after writing
index.html, a step that fails while the CDS landing-page template is unavailable).
hipsgen cannot resume an interrupted run, so a batch that was cut off is simply run again.
A new build (no --batch, or --batch 0) stops if --output already holds a HiPS; pass
--overwrite to replace it.
    python generate_color_hips.py ... --batch-size 200 --batch 0
    python generate_color_hips.py ... --batch-size 200 --batch 1

Images made after the HiPS was built are added with --append: only the images of --input
that the HiPS does not hold yet are built and merged in. With --batch-size, at most that
many are added per run; run it again until it prints "nothing to do". The images a HiPS
holds are listed in its source_images.txt (for an older HiPS without that file, the list
is read once from the hipsgen index).
    python generate_color_hips.py --input color_tiles/ --preset nisp --output hips_rgb/ --append

The default hipsgen parameter is color=png (see java -jar Aladin.jar -hipsgen -man color);
override it with --hipsgen-args if needed.

After generation, set [paths] color_hips = <output_dir> in your config.ini.
"""

import argparse
import configparser
import math
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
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

# In the HiPS folder: names (no extension) of the images it was built from, one per line
SOURCES_FILE = "source_images.txt"

_INDEX_NAME_RE = re.compile(rb'"name": "([^"]+)"')
_PIECE_RE = re.compile(r"_P\d+$")  # names written by split_color_tiles.py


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
    """Symlink the selected images (not their headers) into a fresh staging directory.

    hipsgen reads the WCS from the FITS_HEADER text chunk of each PNG. A .hhh next to
    it would be indexed as a second copy of the same image, doubling the work.
    """
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True)
    for png, _ in pairs:
        (staging_dir / png.name).symlink_to(png.resolve())
    return staging_dir


def check_output_dir(hips_out, overwrite=False):
    """A new build replaces an existing HiPS only with overwrite; any other non-empty folder
    is always refused."""
    if not hips_out.exists() or not any(hips_out.iterdir()):
        return
    if not (hips_out / "properties").is_file():
        sys.exit(f"Error: {hips_out} is not empty and is not a HiPS; choose another output.")
    if not overwrite:
        sys.exit(
            f"Error: {hips_out} already holds a HiPS. Use --append to add new images to it, "
            "or --overwrite to replace it with a new build."
        )
    print(f"Existing HiPS at {hips_out} will be replaced once the new one is built.")


def select_batch(pairs, batch_size, batch):
    """Tiles of one batch, and the number of batches."""
    n_batches = math.ceil(len(pairs) / batch_size)
    return pairs[batch * batch_size : (batch + 1) * batch_size], n_batches


def hips_order(hips_out):
    """hips_order from a HiPS properties file, or None."""
    props = hips_out / "properties"
    if not props.is_file():
        return None
    match = re.search(r"^hips_order\s*=\s*(\d+)", props.read_text(), re.MULTILINE)
    return int(match.group(1)) if match else None


def _run_hipsgen_action(aladin_jar, cwd, params, action, java_opts=()):
    """Run one hipsgen action, echoing its output; exit unless hipsgen reports it done.

    hipsgen exits 0 even when an action aborts, so success is read from its
    "DONE  : <ACTION> done" line.
    """
    cmd = ["java", *java_opts, "-jar", str(aladin_jar.resolve()), "-hipsgen", *params, action]
    print(f"Running (cwd={cwd}): {' '.join(cmd)}", flush=True)
    done = f"{action} done"
    finished = False
    with subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, text=True) as proc:
        for line in proc.stdout:
            print(line, end="", flush=True)
            finished = finished or (line.startswith("DONE") and done in line)
    if proc.returncode != 0 or not finished:
        sys.exit(f"Error: hipsgen {action} did not finish (exit {proc.returncode}); see the log.")


def ensure_moc(aladin_jar, hips_out, java_opts=()):
    """Rebuild the HiPS coverage map (Moc.fits) from its tiles if it is missing."""
    if (hips_out / "Moc.fits").is_file():
        return
    print(f"No Moc.fits in {hips_out}; rebuilding it from the tiles.")
    _run_hipsgen_action(aladin_jar, hips_out.parent, [f"out={hips_out.name}"], "MOC", java_opts)


def concat_hipsgen(aladin_jar, batch_hips, hips_out, java_opts=()):
    """Merge a batch HiPS into the main one (hipsgen CONCAT; new pixels overwrite old)."""
    # Relative in=/out= paths from their common parent, as in _run_hipsgen
    params = [f"in={batch_hips.name}", f"out={hips_out.name}"]
    _run_hipsgen_action(aladin_jar, hips_out.parent, params, "CONCAT", java_opts)


def indexed_images(hips_out):
    """Names of the source images in the hipsgen index (HpxFinder), one small file per cell."""

    def _names(path):
        return set(_INDEX_NAME_RE.findall(path.read_bytes()))

    # os.walk, not glob + is_file: no stat per file, and there can be hundreds of thousands
    files = [
        Path(folder, name)
        for order_dir in (hips_out / "HpxFinder").glob("Norder*")
        for folder, _, names_in_folder in os.walk(order_dir)
        for name in names_in_folder
    ]
    print(f"Reading the source images of {hips_out} from {len(files)} index files...", flush=True)
    names = set()
    with ThreadPoolExecutor(16) as pool:  # the time goes into waiting for the filesystem
        for found in pool.map(_names, files):
            names |= found
    return {n.decode() for n in names}


def included_images(hips_out):
    """Names of the images a HiPS was built from."""
    sources = hips_out / SOURCES_FILE
    if sources.is_file():
        return set(sources.read_text().split())
    return indexed_images(hips_out)


def write_included_images(hips_out, names):
    sources = hips_out / SOURCES_FILE
    tmp = sources.with_name(f"{SOURCES_FILE}.tmp")
    tmp.write_text("".join(f"{name}\n" for name in sorted(names)))
    os.replace(tmp, sources)


def select_new(pairs, included, preset):
    """The pairs whose image is not in the HiPS yet.

    Exits if the HiPS holds another preset, or whole tiles where the input has pieces (or
    the reverse): every image would then look new and be merged over the existing ones.
    """
    if not included:
        sys.exit("Error: cannot tell which images the HiPS holds (no source list, empty index).")
    prefix = output_stem(preset, "")
    if not all(name.startswith(prefix) for name in included):
        sys.exit(f"Error: the HiPS was not built from preset {preset} ({prefix}*).")
    kinds = {True: "pieces (split_color_tiles.py)", False: "whole tiles"}
    in_hips = {bool(_PIECE_RE.search(name)) for name in included}
    in_input = {bool(_PIECE_RE.search(png.stem)) for png, _ in pairs}
    if not in_input <= in_hips:
        sys.exit(
            f"Error: the HiPS was built from {kinds[in_hips.pop()]}, but --input has "
            f"{kinds[(in_input - in_hips).pop()]}; use the same kind of images."
        )
    return [(png, hhh) for png, hhh in pairs if png.stem not in included]


def merge_hips(aladin_jar, build_dir, hips_out, pairs, included, java_opts=()):
    """Merge the HiPS built from pairs into the main one, record its images and delete it."""
    # Written before the merge too: an interrupted one can leave its images in the index
    write_included_images(hips_out, included)
    _remove_fits_tiles(build_dir)
    # CONCAT fails at its last step without the main HiPS's MOC
    ensure_moc(aladin_jar, hips_out, java_opts=java_opts)
    # Exits on failure, keeping the batch HiPS
    concat_hipsgen(aladin_jar, build_dir, hips_out, java_opts=java_opts)
    write_included_images(hips_out, included | {png.stem for png, _ in pairs})
    print(f"Removing the merged batch HiPS {build_dir}...", flush=True)
    shutil.rmtree(build_dir)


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
        "--batch-size",
        type=int,
        help="Split the build into batches of this many images; with --append, the most to add.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--batch",
        type=int,
        help="Batch to run (0-based, with --batch-size): 0 builds a new HiPS, later ones are "
        "merged into it.",
    )
    mode.add_argument(
        "--append",
        action="store_true",
        help="Add the images of --input that the existing HiPS does not hold yet.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace an existing HiPS at the output with a new build.",
    )
    parser.add_argument(
        "--hipsgen-args",
        nargs="*",
        default=list(DEFAULT_HIPSGEN_ARGS),
        help="Extra hipsgen key=value parameters.",
    )
    args = parser.parse_args()

    if shutil.which("java") is None:
        sys.exit("Error: 'java' not found on PATH. Install Java to run hipsgen.")
    if args.batch_size is not None and args.batch_size < 1:
        sys.exit("Error: --batch-size must be positive.")
    if not args.append and (args.batch is None) != (args.batch_size is None):
        sys.exit("Error: use --batch and --batch-size together.")
    pairs = select_inputs(args.input, args.preset)
    if not pairs:
        sys.exit(f"Error: no {output_stem(args.preset, '')}*.png with .hhh in {args.input}")
    batch_label = ""
    if args.batch is not None:
        pairs, n_batches = select_batch(pairs, args.batch_size, args.batch)
        if not pairs:
            print(f"Batch {args.batch} is past the last batch ({n_batches - 1}); nothing to do.")
            return
        batch_label = f", batch {args.batch} of 0..{n_batches - 1}"
    # Built next to the main HiPS, then merged into it
    merging = args.append or bool(args.batch)
    if args.overwrite and merging:
        sys.exit("Error: --overwrite is only for a new build (no --batch, or --batch 0).")

    hips_out = _output_from_config(args.config) if args.config else Path(args.output)
    hips_out = hips_out.resolve()
    if not hips_out.parent.exists():
        sys.exit(f"Error: Output parent directory does not exist: {hips_out.parent}")
    order = args.order
    included = set()
    if merging:
        main_order = hips_order(hips_out)
        if main_order is None:
            first = "build it without --append" if args.append else "run --batch 0"
            sys.exit(f"Error: no finished HiPS at {hips_out}; {first} first.")
        if order is not None and order != main_order:
            sys.exit(f"Error: --order {order} differs from the HiPS order {main_order}.")
        order = main_order  # CONCAT needs the same order
        included = included_images(hips_out)
        if args.append:
            n_input = len(pairs)
            pairs = select_new(pairs, included, args.preset)
            print(f"{n_input} images in {args.input}, {len(pairs)} not in the HiPS yet.")
            if not pairs:
                print("All images are in the HiPS; nothing to do.")
                write_included_images(hips_out, included)
                return
            n_new = len(pairs)
            pairs = pairs[: args.batch_size]
            if len(pairs) < n_new:
                batch_label = f", {n_new - len(pairs)} more left for the next --append"
    else:
        check_output_dir(hips_out, args.overwrite)
    aladin_jar = _find_aladin_jar(args.aladin_jar)

    staging = stage_inputs(pairs, hips_out.parent / f".{hips_out.name}_input")
    extra = list(args.hipsgen_args)
    if order is not None:
        extra.append(f"order={order}")
    # Headless: batch nodes have no display, and writing PNG tiles uses AWT
    java_opts = ["-Djava.awt.headless=true", f"-Xmx{args.xmx}"]

    print(f"Inputs     : {len(pairs)} tile(s), preset {args.preset}{batch_label}")
    print(f"HiPS output: {hips_out}{' (merged in with CONCAT)' if merging else ''}")
    print(f"Aladin.jar : {aladin_jar}")
    print()

    suffix = "_append" if args.append else f"_batch{args.batch}"
    build_dir = hips_out.parent / f"{hips_out.name}{suffix}" if merging else hips_out
    try:
        _run_hipsgen(
            aladin_jar,
            staging,
            build_dir,
            extra_args=extra,
            out_name=f"{build_dir.name}_tmp",
            java_opts=java_opts,
            required_file="properties",
        )
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    if merging:
        merge_hips(aladin_jar, build_dir, hips_out, pairs, included, java_opts=java_opts)
    else:
        # Only a new build has FITS tiles to drop; batches merge in PNG tiles only, and
        # walking the growing main HiPS on a shared filesystem takes long
        _remove_fits_tiles(hips_out)
        write_included_images(hips_out, {png.stem for png, _ in pairs})
    _fix_properties(hips_out)

    print()
    print(f"Done. HiPS tiles at: {hips_out}")
    print(f"Set [paths] color_hips = {hips_out} in your config.ini")


if __name__ == "__main__":
    main()
