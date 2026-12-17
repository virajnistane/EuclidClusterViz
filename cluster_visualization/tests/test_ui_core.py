"""
Tests for UI and core modules.

Tests the UI layout generation and core application functionality.
"""

import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

# Add the source directory to the path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "cluster_visualization"))

try:
    from ui.layout import AppLayout

    UI_AVAILABLE = True
except ImportError:
    UI_AVAILABLE = False

try:
    from cluster_visualization.core import app as core_app
    from cluster_visualization.core.app import ClusterVisualizationCore

    CORE_AVAILABLE = True
except ImportError:
    CORE_AVAILABLE = False


class TestAppLayout(unittest.TestCase):
    """Test cases for AppLayout class"""

    def setUp(self):
        """Set up test fixtures"""
        if not UI_AVAILABLE:
            self.skipTest("UI layout not available")

    def test_create_layout(self):
        """Test layout creation"""
        layout = AppLayout.create_layout()

        self.assertIsNotNone(layout)
        # Layout should be a Dash component
        self.assertTrue(hasattr(layout, "children"))

    def test_create_algorithm_section(self):
        """Test algorithm selection section creation"""
        section = AppLayout._create_algorithm_section()

        self.assertIsNotNone(section)
        self.assertTrue(hasattr(section, "children"))

        # Should contain a dropdown with PZWAV and AMICO options
        # This would require deeper inspection of the component tree
        # For now, just verify it creates something
        self.assertIsNotNone(section)

    def test_create_snr_section(self):
        """Test SNR filtering section creation"""
        section = AppLayout._create_snr_section()

        self.assertIsNotNone(section)
        self.assertTrue(hasattr(section, "children"))

    def test_create_display_options_section(self):
        """Test display options section creation"""
        section = AppLayout._create_display_options_section()

        self.assertIsNotNone(section)
        self.assertTrue(hasattr(section, "children"))

    def test_create_mer_controls_section(self):
        """Test MER controls section creation"""
        section = AppLayout._create_mer_controls_section()

        self.assertIsNotNone(section)
        self.assertTrue(hasattr(section, "children"))

    def test_create_main_render_section(self):
        """Test main render section creation"""
        section = AppLayout._create_main_render_section()

        self.assertIsNotNone(section)
        self.assertTrue(hasattr(section, "children"))


class TestClusterVisualizationCore(unittest.TestCase):
    """Test cases for ClusterVisualizationCore class"""

    def setUp(self):
        """Set up test fixtures"""
        if not CORE_AVAILABLE:
            self.skipTest("Core module not available")

        self.mock_app = MagicMock()
        self.core = ClusterVisualizationCore(self.mock_app)

    def test_core_initialization(self):
        """Test core initialization"""
        self.assertIsNotNone(self.core)
        self.assertEqual(self.core.app, self.mock_app)

    def run_core(self, path, debug):
        with (
            patch.object(core_app, "socket_path", return_value=path),
            patch.dict(os.environ),
            patch("builtins.print"),
        ):
            self.core.run(debug=debug)
            return os.environ["HOST"], os.environ["PORT"]

    def test_run_serves_on_the_socket(self):
        """The server gets the user's socket, also through Dash's HOST/PORT variables"""
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "clusterviz-test", "app.sock")
            env = self.run_core(path, debug=False)

        self.assertEqual(env, (f"unix://{path}", "8050"))
        self.mock_app.run_server.assert_called_once_with(
            host=f"unix://{path}",
            port=8050,
            debug=False,
            use_reloader=False,
            dev_tools_hot_reload=False,
            dev_tools_ui=False,
            dev_tools_props_check=False,
        )

    def test_run_stops_when_the_socket_is_not_usable(self):
        """A folder that is not the user's own ends the app before the server starts"""
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, "clusterviz-test")
            os.symlink(tmp, folder)
            with self.assertRaises(SystemExit):
                self.run_core(os.path.join(folder, "app.sock"), debug=False)
        self.mock_app.run_server.assert_not_called()


class TestIntegration(unittest.TestCase):
    """Integration tests for UI and core modules"""

    def test_layout_and_core_compatibility(self):
        """Test that layout and core modules can work together"""
        if not UI_AVAILABLE or not CORE_AVAILABLE:
            self.skipTest("UI or Core modules not available")

        # Test that layout can be created
        layout = AppLayout.create_layout()
        self.assertIsNotNone(layout)

        # Test that core can be initialized
        mock_app = MagicMock()
        core = ClusterVisualizationCore(mock_app)
        self.assertIsNotNone(core)

        # Test that they can be used together
        # This would typically be done in the main application initialization
        mock_app.layout = layout
        self.assertEqual(mock_app.layout, layout)


if __name__ == "__main__":
    unittest.main()
