#!/usr/bin/env python3
"""Write the file-info CSV (one row per MER tile) for any Euclid data product.

Scans a product directory (recursively) for the product's XML files and writes, per
tile: tile ID, dataset release, creation date, XML path, FITS path, validation status.
This is the table the app reads for CATRED (catred_fileinfo.csv) and the effective
coverage masks (effcovmask_fileinfo.csv), in the same layout as
DataLoader._generate_catred_fileinfo / _generate_effcovmask_fileinfo, but for any
product: CATRED, effective coverage, the InfoMaps (galaxy number density,
PHZ 70% width), ...

Nothing is hard-coded per product. The XML elements are found by name:
  - tile ID: Data/.../TileIndex, else Data/.../TileIndexList (one row per listed tile)
  - FITS: the first Data/.../DataContainer/FileName, next to the XML
  - Header: DataSetRelease, CreationDate, ManualValidationStatus, Purpose, ProductType
  - optional: NsideWork, InformationMapType (InfoMaps)

The product type is the XML root element, optionally followed by "_<InformationMapType>":
  DpdLE3clFullInputCat, DpdHealpixEffectiveCoverageVMPZ,
  DpdHealpixInfoMapVMPZ_GalaxyNumberDensity, DpdHealpixInfoMapVMPZ_GalaxyRelPhZSeventyRms
It defaults to the name of the product directory. XML files of another product (or
another InfoMap type) are skipped.

When a tile has several files in the same dataset release, only the newest (by
CreationDate) is kept; all of them are written to <csv>_with_duplicates.csv with
remarks="duplicate".

Usage:
  python make_fileinfo_csv.py --product_dir <dir> [--product_type <type>]
      [--csv_file_path <csv>] [--add_mertile_radec_center
      --mertile_definition_dir_path <DpdMerTile dir>] [--overwrite] [--no_progress]

Progress: a tqdm bar over the XML files, labelled with the subdirectory (dataset
release) being read, a one-line summary per subdirectory, and a bar for the MER tile
centres; all on stderr. --no_progress turns them off (they are also off without tqdm).

Examples:
  python make_fileinfo_csv.py \\
      --product_dir /sps/.../TR1_downloads/DpdHealpixInfoMapVMPZ_GalaxyNumberDensity
  python make_fileinfo_csv.py \\
      --product_dir /sps/.../TR1_downloads/DpdLE3clFullInputCat \\
      --add_mertile_radec_center --mertile_definition_dir_path /sps/.../DpdMerTile

Needs only the standard library and pandas.
"""

import argparse
import os
import re
import sys
import xml.etree.ElementTree as ET

import pandas as pd

try:  # progress bars; the script also runs without tqdm
    from tqdm import tqdm
except ImportError:  # pragma: no cover
    tqdm = None

# Default CSV names, as the app and existing downloads name them
DEFAULT_CSV_NAMES = {
    "DpdLE3clFullInputCat": "catred_fileinfo.csv",
    "DpdHealpixEffectiveCoverageVMPZ": "effcovmask_fileinfo.csv",
    "DpdHealpixInfoMapVMPZ_GalaxyNumberDensity": "infomap_galdens_fileinfo.csv",
    "DpdHealpixInfoMapVMPZ_GalaxyRelPhZSeventyRms": "infomap_galrelphz_fileinfo.csv",
}

BASE_COLUMNS = [
    "mertileid",
    "dataset_release",
    "creation_date",
    "xml_file",
    "fits_file",
    "manual_validation_status",
    "remarks",
]
EXTRA_COLUMNS = ["purpose", "product_type", "nside_work", "information_map_type"]

TILE_ID_IN_NAME = re.compile(r"(?<!\d)(\d{9})(?!\d)")  # MER tile IDs are 9 digits


def log(msg):
    # tqdm.write keeps a running progress bar intact
    if tqdm is not None:
        tqdm.write(str(msg), file=sys.stderr)
    else:
        sys.stderr.write(f"{msg}\n")


def progress_bar(enabled, **kwargs):
    """tqdm bar on stderr, or None when disabled or tqdm is missing."""
    if not enabled or tqdm is None:
        return None
    return tqdm(file=sys.stderr, dynamic_ncols=True, **kwargs)


