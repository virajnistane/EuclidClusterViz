# Colour HiPS Pipeline

How the local Euclid MER colour HiPS is built: from the per-band MER mosaics to the
"Euclid MER colour (local)" survey in the Aladin view. For the colour presets and how the
app shows the result, see [ALADIN_LITE_VIEW_GUIDE.md](ALADIN_LITE_VIEW_GUIDE.md#local-euclid-mer-colour-hips).

The full DR1 build (1612 MER tiles) runs on a batch cluster (CC-IN2P3 Slurm). Steps 1 and 2
are plain Python; step 3 runs hipsgen from `Aladin.jar` / `AladinBeta.jar` (v12.677 was used).

---

## Overview

```
 MER mosaics (H, J, Y)          1. make_mer_color_tiles.py
 19200² float32 per band  ─────────────────────────────────►  colour tile PNG + .hhh + _lowres.png
                                                               1612 tiles
                                                                   │
                                2. split_color_tiles.py            │  5×5 cut, 2 px overlap
                                                                   ▼
                                                               pieces: 39,730 PNG (~3840²) + .hhh
                                                                   │
                                3. generate_color_hips.py          │  sorted, 5000 per batch
                                   (one Slurm job per batch)       ▼
                                                               batch 0 ── builds the main HiPS
                                                               batch 1 ─┐
                                                                 ...    ├─ build own HiPS, CONCAT into main
                                                               batch 7 ─┘
                                                                   │
                                4. [paths] color_hips              ▼
                                                               Aladin view ("Euclid MER colour (local)")

 _lowres.png ──► [paths] color_tiles ──► standard view ("Local MER colour (PNG)")
```

| Step | Script | Input | Output | Size (DR1) |
|---|---|---|---|---|
| 1 | `make_mer_color_tiles.py` | MER BGSUB mosaics | `EUC_MER_COLOR-<PRESET>_TILE<id>.png`, `.hhh`, `_lowres.png` | 1612 tiles |
| 2 | `split_color_tiles.py` | full-resolution PNGs of one preset | pieces `..._TILE<id>_P<row><col>.png` + `.hhh` | 39,730 pieces (81,072 files) |
| 3 | `generate_color_hips.py` | pieces | HiPS, order 12 (0.1″/px), 512² PNG tiles | 8 batches of 5000 pieces |
| 4 | `config.ini` | HiPS folder | Aladin survey | — |

All scripts are in `cluster_visualization/scripts/`.

---

## Step 1: colour image per MER tile

```bash
cd cluster_visualization/scripts
python make_mer_color_tiles.py --config ../../config.ini --all --preset nisp --out /path/color_tiles
# one tile, to check the colours first:
python make_mer_color_tiles.py --config ../../config.ini --tiles 102023979 --preset nisp --out /path/color_tiles
```

- Reads the background-subtracted mosaics of each tile from `[paths] mosaic_dir`. All MER
  bands share one 0.1″/px grid, so there is no reprojection.
- Preset `nisp`: R = NIR-H, G = NIR-J, B = NIR-Y.
- Lupton asinh stretch with fixed cuts, not per-tile percentiles, so neighbouring tiles have
  the same brightness and colour and the HiPS has no seams.
- Pixels with no data are transparent.
- Per tile and preset it writes:
  - `EUC_MER_COLOR-NISP_TILE<id>.png`: full resolution RGBA, north up, with the WCS in a
    `FITS_HEADER` PNG text chunk (and AVM tags if `pyavm` is installed);
  - `EUC_MER_COLOR-NISP_TILE<id>.hhh`: the same WCS as a text header;
  - `EUC_MER_COLOR-NISP_TILE<id>_lowres.png`: 10× smaller copy for the standard view.
- Memory: about 10 GB per tile (three or four 19200² float32 mosaics).

---

## Step 2: cut each tile into pieces

```bash
python split_color_tiles.py --input /path/color_tiles --out /path/color_tiles_pieces --preset nisp --all --workers 8
```

**Why:** hipsgen cannot read part of a PNG. Each time it needs a source image it decodes the
whole file, and its cache holds only a few decoded 19200² tiles, so whole tiles get decoded
dozens of times. Pieces of a few thousand pixels decode quickly and many fit in the cache.
In a benchmark with the same hipsgen settings (5 GB heap, 2 threads), pieces took 195 s
against 660 s for the whole tiles.

- Each tile is cut 5×5 into pieces of about 3840², overlapping by 2 px (`--overlap`), so
  hipsgen interpolation sees no gap at their borders. The overlap holds identical pixels.
- Each piece gets its own WCS: CRPIX shifted by the piece offset, written to the PNG text
  chunk and to a `.hhh`.
- Fully transparent pieces are skipped: 1612 × 25 = 40,300 possible, 39,730 written.
- A rerun skips tiles already split (`--overwrite` to redo them).
- Memory: one decoded 19200² RGBA tile (~1.5 GB) per worker.

---

## Step 3: build the HiPS in batches

```bash
python generate_color_hips.py --input /path/color_tiles_pieces --preset nisp \
    --output /path/hips_rgb --aladin-jar AladinBeta.jar --xmx 16g \
    --batch-size 5000 --batch 0          # then --batch 1 ... --batch 7, one after another
```

Without `--batch`/`--batch-size` everything is built in one hipsgen run. The full DR1 does
not fit in one job's time limit, so it is split into batches that run one after the other.

### Batches

- The number of batches is counted in **input images**, here pieces: the script lists every
  full-resolution `EUC_MER_COLOR-<PRESET>_*.png` in `--input` that has a `.hhh` beside it,
  sorts them by name and takes slice `batch × batch_size … (batch + 1) × batch_size`.
  39,730 pieces with `--batch-size 5000` give batches 0–7.
- A batch past the last one prints "nothing to do" and exits 0, so a submit loop may ask for
  more batches than exist.
- **Do not change the input folder or the batch size until the last batch has run.** Each
  job recomputes its slice from the folder listing; a change shifts the later batches, and
  pieces are then skipped or built twice.
- The pieces of one tile can fall in two batches. That is harmless: CONCAT merges them the
  same way it merges neighbouring tiles.

### What one batch job does

1. **Stage.** Symlinks its PNGs (only the PNGs) into `.<hips name>_input/` next to the output.
   hipsgen reads each WCS from the PNG text chunk. A `.hhh` next to a PNG would be indexed as a
   second copy of the same image and double the work.
2. **hipsgen INDEX.** Finds which HEALPix cells each image covers (`HpxFinder/`).
3. **hipsgen TILES.** Writes the order-12 tiles (512×512 PNG, 0.1″/px) and the coarser levels.
   The run counts as done when hipsgen has written `properties`.
4. **Batch 0:** the result becomes the main HiPS (`--output`). Leftover FITS tiles are deleted;
   `Moc.fits` and `HpxFinder/Moc.fits` are kept.
5. **Batches 1–7:** the result is built as `<hips name>_batch<N>/` next to the main HiPS, then:
   - if the main HiPS has no `Moc.fits`, hipsgen `MOC` rebuilds it from the tiles;
   - hipsgen `CONCAT` merges the batch into the main HiPS. Merge mode `mergeOverwrite`: new
     pixels replace old ones unless they are transparent. It then recomputes the coarser levels
     (`treeMean`), `Allsky`, the MOC and the HpxFinder index;
   - the batch HiPS is deleted.
6. **Properties.** `hips_tile_format = png` is set in `properties`.

The HiPS order comes from the 0.1″ pixels (order 12). Batches 1–7 read it from the main
HiPS's `properties`, since CONCAT needs both at the same order.

### Running on Slurm

One job per batch, each waiting for the previous one to succeed (`afterok`). Resources used
for DR1: 8 CPUs, 24 GB memory, Java heap 16 GB, time limit 4 days. Example job script
(paths are placeholders):

```bash
#!/bin/bash
#SBATCH --job-name=color_hips
#SBATCH --time=4-00:00:00
#SBATCH --cpus-per-task=8
#SBATCH --mem=24G
#SBATCH --output=slurm_logs/color_hips_%j.log
#SBATCH --error=slurm_logs/color_hips_%j.err
set -euo pipefail
cd /path/to/EuclidClusterViz/cluster_visualization/scripts
python generate_color_hips.py --input /path/color_tiles_pieces --preset nisp \
    --output /path/hips_rgb --aladin-jar AladinBeta.jar --xmx 16g \
    --batch-size "$BATCH_SIZE" --batch "$BATCH"
```

Chained submission, from batch `FIRST` (0 for a new build; use the first failed batch to
resume):

```bash
BATCH_SIZE=5000 FIRST=0 LAST=7
prev=
for b in $(seq "$FIRST" "$LAST"); do
    dep=${prev:+--dependency=afterok:$prev --kill-on-invalid-dep=yes}
    prev=$(sbatch --parsable --job-name="color_hips_b$b" $dep \
        --export=ALL,BATCH="$b",BATCH_SIZE="$BATCH_SIZE" color_hips_job.sh)
    echo "batch $b: job $prev"
done
```

hipsgen cannot resume an interrupted run. A batch that failed or hit the time limit is run
again from the start; batches already merged stay merged.

A new build (batch 0, or no `--batch`) stops if `--output` already holds a HiPS. Add
`--overwrite` to replace it; the old HiPS is deleted only once the new one is built. With
batches, pass `--overwrite` to batch 0 only.

### Adding tiles to an existing HiPS

When more MER tiles have been downloaded, run steps 1 and 2 again (both skip tiles already
done), then add the new images with `--append`:

```bash
python generate_color_hips.py --input /path/color_tiles_pieces --preset nisp \
    --output /path/hips_rgb --aladin-jar AladinBeta.jar --xmx 16g \
    --append --batch-size 5000
```

- Only the images the HiPS does not hold yet are built, as `<hips name>_append/`, then merged
  in with CONCAT as for batches 1–7.
- `--batch-size` is optional here: at most that many images are added per run. Run the same
  command again until it prints `nothing to do`. Unlike `--batch`, it does not depend on the
  folder listing staying the same.
- The HiPS folder lists its images in `source_images.txt`. A HiPS built before this file
  existed has its list read from the hipsgen index (`HpxFinder/`) on the first append; that
  reads one small file per order-12 tile.
- A failed append leaves the new images out of the list: run it again.
- An image is recognised by its name, so a tile whose PNG was remade under the same name is
  not added again. Remove its lines from `source_images.txt` to have it merged again.
- The script refuses an input of another preset, or whole tiles for a HiPS built from pieces.
- Run one append at a time, and not while a batch job is running on the same HiPS.

### Timings (DR1, per batch of 5000 pieces)

| Stage | Time | Log line |
|---|---|---|
| INDEX | 40 min – 4 h 45 min | `DONE  : INDEX done (in ...)` |
| TILES | 8 – 9.5 h | `ABORT : TILES abort (after ...)` (expected, see below) |
| CONCAT: tile merge | 3.5 – 6 h | `STAT  : n/248732 tiles ...` |
| CONCAT: tree and Allsky | up to ~2.7 h | `INFO  : Creating .png tree and allsky ...` |
| Deleting the batch HiPS | up to ~1 h | `Removing the merged batch HiPS ...` |

The spread follows the load on the shared filesystem (`/sps`) and on the node. One batch
is about 13–20 h in all.

---

## Step 4: use it in the app

```ini
[paths]
color_hips  = /path/hips_rgb          # Aladin view: "Euclid MER colour (local)"
color_tiles = /path/color_tiles       # standard view: "Local MER colour (PNG)" (_lowres.png)
```

Restart the app. The HiPS is served from `/hips/rgb/`.

---

## Reading the logs

hipsgen's messages can look like failures when they are not:

| Message | Meaning |
|---|---|
| `ABORT : TILES abort` and a `NullPointerException` in `.err` | hipsgen fails to write `index.html` because the CDS landing-page template is unavailable. Tiles and `properties` are complete. Happens on every run. |
| `*WARN*: Nothing done since a while ... DEBUG REPORT` | hipsgen's progress check, mostly during the tree step of CONCAT. Not a hang if the tile names in successive reports change. |
| No output for an hour after `DONE  : CONCAT done` | The script is deleting the batch HiPS (hundreds of thousands of files on a shared filesystem). |
| `Error: hipsgen CONCAT did not finish` | A real failure. The batch HiPS is kept; fix the cause and rerun that batch. |

hipsgen exits 0 even when an action aborts. The script therefore reads its output and only
accepts an action when it prints `DONE  : <ACTION> done`. Without the main HiPS's
`Moc.fits`, CONCAT merges all tiles and then fails at its last step
(`BuilderAllsky.validateCoverage`); this is why the MOC files are kept and rebuilt when
missing.

---

## Checks after the last batch

```bash
H=/path/hips_rgb
grep -h 'Done\.\|Error' slurm_logs/color_hips_*.log            # one "Done." per batch, no "Error"
ls -d ${H}_batch* "$(dirname $H)/.$(basename $H)_input" 2>/dev/null   # nothing left over
ls $H/properties $H/Moc.fits $H/Norder3/Allsky.png
grep -E 'hips_order|hips_tile_format' $H/properties            # 12, png
```

Then open the survey in the Aladin view and look for seams between tiles and between
batches.

Disk: about 0.3–0.5 GB of PNG HiPS tiles per MER tile.
