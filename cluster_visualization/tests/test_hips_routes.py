"""Tests for the local HiPS routes (/hips/mask, /hips/rgb) and the colour HiPS config."""

import os
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import dash
from flask import Flask

from cluster_visualization.src.config import Config
from cluster_visualization.ui.data_controls import ALADIN_SURVEY_OPTIONS, COLOR_HIPS_OPTION
from cluster_visualization.utils.hips_routes import hips_url, register_hips_routes

REPO = Path(__file__).resolve().parents[2]


class HipsRoutesTest(unittest.TestCase):
    def test_serves_configured_directories_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "properties").write_text("hips_tile_format = png\n")
            config = SimpleNamespace(mask_hips_path=None, color_hips_path=tmp)
            server = Flask(__name__)
            register_hips_routes(server, config)

            client = server.test_client()
            resp = client.get("/hips/rgb/properties")
            self.assertEqual(resp.status_code, 200)
            self.assertIn(b"hips_tile_format", resp.data)
            resp.close()
            self.assertEqual(client.get("/hips/mask/properties").status_code, 404)

    def test_missing_directory_is_logged(self):
        from loguru import logger

        messages = []
        sink = logger.add(messages.append, level="WARNING")
        self.addCleanup(logger.remove, sink)
        config = SimpleNamespace(mask_hips_path=None, color_hips_path="/no/such/hips_rgb")
        register_hips_routes(Flask(__name__), config)
        self.assertEqual(len(messages), 1)
        self.assertIn("/no/such/hips_rgb", messages[0])

    def test_hips_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = SimpleNamespace(
                mask_hips_path=tmp, color_hips_path=os.path.join(tmp, "missing")
            )
            self.assertEqual(hips_url(config, "mask"), "/hips/mask")
            self.assertIsNone(hips_url(config, "rgb"))
            self.assertIsNone(hips_url(None, "rgb"))
        self.assertEqual(COLOR_HIPS_OPTION["value"], "/hips/rgb")
        self.assertNotIn(COLOR_HIPS_OPTION, ALADIN_SURVEY_OPTIONS)


class ColorHipsConfigTest(unittest.TestCase):
    def _config_with(self, line):
        text = (REPO / "config_local.ini").read_text()
        with tempfile.NamedTemporaryFile("w", suffix=".ini", delete=False) as f:
            text = re.sub(r"(?m)^color_hips\s*=.*\n", "", text)
            f.write(text.replace("[paths]\n", f"[paths]\n{line}\n", 1))
        self.addCleanup(os.unlink, f.name)
        return Config(f.name)

    def test_color_hips_path_is_read_and_expanded(self):
        config = self._config_with("color_hips = ~/hips_rgb")
        self.assertEqual(config.color_hips_path, os.path.expanduser("~/hips_rgb"))

    def test_empty_color_hips_is_none(self):
        self.assertIsNone(self._config_with("color_hips =").color_hips_path)


class _CollectingApp:
    """Stand-in Dash app that keeps server callbacks by function name."""

    def __init__(self):
        self.callbacks = {}
        self.server = MagicMock()

    def callback(self, *args, **kwargs):
        def deco(func):
            self.callbacks[func.__name__] = func
            return func

        return deco

    def clientside_callback(self, *args, **kwargs):
        pass


class SurveyDropdownTest(unittest.TestCase):
    def _survey_callback(self, config):
        from cluster_visualization.callbacks.ui_callbacks import UICallbacks

        app = _CollectingApp()
        UICallbacks(app, config=config)
        return app.callbacks["_init_aladin_survey_options"]

    def test_local_colour_hips_offered_and_default_when_configured(self):
        with tempfile.TemporaryDirectory() as tmp:
            cb = self._survey_callback(SimpleNamespace(mask_hips_path=None, color_hips_path=tmp))
        options, value = cb(None)  # page load
        self.assertEqual(options, ALADIN_SURVEY_OPTIONS + [COLOR_HIPS_OPTION])
        self.assertEqual(value, COLOR_HIPS_OPTION["value"])
        options, value = cb(1)  # preload tick: keep whatever the user picked
        self.assertEqual(options, ALADIN_SURVEY_OPTIONS + [COLOR_HIPS_OPTION])
        self.assertIs(value, dash.no_update)

    def test_no_change_without_colour_hips(self):
        cb = self._survey_callback(SimpleNamespace(mask_hips_path=None, color_hips_path=None))
        self.assertEqual(cb(None), (dash.no_update, dash.no_update))


if __name__ == "__main__":
    unittest.main()