def list_xml_by_subdir(product_dir):
    """[(top-level subdir or '.', [xml paths])], sorted; the product's own files under '.'."""
    groups = {}
    for dirpath, dirnames, filenames in os.walk(product_dir):
        dirnames.sort()
        rel = os.path.relpath(dirpath, product_dir)
        top = "." if rel == "." else rel.split(os.sep, 1)[0]
        for name in sorted(filenames):
            if name.lower().endswith(".xml"):
                groups.setdefault(top, []).append(os.path.join(dirpath, name))
    return sorted(groups.items(), key=lambda kv: (kv[0] != ".", kv[0]))


def local_name(tag):
    """Tag without its XML namespace."""
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def parse_product_type(product_type):
    """'Root_Subtype' -> ('Root', 'Subtype'); 'Root' -> ('Root', None)."""
    root, _sep, subtype = product_type.partition("_")
    return root, (subtype or None)


def default_csv_name(product_type):
    return DEFAULT_CSV_NAMES.get(product_type, f"{product_type}_fileinfo.csv")


def _child(elem, name):
    if elem is None:
        return None
    for c in elem:
        if local_name(c.tag) == name:
            return c
    return None


def _first(elem, name):
    """First descendant named ``name`` (any namespace), or None."""
    if elem is None:
        return None
    for e in elem.iter():
        if e is not elem and local_name(e.tag) == name:
            return e
    return None


def _text(elem):
    if elem is None or elem.text is None:
        return None
    t = elem.text.strip()
    return t or None


def _fits_name(data):
    """FileName of the first DataContainer under Data."""
    if data is None:
        return None
    for e in data.iter():
        if local_name(e.tag) == "DataContainer":
            name = _text(_child(e, "FileName"))
            if name:
                return name
    return None


def read_root(xml_path):
    return ET.parse(xml_path).getroot()


def extract_fileinfo(xml_path, root=None):
    """Rows (one per tile) for one product XML; raises ValueError if a field is missing."""
    root = read_root(xml_path) if root is None else root
    header = _child(root, "Header")
    data = _child(root, "Data")
    if data is None:
        raise ValueError("no Data element")

    tile_text = _text(_first(data, "TileIndex")) or _text(_first(data, "TileIndexList"))
    if not tile_text:
        raise ValueError("no TileIndex / TileIndexList")
    tile_ids = [int(t) for t in tile_text.replace(",", " ").split()]

    fits_name = _fits_name(data)
    if not fits_name:
        raise ValueError("no DataContainer/FileName")

    created_raw = _text(_first(header, "CreationDate"))
    created = pd.to_datetime(created_raw, utc=True, errors="coerce") if created_raw else pd.NaT

    nside = _text(_first(data, "NsideWork"))
    try:
        nside = int(nside) if nside is not None else None
    except ValueError:
        pass

    xml_abs = os.path.abspath(xml_path)
    common = {
        "dataset_release": _text(_first(header, "DataSetRelease")),
        "creation_date": created.date().isoformat() if not pd.isna(created) else None,
        "xml_file": xml_abs,
        "fits_file": os.path.join(os.path.dirname(xml_abs), fits_name),
        "manual_validation_status": _text(_first(header, "ManualValidationStatus")),
        "remarks": "",
        "purpose": _text(_first(header, "Purpose")),
        "product_type": _text(_first(header, "ProductType")) or local_name(root.tag),
        "nside_work": nside,
        "information_map_type": _text(_first(data, "InformationMapType")),
        "_created": created,
    }
    return [dict(common, mertileid=t) for t in tile_ids]


def _scan_one(path, root_name, want_subtype, rows, stats):
    """Add the rows of one XML (if it is the wanted product) and count it in ``stats``."""
    stats["xml_scanned"] += 1
    try:
        root = read_root(path)
    except (ET.ParseError, OSError) as exc:
        log(f"WARNING: unreadable XML {path}: {exc}")
        stats["failed"] += 1
        return
    if local_name(root.tag) != root_name:
        stats["other_product"] += 1
        return
    if want_subtype is not None:
        map_type = _text(_first(_child(root, "Data"), "InformationMapType")) or ""
        if map_type.lower() != want_subtype:
            stats["other_product"] += 1
            return
    try:
        rows.extend(extract_fileinfo(path, root))
        stats["matched"] += 1
    except (ValueError, TypeError) as exc:
        log(f"WARNING: skipped {path}: {exc}")
        stats["failed"] += 1


