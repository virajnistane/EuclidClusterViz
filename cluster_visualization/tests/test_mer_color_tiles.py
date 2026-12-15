"""Tests for scripts/make_mer_color_tiles.py (colour PNGs of MER tiles)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from astropy.io import fits
from astropy.wcs import WCS
from PIL import Image

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
)
import generate_color_hips as gch  # noqa: E402
import generate_mask_hips as gmh  # noqa: E402
import make_mer_color_tiles as mct  # noqa: E402
import split_color_tiles as sct  # noqa: E402

TILE = 102023979


class FakePopen:
    """Stands in for subprocess.Popen: records the command, yields canned stdout lines."""

    def __init__(self, lines, returncode=0):
        self.lines, self.returncode = lines, returncode
        self.cmd = self.kwargs = None

    def __call__(self, cmd, **kwargs):
        self.cmd, self.kwargs = cmd, kwargs
        self.stdout = iter(self.lines)
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _header(n=200):
    h = fits.Header()
    h["NAXIS"] = 2
    h["NAXIS1"] = n
    h["NAXIS2"] = n
    h["CTYPE1"] = "RA---TAN"
    h["CTYPE2"] = "DEC--TAN"
    h["CRPIX1"] = n / 2 + 0.5
    h["CRPIX2"] = n / 2 + 0.5
    h["CRVAL1"] = 59.3969696
    h["CRVAL2"] = -48.0
    h["CD1_1"] = -2.777777777778e-05
    h["CD1_2"] = 0.0
    h["CD2_1"] = 0.0
    h["CD2_2"] = 2.777777777778e-05
    return h


def _bands(n=200, seed=0):
    rng = np.random.default_rng(seed)
    data = {
        b: rng.normal(0.0, 2.0, (n, n)).astype(np.float32)
        for b in ("VIS", "NIR-Y", "NIR-J", "NIR-H")
    }
    for b in data:
        data[b][50:60, 50:60] += 300.0
        data[b][:, :20] = 0.0  # blank strip outside coverage
    return data


def _world(w, x, y):
    c = w.pixel_to_world(x, y)
    return np.array([c.ra.deg, c.dec.deg])


class ColorImageTest(unittest.TestCase):
    def test_strips_match_whole_image(self):
        data = _bands()
        for preset in mct.PRESETS:
            whole = mct.make_color_image(data, preset, [1.0, 1.0, 1.0], strip_rows=1000)
            strips = mct.make_color_image(data, preset, [1.0, 1.0, 1.0], strip_rows=37)
            np.testing.assert_array_equal(whole, strips, err_msg=preset)

    def test_presets_give_rgba_uint8(self):
        data = _bands()
        for preset in mct.PRESETS:
            out = mct.make_color_image(data, preset, [1.0, 1.0, 1.0])
            self.assertEqual(out.shape, (200, 200, 4))
            self.assertEqual(out.dtype, np.uint8)

    def test_blank_pixels_are_transparent(self):
        out = mct.make_color_image(_bands(), "nisp", [1.0, 1.0, 1.0])
        self.assertTrue((out[:, :20, 3] == 0).all())
        self.assertTrue((out[:, 20:, 3] == 255).all())

    def test_nan_pixels_are_transparent(self):
        data = _bands()
        for b in data:
            data[b][100, 100] = np.nan
        out = mct.make_color_image(data, "vis-lum", [1.0, 1.0, 1.0])
        self.assertEqual(out[100, 100, 3], 0)

    def test_hsv_helpers_match_matplotlib(self):
        try:
            from matplotlib import colors
        except ImportError:
            self.skipTest("matplotlib not installed")
        rng = np.random.default_rng(1)
        rgb = rng.integers(0, 256, (50, 50, 3), dtype=np.uint8)
        rgb[0, 0] = 0
        rgb[0, 1] = 128

        hsv = colors.rgb_to_hsv(rgb / 255.0)
        hsv[..., 1] = np.clip(hsv[..., 1] * 1.3, 0, 1)
        expected = (colors.hsv_to_rgb(hsv) * 255.0).astype(np.uint8)
        np.testing.assert_allclose(mct._boost_saturation(rgb, 1.3), expected, atol=1)

        value = rng.random((50, 50))
        hsv = colors.rgb_to_hsv(rgb / 255.0)
        hsv[..., 2] = value
        expected = (colors.hsv_to_rgb(hsv) * 255.0).astype(np.uint8)
        np.testing.assert_allclose(mct._replace_value(rgb, value), expected, atol=1)

    def test_vis_scale_from_magzero(self):
        self.assertAlmostEqual(mct.vis_to_nir_scale({"MAGZERO": 24.0}, {"MAGZERO": 26.5}), 10.0)
        self.assertIsNone(mct.vis_to_nir_scale({}, {"MAGZERO": 30.0}))


class HeaderTest(unittest.TestCase):
    def test_png_text_hhh_and_avm_round_trip(self):
        header = mct.compact_header(_header(), (200, 200))
        rgba = np.zeros((200, 200, 4), dtype=np.uint8)
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "x.png"
            hhh = Path(tmp) / "x.hhh"
            avm = mct.write_png(rgba, header, png)
            mct.write_hhh(header, hhh)

            ref = WCS(header)
            for x, y in ((0, 0), (199, 0), (120.5, 33.0)):
                expected = _world(ref, x, y)
                np.testing.assert_allclose(_world(WCS(mct.read_png_header(png)), x, y), expected)
                from_hhh = fits.Header.fromstring(hhh.read_text(), sep="\n")
                np.testing.assert_allclose(_world(WCS(from_hhh), x, y), expected)
                if avm:
                    from pyavm import AVM

                    w = AVM.from_image(str(png)).to_wcs()
                    np.testing.assert_allclose(_world(w, x, y), expected, atol=1e-8)
            self.assertEqual(Image.open(png).size, (200, 200))
            self.assertFalse((Path(tmp) / "x.tmp.png").exists())

    def test_lowres_header_matches_fullres(self):
        full = mct.compact_header(_header(), (200, 200))
        small = mct.scale_header(full, 10, (20, 20))
        wf, ws = WCS(full), WCS(small)
        # low-res pixel 0 is the average of full-res pixels 0..9, centred on 4.5
        for xs, ys in ((0, 0), (19, 0), (7, 13)):
            np.testing.assert_allclose(
                _world(ws, xs, ys), _world(wf, xs * 10 + 4.5, ys * 10 + 4.5), atol=1e-9
            )
        self.assertEqual((small["NAXIS1"], small["NAXIS2"]), (20, 20))

    def test_scale_header_with_cdelt(self):
        h = WCS(_header()).to_header()  # PC + CDELT form
        small = mct.scale_header(h, 4, (50, 50))
        self.assertAlmostEqual(small["CDELT2"], h["CDELT2"] * 4)


class FileLookupTest(unittest.TestCase):
    def test_newest_file_and_tile_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = f"EUC_MER_BGSUB-MOSAIC-VIS_TILE{TILE}-AAA_20250101T000000.000000Z_00.00.fits.gz"
            new = f"EUC_MER_BGSUB-MOSAIC-VIS_TILE{TILE}-BBB_20250809T070958.131539Z_00.00.fits.gz"
            other = "EUC_MER_BGSUB-MOSAIC-VIS_TILE102000001-CCC_20250809T000000.0Z_00.00.fits.gz"
            os.makedirs(os.path.join(tmp, "sub"))
            for name in (old, new):
                Path(tmp, name).touch()
            Path(tmp, "sub", other).touch()
            self.assertEqual(os.path.basename(mct.find_band_file(tmp, "VIS", TILE)), new)
            self.assertIsNone(mct.find_band_file(tmp, "NIR-H", TILE))
            self.assertEqual(mct.discover_tiles(tmp), [102000001, TILE])


class ProcessTileTest(unittest.TestCase):
    def test_writes_north_up_outputs(self):
        n = 60
        data = _bands(n)
        data["NIR-H"][0:3, 30:33] += 5000.0  # bright red spot at FITS row 0 (south)
        with tempfile.TemporaryDirectory() as tmp:
            mosaic_dir = Path(tmp, "mosaics")
            out_dir = Path(tmp, "out")
            mosaic_dir.mkdir()
            out_dir.mkdir()
            for band, arr in data.items():
                name = f"EUC_MER_BGSUB-MOSAIC-{band}_TILE{TILE}-X_20250809T000000.0Z_00.00.fits.gz"
                fits.PrimaryHDU(arr, header=_header(n)).writeto(mosaic_dir / name)

            mct.process_tile(str(mosaic_dir), TILE, ["nisp", "hjvis"], out_dir, lowres_factor=6)

            stem = out_dir / mct.output_stem("nisp", TILE)
            img = np.asarray(Image.open(stem.with_suffix(".png")))
            self.assertEqual(img.shape, (n, n, 4))
            self.assertGreater(img[-1, 31, 0], img[0, 31, 0])  # south spot on the bottom row
            self.assertTrue(stem.with_suffix(".hhh").exists())
            small = Image.open(f"{stem}_lowres.png")
            self.assertEqual(small.size, (10, 10))
            self.assertEqual(mct.read_png_header(f"{stem}_lowres.png")["NAXIS1"], 10)
            self.assertTrue((out_dir / (mct.output_stem("hjvis", TILE) + ".png")).exists())

            before = stem.with_suffix(".png").stat().st_mtime_ns
            mct.process_tile(str(mosaic_dir), TILE, ["nisp"], out_dir)
            self.assertEqual(stem.with_suffix(".png").stat().st_mtime_ns, before)


class SplitTilesTest(unittest.TestCase):
    def test_piece_bounds_cover_axis_with_overlap(self):
        bounds = sct.piece_bounds(19200, 5, 2)
        self.assertEqual(bounds[0], (0, 3842))
        self.assertEqual(bounds[-1], (15360, 19200))
        for (_, stop), (start, _) in zip(bounds, bounds[1:]):
            self.assertEqual(stop - start, 2)

    def test_pieces_keep_wcs_and_pixels(self):
        n = 200
        rng = np.random.default_rng(3)
        rgba = rng.integers(0, 256, (n, n, 4), dtype=np.uint8)  # north-up, as written
        rgba[..., 3] = 255
        rgba[:60, :60] = 0  # top-left corner (north-east) without data: piece skipped
        header = mct.compact_header(_header(n), (n, n))
        full_wcs = WCS(header)
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp, mct.output_stem("nisp", TILE) + ".png")
            mct.write_png(rgba, header, png)
            out = Path(tmp, "pieces")
            out.mkdir()
            self.assertEqual(sct.split_tile(png, out, n_pieces=4, overlap=2), 15)
            self.assertEqual(sct.split_tile(png, out, n_pieces=4, overlap=2), 0)  # done

            rebuilt = np.zeros_like(rgba)
            rows = sct.piece_bounds(n, 4, 2)
            cols = sct.piece_bounds(n, 4, 2)
            for i, r in enumerate(rows):
                for j, c in enumerate(cols):
                    stem = out / f"{png.stem}_P{i:02d}{j:02d}"
                    if not stem.with_suffix(".png").exists():
                        self.assertEqual((i, j), (0, 0))
                        continue
                    piece = np.asarray(Image.open(stem.with_suffix(".png")))
                    rebuilt[r[0] : r[1], c[0] : c[1]] = piece
                    hhh = fits.Header.fromstring(stem.with_suffix(".hhh").read_text(), sep="\n")
                    self.assertEqual((hhh["NAXIS2"], hhh["NAXIS1"]), piece.shape[:2])
                    # Piece pixel (x, y) in FITS orientation is full-tile pixel
                    # (x + c0, y + n - r1); both must give the same sky position
                    for x, y in ((0, 0), (piece.shape[1] - 1, piece.shape[0] - 1), (7, 11)):
                        np.testing.assert_allclose(
                            _world(WCS(hhh), x, y),
                            _world(full_wcs, x + c[0], y + n - r[1]),
                            atol=1e-10,
                        )
            np.testing.assert_array_equal(rebuilt[60:], rgba[60:])

    def test_tile_selection_skips_lowres_and_other_tiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            nisp = mct.output_stem("nisp", TILE)
            for name in (f"{nisp}.png", f"{nisp}_lowres.png", f"{nisp}_P0000.png",
                         mct.output_stem("nisp", 102000001) + ".png",
                         mct.output_stem("hjvis", TILE) + ".png"):
                Path(tmp, name).touch()
            self.assertEqual(
                [p.name for p in sct.tile_pngs(tmp, "nisp")],
                [mct.output_stem("nisp", 102000001) + ".png", f"{nisp}.png"],
            )
            self.assertEqual([p.name for p in sct.tile_pngs(tmp, "nisp", {TILE})], [f"{nisp}.png"])


class ColorHipsTest(unittest.TestCase):
    def test_selects_full_resolution_pngs_of_one_preset(self):
        with tempfile.TemporaryDirectory() as tmp:
            nisp = mct.output_stem("nisp", TILE)
            for name in (
                f"{nisp}.png",
                f"{nisp}.hhh",
                f"{nisp}_lowres.png",
                mct.output_stem("hjvis", TILE) + ".png",
                mct.output_stem("nisp", 102000001) + ".png",
            ):
                Path(tmp, name).touch()
            pairs = gch.select_inputs(tmp, "nisp")
            self.assertEqual([p.name for p, _ in pairs], [f"{nisp}.png"])

            staging = gch.stage_inputs(pairs, Path(tmp, "stage"))
            # Only the PNG: hipsgen would index a staged .hhh as a duplicate image
            self.assertEqual(sorted(f.name for f in staging.iterdir()), [f"{nisp}.png"])
            self.assertTrue((staging / f"{nisp}.png").is_symlink())

    def test_existing_hips_is_replaced_only_with_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            hips = Path(tmp, "hips_rgb")
            gch.check_output_dir(hips)  # missing: fine
            hips.mkdir()
            gch.check_output_dir(hips)  # empty: fine
            Path(hips, "properties").touch()
            with self.assertRaises(SystemExit):
                gch.check_output_dir(hips)  # existing HiPS: refused
            gch.check_output_dir(hips, overwrite=True)
            other = Path(tmp, "data")
            other.mkdir()
            Path(other, "notes.txt").touch()
            for overwrite in (False, True):
                with self.assertRaises(SystemExit):
                    gch.check_output_dir(other, overwrite)

    def test_new_build_on_an_existing_hips_needs_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            stems = self._add_images(tmp, 5, 6)
            self._run_main(tmp)
            marker = Path(tmp, "rgb", "old")
            marker.touch()
            for args in ([], ["--batch", "0", "--batch-size", "2"]):
                with self.assertRaises(SystemExit):
                    self._run_main(tmp, *args)
            for args in (["--append"], ["--batch", "1", "--batch-size", "1"]):
                with self.assertRaises(SystemExit):  # these never replace the HiPS
                    self._run_main(tmp, "--overwrite", *args)
            self.assertTrue(marker.exists())
            self.assertEqual(self._run_main(tmp, "--overwrite"), stems)
            self.assertFalse(marker.exists())

    def test_hipsgen_command_with_directory_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            staging = Path(tmp, ".rgb_input")
            staging.mkdir()
            hips_out = Path(tmp, "rgb")
            jar = Path(tmp, "Aladin.jar")
            jar.touch()

            def fake_run(cmd, cwd):
                Path(cwd, "rgb_tmp").mkdir()
                return mock.Mock(returncode=0)

            with mock.patch.object(gmh.subprocess, "run", side_effect=fake_run) as run:
                gmh._run_hipsgen(
                    jar,
                    staging,
                    hips_out,
                    extra_args=["color=png", "order=12"],
                    out_name="rgb_tmp",
                    java_opts=["-Xmx4g"],
                )
            cmd = run.call_args[0][0]
            self.assertEqual(cmd[:2], ["java", "-Xmx4g"])
            self.assertIn("in=.rgb_input", cmd)
            self.assertIn("out=rgb_tmp", cmd)
            self.assertEqual(cmd[-2:], ["color=png", "order=12"])
            self.assertTrue(hips_out.is_dir())

    def test_mask_config_paths_are_interpolated(self):
        with tempfile.TemporaryDirectory() as tmp:
            ini = Path(tmp, "config.ini")
            ini.write_text(
                "[paths]\n"
                f"effcovmask_dir = {tmp}/masks\n"
                "corrected_mask_fits = ${paths:effcovmask_dir}/mask.fits\n"
                "corrected_mask_hips = ${effcovmask_dir}/mask_hips\n"
            )
            fits_path, hips_out = gmh._read_config(ini)
            self.assertEqual(fits_path, Path(tmp, "masks", "mask.fits"))
            self.assertEqual(hips_out, Path(tmp, "masks", "mask_hips"))

    def test_output_is_never_nested_in_an_existing_folder(self):
        for existing in ([], ["properties", "Norder3"]):  # empty folder, earlier HiPS
            with self.subTest(existing=existing), tempfile.TemporaryDirectory() as tmp:
                staging, hips_out = Path(tmp, ".rgb_input"), Path(tmp, "rgb")
                staging.mkdir()
                hips_out.mkdir()
                for name in existing:
                    Path(hips_out, name).touch()
                jar = Path(tmp, "Aladin.jar")
                jar.touch()

                def fake_run(cmd, cwd):
                    Path(cwd, "rgb_tmp").mkdir()
                    Path(cwd, "rgb_tmp", "properties").write_text("new")
                    return mock.Mock(returncode=0)

                with mock.patch.object(gmh.subprocess, "run", fake_run):
                    gmh._run_hipsgen(
                        jar, staging, hips_out, out_name="rgb_tmp", required_file="properties"
                    )
                self.assertEqual([f.name for f in hips_out.iterdir()], ["properties"])
                self.assertEqual(Path(hips_out, "properties").read_text(), "new")
                self.assertFalse(Path(tmp, "rgb_tmp").exists())

    def test_unfinished_hipsgen_output_keeps_existing_hips(self):
        with tempfile.TemporaryDirectory() as tmp:
            staging = Path(tmp, ".rgb_input")
            staging.mkdir()
            hips_out = Path(tmp, "rgb")
            Path(hips_out, "Norder3").mkdir(parents=True)
            Path(hips_out, "properties").write_text("old\n")
            jar = Path(tmp, "Aladin.jar")
            jar.touch()

            def aborted_run(cmd, cwd):
                Path(cwd, "rgb_tmp", "Norder12").mkdir(parents=True)  # no properties
                return mock.Mock(returncode=0)

            with mock.patch.object(gmh.subprocess, "run", side_effect=aborted_run):
                with self.assertRaises(SystemExit):
                    gmh._run_hipsgen(
                        jar, staging, hips_out, out_name="rgb_tmp", required_file="properties"
                    )
            self.assertEqual(Path(hips_out, "properties").read_text(), "old\n")
            self.assertFalse(Path(tmp, "rgb_tmp").exists())

    def test_batches_cover_every_tile_once(self):
        pairs = list(range(1545))
        batches = [gch.select_batch(pairs, 200, b) for b in range(9)]
        self.assertEqual(batches[0][1], 8)
        self.assertEqual(sum((b for b, _ in batches), []), pairs)
        self.assertEqual(batches[8][0], [])

    def test_concat_command_and_hips_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            hips_out = Path(tmp, "rgb")
            batch = Path(tmp, "rgb_batch3")
            self.assertIsNone(gch.hips_order(hips_out))
            hips_out.mkdir()
            Path(hips_out, "properties").write_text("hips_order           = 12\nhips_order_min = 0\n")
            self.assertEqual(gch.hips_order(hips_out), 12)

            jar = Path(tmp, "Aladin.jar")
            jar.touch()
            popen = FakePopen(["RUN   : === CONCAT ===\n", "DONE  : CONCAT done (in 1m)\n"])
            with mock.patch.object(gch.subprocess, "Popen", popen):
                gch.concat_hipsgen(jar, batch, hips_out, java_opts=["-Xmx4g"])
            self.assertEqual(popen.cmd[:2], ["java", "-Xmx4g"])
            self.assertEqual(popen.cmd[-3:], ["in=rgb_batch3", "out=rgb", "CONCAT"])
            self.assertEqual(popen.kwargs["cwd"], Path(tmp))

    def test_concat_abort_is_an_error_despite_exit_0(self):
        # hipsgen exits 0 when CONCAT aborts (e.g. on a missing Moc.fits)
        with tempfile.TemporaryDirectory() as tmp:
            jar = Path(tmp, "Aladin.jar")
            jar.touch()
            popen = FakePopen(["ABORT : CONCAT abort (after 5h 20m)\n"])
            with mock.patch.object(gch.subprocess, "Popen", popen), self.assertRaises(SystemExit):
                gch.concat_hipsgen(jar, Path(tmp, "rgb_batch1"), Path(tmp, "rgb"))

    def _run_main(self, tmp, *args, concat="DONE  : CONCAT done (in 1m)\n"):
        """Run main() on tmp/in -> tmp/rgb with a fake hipsgen; returns the images built."""
        built = []

        def fake_hipsgen(jar, staging, build_dir, **kwargs):
            built.extend(sorted(f.stem for f in staging.iterdir()))
            gch.shutil.rmtree(build_dir, ignore_errors=True)  # as the real one does
            Path(build_dir).mkdir()
            Path(build_dir, "properties").write_text("hips_order = 12\n")
            Path(build_dir, "Moc.fits").touch()

        jar = Path(tmp, "Aladin.jar")
        jar.touch()
        argv = ["x", "--input", f"{tmp}/in", "--output", f"{tmp}/rgb", "--aladin-jar", str(jar)]
        with (
            mock.patch.object(sys, "argv", [*argv, *args]),
            mock.patch.object(gch.shutil, "which", return_value="java"),
            mock.patch.object(gch, "_run_hipsgen", fake_hipsgen),
            mock.patch.object(gch.subprocess, "Popen", FakePopen([concat])),
        ):
            gch.main()
        return built

    @staticmethod
    def _add_images(tmp, *names):
        Path(tmp, "in").mkdir(exist_ok=True)
        stems = [f"EUC_MER_COLOR-NISP_TILE{n}" for n in names]
        for stem in stems:
            Path(tmp, "in", f"{stem}.png").touch()
            Path(tmp, "in", f"{stem}.hhh").touch()
        return stems

    def test_append_adds_only_new_images(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = self._add_images(tmp, 5, 6)
            self.assertEqual(self._run_main(tmp), old)
            # New tiles sort before and between the old ones: batch slices would shift
            new = self._add_images(tmp, 1, 3, 55)
            self.assertEqual(self._run_main(tmp, "--append", "--batch-size", "2"), new[:2])
            self.assertEqual(self._run_main(tmp, "--append", "--batch-size", "2"), new[2:])
            self.assertEqual(self._run_main(tmp, "--append", "--batch-size", "2"), [])
            self.assertEqual(gch.included_images(Path(tmp, "rgb")), set(old + new))
            self.assertFalse(Path(tmp, "rgb_append").exists())

    def test_failed_append_is_retried(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = self._add_images(tmp, 5)
            self._run_main(tmp)
            new = self._add_images(tmp, 6)
            with self.assertRaises(SystemExit):
                self._run_main(tmp, "--append", concat="ABORT : CONCAT abort (after 5h)\n")
            self.assertEqual(gch.included_images(Path(tmp, "rgb")), set(old))
            self.assertEqual(self._run_main(tmp, "--append"), new)

    def test_append_to_a_hips_without_source_list_reads_the_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            stems = self._add_images(tmp, "7_P0000", "7_P0001", "8_P0000")
            hips = Path(tmp, "rgb")
            cells = Path(hips, "HpxFinder", "Norder12", "Dir0")
            cells.mkdir(parents=True)
            Path(hips, "properties").write_text("hips_order = 12\n")
            Path(hips, "Moc.fits").touch()
            line = '{{ "name": "{0}", "path": ".in/{0}.png", "ra": "15.8" }}\n'
            Path(cells, "Npix1").write_text(line.format(stems[0]) + line.format(stems[1]))
            Path(cells, "Npix2").write_text(line.format(stems[1]))
            self.assertEqual(self._run_main(tmp, "--append"), stems[2:])
            self.assertEqual(
                Path(hips, gch.SOURCES_FILE).read_text().split(), sorted(stems)
            )

    def test_append_refuses_a_mismatched_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._add_images(tmp, 5)
            with self.assertRaises(SystemExit):  # no HiPS yet
                self._run_main(tmp, "--append")
            self._run_main(tmp)
            for held in ("EUC_MER_COLOR-VIS-LUM_TILE5", "EUC_MER_COLOR-NISP_TILE5_P0000"):
                Path(tmp, "rgb", gch.SOURCES_FILE).write_text(f"{held}\n")
                with self.assertRaises(SystemExit):
                    self._run_main(tmp, "--append")
            with self.assertRaises(SystemExit):  # one mode at a time
                self._run_main(tmp, "--append", "--batch", "1", "--batch-size", "2")

    def test_missing_moc_is_rebuilt_and_kept_by_fits_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            hips_out = Path(tmp, "rgb")
            Path(hips_out, "HpxFinder").mkdir(parents=True)
            jar = Path(tmp, "Aladin.jar")
            jar.touch()
            popen = FakePopen(["DONE  : MOC done (in 22ms)\n"])
            with mock.patch.object(gch.subprocess, "Popen", popen):
                gch.ensure_moc(jar, hips_out)
            self.assertEqual(popen.cmd[-2:], ["out=rgb", "MOC"])

            # With a MOC present, nothing is run; FITS cleanup keeps both MOCs
            for name in ("Moc.fits", "HpxFinder/Moc.fits", "Allsky.fits"):
                Path(hips_out, name).touch()
            popen.cmd = None
            with mock.patch.object(gch.subprocess, "Popen", popen):
                gch.ensure_moc(jar, hips_out)
            self.assertIsNone(popen.cmd)
            gmh._remove_fits_tiles(hips_out)
            self.assertEqual(
                sorted(str(f.relative_to(hips_out)) for f in hips_out.rglob("*.fits")),
                ["HpxFinder/Moc.fits", "Moc.fits"],
            )

    def test_mask_png_tiles_built_when_hipsgen_stopped_early(self):
        # hipsgen aborts at index.html after the FITS tiles, so its PNG step never runs
        with tempfile.TemporaryDirectory() as tmp:
            hips_out = Path(tmp, "mask_hips")
            tile_dir = Path(hips_out, "Norder3", "Dir0")
            tile_dir.mkdir(parents=True)
            Path(tile_dir, "Npix12.fits").touch()
            jar = Path(tmp, "Aladin.jar")
            jar.touch()

            def png_step(cmd, cwd):
                Path(tile_dir, "Npix12.png").touch()
                return mock.Mock(returncode=0)

            with mock.patch.object(gmh.subprocess, "run", side_effect=png_step) as run:
                gmh._ensure_png_tiles(jar, hips_out)
                self.assertEqual(run.call_args[0][0][-2:], ["out=mask_hips", "PNG"])
                self.assertEqual(run.call_args[1]["cwd"], Path(tmp))
                # PNG tiles present: nothing to do
                run.reset_mock()
                gmh._ensure_png_tiles(jar, hips_out)
                run.assert_not_called()

    def test_mask_without_png_tiles_keeps_fits_and_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            hips_out = Path(tmp, "mask_hips")
            tile_dir = Path(hips_out, "Norder3", "Dir0")
            tile_dir.mkdir(parents=True)
            Path(tile_dir, "Npix12.fits").touch()
            jar = Path(tmp, "Aladin.jar")
            jar.touch()
            failed = mock.Mock(return_value=mock.Mock(returncode=0))
            with mock.patch.object(gmh.subprocess, "run", failed), self.assertRaises(SystemExit):
                gmh._ensure_png_tiles(jar, hips_out)
            self.assertTrue(Path(tile_dir, "Npix12.fits").exists())

            # Nothing at all: no hipsgen PNG run, still an error
            Path(tile_dir, "Npix12.fits").unlink()
            failed.reset_mock()
            with mock.patch.object(gmh.subprocess, "run", failed), self.assertRaises(SystemExit):
                gmh._ensure_png_tiles(jar, hips_out)
            failed.assert_not_called()

    def test_mask_rebuild_replaces_existing_hips(self):
        with tempfile.TemporaryDirectory() as tmp:
            hips_out = Path(tmp, "mask_hips")
            Path(hips_out, "Norder5").mkdir(parents=True)
            Path(hips_out, "properties").write_text("hips_order = 5\n")
            self.assertEqual(gmh._resolve_output_dir(hips_out), hips_out)
            other = Path(tmp, "other")
            other.mkdir()
            Path(other, "notes.txt").touch()
            self.assertEqual(gmh._resolve_output_dir(other), other / "hipsgen_output")

    def test_mask_hipsgen_command_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            fits_path = Path(tmp, "mask.fits")
            fits_path.touch()
            jar = Path(tmp, "Aladin.jar")
            jar.touch()

            def fake_run(cmd, cwd):
                Path(cwd, "mask").mkdir()
                return mock.Mock(returncode=0)

            with mock.patch.object(gmh.subprocess, "run", side_effect=fake_run) as run:
                gmh._run_hipsgen(jar, fits_path, Path(tmp, "out"))
            self.assertEqual(
                run.call_args[0][0],
                [
                    "java",
                    "-jar",
                    str(jar.resolve()),
                    "-hipsgen",
                    "in=mask.fits",
                    "out=mask",
                    "id=mask",
                ],
            )


if __name__ == "__main__":
    unittest.main()
