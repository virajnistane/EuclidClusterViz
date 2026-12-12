"""Standard-view mosaic provider "local_color": low-res colour PNGs of MER tiles."""

import base64
import os
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from astropy import wcs
from astropy.io import fits
from PIL import Image

from cluster_visualization.callbacks.mosaic_callback import MOSAICCallbacks
from cluster_visualization.src.config import Config
from cluster_visualization.src.mermosaic import MOSAICHandler
from cluster_visualization.ui.data_controls import (
    COLOR_PROVIDER_OPTION,
    COLOR_TILES_MISSING_HINT,
    COLOR_TILES_UNSET_HINT,
    MOSAIC_PROVIDER_OPTIONS,
)

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
)
import make_mer_color_tiles as mct  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
TILE = 102023979
N = 400
PIXEL = 1.0 / 3600.0  # low-res MER pixel, 1 arcsec
RED_STAR = (50, 60)  # FITS (x, y), 0-based
BLUE_STAR = (330, 300)
BLANK_COLUMNS = 30  # no data in any band: alpha 0


def _header():
    h = fits.Header()
    h["NAXIS"] = 2
    h["NAXIS1"] = N
    h["NAXIS2"] = N
    h["CTYPE1"] = "RA---TAN"
    h["CTYPE2"] = "DEC--TAN"
    h["CRPIX1"] = N / 2 + 0.5
    h["CRPIX2"] = N / 2 + 0.5
    h["CRVAL1"] = 59.3969696
    h["CRVAL2"] = -48.0
    h["CD1_1"] = -PIXEL
    h["CD1_2"] = 0.0
    h["CD2_1"] = 0.0
    h["CD2_2"] = PIXEL
    return h


def _write_tile(folder, preset="nisp", tile=TILE):
    """Grey sky with a red and a blue star, written north-up like make_mer_color_tiles."""
    rgba = np.full((N, N, 4), 40, dtype=np.uint8)  # row 0 = FITS y = 0
    rgba[..., 3] = 255
    for (x, y), colour in ((RED_STAR, (255, 0, 0)), (BLUE_STAR, (0, 0, 255))):
        rgba[y - 3 : y + 4, x - 3 : x + 4, :3] = colour
    rgba[:, :BLANK_COLUMNS] = 0
    name = MOSAICHandler.COLOR_TILE_PATTERN.format(preset=preset.upper(), tile=tile)
    mct.write_png(rgba[::-1], _header(), Path(folder, name))


def _handler(folder):
    handler = MOSAICHandler.__new__(MOSAICHandler)
    handler.default_mosaic_provider = "local_fits"
    handler.default_esa_source = "CDS/P/DSS2/color"
    handler.esa_cutout_format = "jpg"
    handler.traces_cache = {}
    handler.color_tiles_dir = folder
    return handler


class ColorProviderTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name
        _write_tile(self.folder)
        self.handler = _handler(self.folder)

    def _image(self, **kwargs):
        spec = self.handler.create_mosaic_image_trace(TILE, provider="local_color", **kwargs)
        png = base64.b64decode(spec["source"].split(",", 1)[1])
        return spec, np.asarray(Image.open(BytesIO(png)))

    def _pixel(self, spec, shape, star):
        """Output (row, column) where the layout image shows a FITS pixel."""
        ra, dec = wcs.WCS(_header()).wcs_pix2world(star[0], star[1], 0)
        col = (spec["x"] - ra) / spec["sizex"] * shape[1] - 0.5
        row = (spec["y"] - dec) / spec["sizey"] * shape[0] - 0.5
        return int(round(float(row))), int(round(float(col)))

    def test_provider_aliases(self):
        for alias in ("local_color", "color", "Colour"):
            self.assertEqual(self.handler._normalize_provider(alias), "local_color")
        self.assertEqual(self.handler._normalize_provider("unknown"), "local_fits")

    def test_colour_image_is_placed_by_its_embedded_wcs(self):
        spec, img = self._image(tileid="7")
        self.assertEqual(img.shape, (N, N, 4))
        self.assertEqual(spec["name"], f"Mosaic (MER colour) {TILE} CL7")

        red = self._pixel(spec, img.shape, RED_STAR)
        self.assertGreater(img[red][0], 200)
        self.assertLess(img[red][2], 50)
        blue = self._pixel(spec, img.shape, BLUE_STAR)
        self.assertGreater(img[blue][2], 200)
        self.assertLess(img[blue][0], 50)

        # North up, east left: the red star (south, at larger RA) is below and left of the blue
        self.assertGreater(red[0], blue[0])
        self.assertLess(red[1], blue[1])

    def test_blank_and_outside_pixels_are_transparent(self):
        spec, img = self._image()
        blank = self._pixel(spec, img.shape, (BLANK_COLUMNS // 2, N // 2))
        self.assertEqual(img[blank][3], 0)
        centre = self._pixel(spec, img.shape, (N // 2, N // 2))
        self.assertEqual(img[centre][3], 255)

    def test_presets_are_the_sources(self):
        self.assertEqual(
            [s["id"] for s in self.handler.get_available_mosaic_sources("local_color")], ["nisp"]
        )
        _write_tile(self.folder, preset="vis-lum")
        _write_tile(self.folder, preset="hjvis", tile=102000001)
        sources = self.handler.get_available_mosaic_sources("local_color")
        self.assertEqual([s["id"] for s in sources], ["nisp", "vis-lum", "hjvis"])
        self.assertEqual(sources[1]["label"], MOSAICHandler.COLOR_PRESET_LABELS["vis-lum"])

    def test_aladin_preset_is_the_default_source(self):
        _write_tile(self.folder, preset="vis-lum")
        _write_tile(self.folder, preset="hjvis", tile=102000001)
        hips = Path(self.folder, "DpdMerBksMosaic_hjvis_hips")
        hips.mkdir()
        self.handler.config = SimpleNamespace(color_hips_path=str(hips))
        self.assertEqual(self.handler.color_hips_preset(), "hjvis")
        ids = [s["id"] for s in self.handler.get_available_mosaic_sources("local_color")]
        self.assertEqual(ids, ["hjvis", "nisp", "vis-lum"])

        # Folder name without a preset: hipsgen's obs_title in properties tells
        plain = Path(self.folder, "rgb")
        plain.mkdir()
        Path(plain, "properties").write_text("obs_title            = EUC_vis-lum_hips_tmp\n")
        self.handler.config = SimpleNamespace(color_hips_path=str(plain))
        self.assertEqual(self.handler.color_hips_preset(), "vis-lum")
        Path(plain, "properties").write_text("obs_title = rgb\n")
        self.assertIsNone(self.handler.color_hips_preset())

    def test_unknown_source_falls_back_to_first_preset(self):
        info = self.handler.get_mosaic_fits_data_by_mertile(
            TILE, provider="local_color", source_id="local_mer"
        )
        self.assertEqual(info["source_id"], "nisp")
        self.assertEqual(info["data"].shape, (N, N, 4))

    def test_missing_tile_or_folder_gives_no_image(self):
        self.assertIsNone(self.handler.create_mosaic_image_trace(1, provider="local_color"))
        handler = _handler(None)
        self.assertFalse(handler.has_color_tiles())
        self.assertIsNone(handler.create_mosaic_image_trace(TILE, provider="local_color"))
        self.assertEqual(
            [s["id"] for s in handler.get_available_mosaic_sources("local_color")], ["nisp"]
        )

    def test_png_without_wcs_is_rejected(self):
        name = MOSAICHandler.COLOR_TILE_PATTERN.format(preset="NISP", tile=5)
        Image.new("RGBA", (20, 20)).save(Path(self.folder, name))
        self.assertIsNone(self.handler.create_mosaic_image_trace(5, provider="local_color"))


class ColorTilesConfigTest(unittest.TestCase):
    def _config_with(self, line):
        text = (REPO / "config.ini").read_text()
        with tempfile.NamedTemporaryFile("w", suffix=".ini", delete=False) as f:
            f.write(text.replace("color_tiles =", line, 1))
        self.addCleanup(os.unlink, f.name)
        return Config(f.name)

    def test_color_tiles_path_is_read_and_expanded(self):
        config = self._config_with("color_tiles = ~/color_tiles")
        self.assertEqual(config.color_tiles_path, os.path.expanduser("~/color_tiles"))

    def test_empty_color_tiles_is_none(self):
        self.assertIsNone(self._config_with("color_tiles =").color_tiles_path)


class _CollectingApp:
    """Stand-in Dash app that keeps server callbacks by function name."""

    def __init__(self):
        self.callbacks = {}

    def callback(self, *args, **kwargs):
        def deco(func):
            self.callbacks[func.__name__] = func
            return func

        return deco

    def clientside_callback(self, *args, **kwargs):
        pass


class ProviderDropdownTest(unittest.TestCase):
    def _init(self, has_tiles, default="local_color", tiles_dir="/data/color_tiles"):
        app = _CollectingApp()
        handler = SimpleNamespace(
            has_color_tiles=lambda: has_tiles,
            default_mosaic_provider=default,
            color_tiles_dir=tiles_dir,
        )
        handler._normalize_provider = lambda p: MOSAICHandler._normalize_provider(handler, p)
        MOSAICCallbacks(app, None, handler, None, None)
        return app.callbacks["init_mosaic_provider_options"]("mosaic-provider-selector")

    def test_colour_first_and_default_when_configured(self):
        options, value = self._init(True)
        self.assertEqual(options, [COLOR_PROVIDER_OPTION] + MOSAIC_PROVIDER_OPTIONS)
        self.assertEqual(
            [o["label"] for o in options],
            ["Local MER colour (PNG)", "Local MER Fits (VIS)", "ESA Sky (Public HiPS)"],
        )
        self.assertEqual(value, "local_color")

    def test_colour_disabled_with_hint_without_colour_tiles(self):
        for tiles_dir, hint in ((None, COLOR_TILES_UNSET_HINT), ("/gone", COLOR_TILES_MISSING_HINT)):
            options, value = self._init(False, tiles_dir=tiles_dir)
            self.assertEqual(
                options[0], {**COLOR_PROVIDER_OPTION, "disabled": True, "title": hint}
            )
            self.assertEqual(options[1:], MOSAIC_PROVIDER_OPTIONS)
            self.assertEqual(value, "local_fits")
        self.assertEqual(COLOR_TILES_UNSET_HINT, "[paths] color_tiles not set in configs")

    def test_configured_default_is_kept(self):
        self.assertEqual(self._init(True, default="esa_sky")[1], "esa_sky")


if __name__ == "__main__":
    unittest.main()