def scan(product_dir, root_name, subtype=None, progress=False):
    """(rows, stats) for every XML under ``product_dir`` of the given product type.

    With ``progress``, a bar over the XML files, labelled with the top-level subdirectory
    (dataset release) being read, and a one-line summary per subdirectory."""
    rows = []
    stats = {"xml_scanned": 0, "matched": 0, "other_product": 0, "failed": 0}
    want_subtype = subtype.lower() if subtype else None
    groups = list_xml_by_subdir(product_dir)
    total = sum(len(paths) for _, paths in groups)
    bar = progress_bar(progress, total=total, unit="xml")
    try:
        for subdir, paths in groups:
            if bar is not None:
                bar.set_description(subdir if subdir != "." else os.path.basename(product_dir))
            before = dict(stats)
            for path in paths:
                _scan_one(path, root_name, want_subtype, rows, stats)
                if bar is not None:
                    bar.update(1)
                    bar.set_postfix(matched=stats["matched"], refresh=False)
            if progress:
                log(f"  {subdir}: {len(paths)} XML, "
                    f"{stats['matched'] - before['matched']} matched, "
                    f"{stats['other_product'] - before['other_product']} other, "
                    f"{stats['failed'] - before['failed']} skipped")
    finally:
        if bar is not None:
            bar.close()
    return rows, stats


def index_mertile_definitions(mertile_dir):
    """({tile ID: definition XML path}, [(file name, path)]) for the definition directory."""
    index = {}
    names = []
    for dirpath, _dirs, filenames in os.walk(mertile_dir):
        for name in sorted(filenames):
            if name.lower().endswith(".xml"):
                path = os.path.join(dirpath, name)
                names.append((name, path))
                for m in TILE_ID_IN_NAME.findall(name):
                    index.setdefault(int(m), path)
    return index, names


def tile_centres(tile_ids, mertile_dir, progress=False):
    """({tile: (ra, dec)}, missing tiles) from the MER tile definitions (Data/RaCen, DecCen)."""
    index, names = index_mertile_definitions(mertile_dir)
    centres = {}
    missing = []
    tiles = sorted(set(int(t) for t in tile_ids))
    bar = progress_bar(progress, iterable=tiles, desc="MER tile centres", unit="tile")
    for tile in (bar if bar is not None else tiles):
        path = index.get(tile)
        if path is None:  # tile ID not a separate 9-digit run in the file name
            path = next((p for n, p in names if str(tile) in n), None)
        ra = dec = None
        if path is not None:
            try:
                data = _child(read_root(path), "Data")
                ra = float(_text(_first(data, "RaCen")))
                dec = float(_text(_first(data, "DecCen")))
            except (ET.ParseError, OSError, TypeError, ValueError) as exc:
                log(f"WARNING: no RaCen/DecCen for tile {tile} in {path}: {exc}")
                ra = dec = None
        if ra is None:
            missing.append(tile)
        centres[tile] = (ra, dec)
    return centres, missing


def drop_duplicates_keep_latest(df):
    """(kept, all rows with duplicates marked, or None): newest file per
    (mertileid, dataset_release), by full CreationDate timestamp."""
    keys = ["mertileid", "dataset_release"]
    dup_mask = df.duplicated(keys, keep=False)
    if not dup_mask.any():
        return df, None
    with_dups = df.copy()
    with_dups.loc[dup_mask, "remarks"] = "duplicate"
    ordered = df.assign(_order=range(len(df)))
    latest = (
        ordered.sort_values(["_created", "_order"], na_position="first")
        .groupby(keys, dropna=False, sort=False)
        .tail(1)
        .sort_values("_order")
        .drop(columns="_order")
    )
    return latest, with_dups


def build_dataframe(rows, add_centres=False, mertile_dir=None, progress=False):
    """(df, with_duplicates or None, missing tile definitions)."""
    df = pd.DataFrame(rows)
    df, with_dups = drop_duplicates_keep_latest(df)
    extras = [c for c in EXTRA_COLUMNS if c in df.columns and df[c].notna().any()]
    columns = BASE_COLUMNS + extras
    frames = [df[columns].reset_index(drop=True)]
    if with_dups is not None:
        frames.append(with_dups[columns].reset_index(drop=True))
    missing = []
    if add_centres:
        centres, missing = tile_centres(frames[-1]["mertileid"], mertile_dir, progress)
        for frame in frames:
            frame.insert(1, "ra_center", [centres[int(t)][0] for t in frame["mertileid"]])
            frame.insert(2, "dec_center", [centres[int(t)][1] for t in frame["mertileid"]])
    for frame in frames:
        frame.index.name = "uid"
    return frames[0], (frames[1] if len(frames) > 1 else None), missing


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        description="Write the file-info CSV (one row per MER tile) for a Euclid data product.",
    )
    p.add_argument("--product_dir", required=True,
                   help="Directory with the product's XML files (searched recursively)")
    p.add_argument("--product_type", default=None,
                   help="XML root element, optionally _<InformationMapType> "
                        "(default: name of product_dir)")
    p.add_argument("--csv_file_path", default=None,
                   help="Output CSV (default: a standard name inside product_dir)")
    p.add_argument("--add_mertile_radec_center", action="store_true",
                   help="Add ra_center / dec_center of each MER tile")
    p.add_argument("--mertile_definition_dir_path", default=None,
                   help="Directory with the MER tile definition XMLs (DpdMerTile); "
                        "required with --add_mertile_radec_center")
    p.add_argument("--overwrite", action="store_true",
                   help="Replace the CSV if it exists")
    p.add_argument("--no_progress", action="store_true",
                   help="No progress bars (they are shown on stderr when tqdm is installed)")
    args = p.parse_args(argv)
    if args.add_mertile_radec_center and not args.mertile_definition_dir_path:
        p.error("--mertile_definition_dir_path is required with --add_mertile_radec_center")
    if not os.path.isdir(args.product_dir):
        p.error(f"--product_dir is not a directory: {args.product_dir}")
    if args.mertile_definition_dir_path and not os.path.isdir(args.mertile_definition_dir_path):
        p.error(f"--mertile_definition_dir_path is not a directory: {args.mertile_definition_dir_path}")
    return args


def main(argv=None):
    args = parse_args(argv)
    product_dir = os.path.abspath(args.product_dir)
    product_type = args.product_type or os.path.basename(os.path.normpath(product_dir))
    root_name, subtype = parse_product_type(product_type)
    csv_path = args.csv_file_path or os.path.join(product_dir, default_csv_name(product_type))
    dups_path = os.path.splitext(csv_path)[0] + "_with_duplicates.csv"

    if os.path.exists(csv_path) and not args.overwrite:
        log(f"ERROR: {csv_path} exists; pass --overwrite to replace it or choose --csv_file_path")
        return 2

    log(f"Product type: {root_name}" + (f" (InformationMapType {subtype})" if subtype else ""))
    progress = not args.no_progress
    rows, stats = scan(product_dir, root_name, subtype, progress=progress)
    log(f"XML files scanned: {stats['xml_scanned']}, matched: {stats['matched']}, "
        f"other product/type: {stats['other_product']}, skipped (errors): {stats['failed']}")
    if not rows:
        log(f"ERROR: no {product_type} XML files found under {product_dir}")
        return 1

    df, with_dups, missing = build_dataframe(
        rows, args.add_mertile_radec_center, args.mertile_definition_dir_path, progress
    )
    os.makedirs(os.path.dirname(os.path.abspath(csv_path)), exist_ok=True)
    df.to_csv(csv_path, index=True)
    if with_dups is not None:
        with_dups.to_csv(dups_path, index=True)
        log(f"Duplicates: {len(with_dups) - len(df)} older file(s) dropped; all rows in {dups_path}")
    if missing:
        log(f"Missing MER tile definitions ({len(missing)}): {missing}")
    log(f"Wrote {len(df)} rows to {csv_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
