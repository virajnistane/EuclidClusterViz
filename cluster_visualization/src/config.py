#!/usr/bin/env python3
"""
Configuration file for Cluster Visualization tools

This file contains all user-specific paths and settings that need to be
configured for different users or environments.

The configuration is read from config.ini (or config_local.ini if it exists).
"""

import configparser
import os
import subprocess
from typing import Any, Dict, Optional, List

from loguru import logger


def get_git_repo_root():
    """Get the root directory of the current git repository"""
    try:
        # Try to get the git repository root
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            cwd=os.path.dirname(os.path.abspath(__file__)),
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except (subprocess.SubprocessError, FileNotFoundError):
        pass

    # Fallback: assume config.py is in the project root
    return os.path.dirname(os.path.abspath(__file__))


class Config:
    """Configuration class for cluster visualization paths and settings"""

    def __init__(self, config_file=None):
        # Auto-detect project root from git repository
        self._detected_project_root = get_git_repo_root()

        # Load configuration from INI file
        self._load_config(config_file)

        # Validate and set up paths
        self._setup_paths()

    def _load_config(self, config_file=None):
        """Load configuration from INI file"""
        self.config_parser = configparser.ConfigParser(
            interpolation=configparser.ExtendedInterpolation()
        )

        if config_file is None:
            # Try config_local.ini first (gitignored), then config.ini
            config_files = [
                os.path.join(self._detected_project_root, "config_local.ini"),
                os.path.join(self._detected_project_root, "config.ini"),
            ]

            for config_file in config_files:
                if os.path.exists(config_file):
                    logger.info(f"Configuration file: {config_file}")
                    self.config_parser.read(config_file)
                    self._config_file_used = config_file
                    break
            else:
                raise FileNotFoundError(
                    f"No configuration file found. Expected one of: {config_files}\n"
                    f"Please create config_local.ini or ensure config.ini exists."
                )
        else:
            if not os.path.exists(config_file):
                raise FileNotFoundError(f"Configuration file not found: {config_file}")
            logger.info(f"Configuration file: {config_file}")
            self.config_parser.read(config_file)
            self._config_file_used = config_file

    def _expand_path(self, path_str):
        """Expand environment variables and resolve paths"""
        if path_str:
            return os.path.expandvars(os.path.expanduser(path_str))
        return path_str

    def _setup_paths(self):
        """Set up all derived paths from configuration"""

        # Read paths from configuration
        self._base_workspace = self._expand_path(self.config_parser.get("paths", "base_workspace"))
        self._data_base_dir = self._expand_path(self.config_parser.get("paths", "data_base_dir"))

        # LE3 input data directories

        if self.config_parser.has_option("paths", "catred_dir"):
            self.catred_dir = self._expand_path(self.config_parser.get("paths", "catred_dir"))
        else:
            self.catred_dir = None

        if self.config_parser.has_option("paths", "effcovmask_dir"):
            self.effcovmask_dir = self._expand_path(
                self.config_parser.get("paths", "effcovmask_dir")
            )
        else:
            self.effcovmask_dir = None

        if self.config_parser.has_option("paths", "mosaic_dir"):
            self.mosaic_dir = self._expand_path(self.config_parser.get("paths", "mosaic_dir"))
        else:
            self.mosaic_dir = None

        # LE3 PFs working directories

        if self.config_parser.has_option("paths", "detintile_dir"):
            self.detintile_dir = self._expand_path(self.config_parser.get("paths", "detintile_dir"))
        else:
            self.detintile_dir = None

        if self.config_parser.has_option("paths", "mergedetcat_dir"):
            self.mergedetcat_dir = self._expand_path(
                self.config_parser.get("paths", "mergedetcat_dir")
            )
        else:
            self.mergedetcat_dir = None

        if self.config_parser.has_option("paths", "gluematchcat_dir"):
            self.gluematchcat_dir = self._expand_path(
                self.config_parser.get("paths", "gluematchcat_dir")
            )
        else:
            self.gluematchcat_dir = None

        if self.config_parser.has_option("paths", "characterization_dir"):
            self.characterization_dir = self._expand_path(
                self.config_parser.get("paths", "characterization_dir")
            )
        else:
            self.characterization_dir = None

        _RICHCL_PARAMS_DEFAULT = (
            "/cvmfs/euclid-dev.in2p3.fr/EDEN-3.1/opt/euclid/LE3_RICH_CL/5.1/"
            "InstallArea/x86_64-conda_ry9-gcc11-o2g/auxdir/"
            "parameters_detcl_forPipeline.cfg"
        )
        if self.config_parser.has_option("misc", "richcl_params_file"):
            _val = self._expand_path(self.config_parser.get("misc", "richcl_params_file"))
            self.richcl_params_file = _val if _val else _RICHCL_PARAMS_DEFAULT
        else:
            self.richcl_params_file = _RICHCL_PARAMS_DEFAULT

        if self.config_parser.has_option("paths", "corrected_mask_hips"):
            _val = self.config_parser.get("paths", "corrected_mask_hips").strip()
            self.mask_hips_path = _val if _val else None
        else:
            self.mask_hips_path = None

        if self.config_parser.has_option("paths", "color_hips"):
            _val = self.config_parser.get("paths", "color_hips").strip()
            self.color_hips_path = self._expand_path(_val) if _val else None
        else:
            self.color_hips_path = None

        if self.config_parser.has_option("paths", "color_tiles"):
            _val = self.config_parser.get("paths", "color_tiles").strip()
            self.color_tiles_path = self._expand_path(_val) if _val else None
        else:
            self.color_tiles_path = None

        # Project paths - use auto-detected git repository root
        self.project_root = self._detected_project_root

    def get_gluematchcat_clusters_xml(self):
        """Get path to GlueMatchCat clusters XML file"""
        if self.config_parser.has_option("files", "gluematchcat_clusters"):
            xmlname = self.config_parser.get("files", "gluematchcat_clusters")
            if not xmlname:
                return None
            expanded_path = self._expand_path(xmlname)
            if os.path.isabs(expanded_path):
                return expanded_path
            else:
                if self.gluematchcat_dir:
                    return os.path.join(self.gluematchcat_dir, xmlname)
                else:
                    return None
        else:
            return None

    def get_gluematchcat_members_xml(self):
        """Get path to GlueMatchCat members XML file"""
        if self.config_parser.has_option("files", "gluematchcat_members"):
            xmlname = self.config_parser.get("files", "gluematchcat_members")
            if not xmlname:
                return None
            expanded_path = self._expand_path(xmlname)
            if os.path.isabs(expanded_path):
                return expanded_path
            else:
                if self.gluematchcat_dir:
                    return os.path.join(self.gluematchcat_dir, xmlname)
                else:
                    return None
        else:
            return None

    def _parse_list_value(self, value: str) -> List[str]:
        """
        Parse a config value that might be a list in various formats.

        Supports:
        - Python list syntax: [item1, item2, item3]
        - Multi-line format with brackets
        - JSON file path

        Args:
            value: The config value string

        Returns:
            List of strings (file paths)
        """
        import ast

        value = value.strip()

        # Check if it's a list in Python syntax
        if value.startswith("[") and value.endswith("]"):
            try:
                # Try to parse as Python literal
                parsed = ast.literal_eval(value)
                if isinstance(parsed, list):
                    # Expand paths and clean whitespace
                    return [self._expand_path(item.strip()) for item in parsed]
            except (ValueError, SyntaxError):
                try:
                    parsed = [i.strip("\n") for i in value.strip("[]").split(",")]
                    assert all(i.endswith(".xml") for i in parsed)
                    return [self._expand_path(item) for item in parsed]
                except Exception:
                    pass

        # Otherwise treat as single path (could be JSON file)
        return [self._expand_path(value)]

    def get_detintile_list_files(self, det_algorithm) -> Dict[str, Any]:
        """
        Get path to detection files list for selected algorithm
        args:
            algorithm (str): 'PZWAV' or 'AMICO' or 'BOTH'
        """
        detintile_key_map = {
            "pzwav": ["detintile_pzwav_list"],
            "amico": ["detintile_amico_list"],
            "both": ["detintile_pzwav_list", "detintile_amico_list"],
        }
        algorithm_lower = det_algorithm.lower()
        if algorithm_lower not in detintile_key_map:
            raise ValueError(f"Unknown algorithm: {det_algorithm}. Supported: PZWAV, AMICO, BOTH")

        filename_keys = detintile_key_map[algorithm_lower]
        # if not isinstance(filename_keys, list):
        #     filename_keys = [filename_keys]

        files_list_dict = {}
        for key in filename_keys:
            if self.config_parser.has_option("files", key):
                raw_value = self.config_parser.get("files", key)
                parsed_list = self._parse_list_value(raw_value)

                # If we got a list from config (not a JSON file path), create temp JSON file
                if len(parsed_list) > 1 or (
                    len(parsed_list) == 1 and not parsed_list[0].endswith(".json")
                ):
                    # Create a temporary JSON file with the list, in the user's private
                    # folder: /tmp itself is shared, and a file there may belong to someone
                    # else. The hash keeps sessions with different configs apart.
                    import hashlib
                    import json

                    from cluster_visualization.utils.app_socket import private_folder

                    content = json.dumps(parsed_list, indent=2)
                    digest = hashlib.sha256(content.encode()).hexdigest()[:12]
                    temp_file = os.path.join(private_folder(), f"{key}_{digest}.json")

                    if not os.path.exists(temp_file):
                        partial = f"{temp_file}.{os.getpid()}"
                        with open(partial, "w") as f:
                            f.write(content)
                        os.replace(partial, temp_file)  # never visible half-written

                    files_list_dict[key] = temp_file
                    logger.debug(
                        f"Created temporary JSON file for {key}: {temp_file} with {len(parsed_list)} files"
                    )
                else:
                    # Single JSON file path - use directly
                    files_list_dict[key] = parsed_list[0]
                    logger.debug(f"Using JSON file for {key}: {parsed_list[0]}")
            else:
                logger.warning(f"No configuration found for {key} in [files] section")

        return files_list_dict

    def get_mergedetcat_xml_files(self, det_algorithm):
        """Get paths to mergedetcat XML files for both algorithms"""
        mergedetcat_key_map = {
            "pzwav": ["mergedetcat_pzwav"],
            "amico": ["mergedetcat_amico"],
            "both": ["mergedetcat_pzwav", "mergedetcat_amico"],
        }
        algorithm_lower = det_algorithm.lower()
        if algorithm_lower not in mergedetcat_key_map:
            raise ValueError(f"Unknown algorithm: {det_algorithm}. Supported: PZWAV, AMICO, BOTH")

        filename_keys = mergedetcat_key_map[algorithm_lower]
        # if not isinstance(filename_keys, list):
        #     filename_keys = [filename_keys]

        files = {}
        for key in filename_keys:
            if self.config_parser.has_option("files", key):
                filename = self.config_parser.get("files", key)
                expanded_path = self._expand_path(filename)
                if os.path.isabs(expanded_path):
                    files[key] = expanded_path
                else:
                    files[key] = os.path.join(self.mergedetcat_dir, filename)

        return files

    def get_characterization_xml_files(self, det_algorithm, char_type = "members"):
        char_key_map = {
            "richness": {
                "pzwav": "characterization_richness_pzwav",
                "amico": "characterization_richness_amico",
                "both": ["characterization_richness_pzwav", "characterization_richness_amico"],
            },
            "members": {
                "pzwav": "characterization_members_pzwav",
                "amico": "characterization_members_amico",
                "both": ["characterization_members_pzwav", "characterization_members_amico"],
            },
        }
        algorithm_lower = det_algorithm.lower()
        if algorithm_lower not in char_key_map.get(char_type, {}):
            raise ValueError(f"Unknown algorithm: {det_algorithm}. Supported: PZWAV, AMICO, BOTH")

        filename_keys = char_key_map[char_type][algorithm_lower]
        # if not isinstance(filename_keys, list):
        #     filename_keys = [filename_keys]

        files = {}
        for key in filename_keys:
            if self.config_parser.has_option("files", key):
                filename = self.config_parser.get("files", key)
                expanded_path = self._expand_path(filename)
                if os.path.isabs(expanded_path):
                    files[key] = expanded_path
                else:
                    files[key] = os.path.join(self.characterization_dir, filename)

        return files

    def get_catred_fileinfo_csv(self):
        """Get path to catred file info CSV (hardcoded filename in catred_dir)"""
        filename = "catred_fileinfo.csv"
        return os.path.join(self.catred_dir, filename)

    def get_catred_dsr(self):
        """Get CATRED dataset release from configuration"""
        if self.config_parser.has_option("paths", "catred_ds_release"):
            dsr = self.config_parser.get("paths", "catred_ds_release")
            return dsr.strip("'\"")  # Remove quotes if present
        return None

    def get_catred_polygons_pkl(self):
        """Path of the CATRED tile polygons, {mertileid: Polygon} (hardcoded filename in catred_dir).

        The legacy catred_polygons_by_tileid.pkl next to it ({CSV row: Polygon}) is still
        read and converted by DataLoader when it matches catred_fileinfo.csv."""
        filename = "catred_polygons_by_mertileid.pkl"
        return os.path.join(self.catred_dir, filename)

    def get_effcovmask_fileinfo_csv(self):
        """Get path to effective coverage mask file info CSV (hardcoded filename in effcovmask_dir)"""
        filename = "effcovmask_fileinfo.csv"
        return os.path.join(self.effcovmask_dir, filename)

    def get_effcovmask_dsr(self):
        """Get effective coverage mask dataset release from configuration"""
        if self.config_parser.has_option("paths", "effcovmask_ds_release"):
            dsr = self.config_parser.get("paths", "effcovmask_ds_release")
            return dsr.strip("'\"")  # Remove quotes if present
        return None

    def get_corrected_mask_fits(self):
        """Get path to combined/corrected HEALPix mask FITS file.

        Returns None if not configured. When set, this mask is used as the
        default instead of per-tile effective coverage masks.
        """
        if self.config_parser.has_option("paths", "corrected_mask_fits"):
            path = self.config_parser.get("paths", "corrected_mask_fits")
            return path.strip()
        return None

    def get_legacy_ned_specz_fits(self):
        """Path in the old [paths] ned_specz_fits key, or None.

        Galaxy catalogs are managed in the app now (Galaxy catalogs section); this is
        only read so an older config's NED catalog is added to that list once.
        """
        if self.config_parser.has_option("paths", "ned_specz_fits"):
            path = self.config_parser.get("paths", "ned_specz_fits").strip()
            return self._expand_path(path) if path else None
        return None

    def _get_mosaic_option(self, option_name: str, fallback=None):
        """Get a value from [mosaic] section with optional fallback."""
        if self.config_parser.has_option("mosaic", option_name):
            return self.config_parser.get("mosaic", option_name)
        return fallback

    def get_mosaic_provider_default(self) -> str:
        """Get default mosaic provider."""
        # local_color falls back to local_fits in the UI when [paths] color_tiles is not set
        provider = self._get_mosaic_option("provider_default", "local_color")
        return str(provider).strip().lower()

    def get_esa_source_default(self) -> str:
        """Get default ESA/HiPS source identifier."""
        source_id = self._get_mosaic_option("esa_source_default", "CDS/P/DSS2/color")
        return str(source_id).strip()

    def get_esa_mocserver_url(self) -> str:
        """Get public source discovery endpoint for ESA/HiPS surveys."""
        return str(
            self._get_mosaic_option(
                "esa_mocserver_url",
                "https://alasky.cds.unistra.fr/MocServer/query?expr=dataproduct_type%3Dimage&fmt=json",
            )
        ).strip()

    def get_esa_cutout_base_url(self) -> str:
        """Get cutout endpoint for HiPS image extraction."""
        return str(
            self._get_mosaic_option(
                "esa_cutout_base_url", "https://alasky.cds.unistra.fr/hips-image-services/hips2fits"
            )
        ).strip()

    def get_esa_timeout_seconds(self) -> int:
        """Get network timeout for ESA source discovery and cutout requests."""
        raw_value = self._get_mosaic_option("esa_timeout_seconds", "30")
        try:
            return max(1, int(str(raw_value).strip()))
        except ValueError:
            return 30

    def get_esa_source_cache_ttl_seconds(self) -> int:
        """Get in-memory cache TTL for discovered public ESA sources."""
        raw_value = self._get_mosaic_option("esa_source_cache_ttl_seconds", "21600")
        try:
            return max(60, int(str(raw_value).strip()))
        except ValueError:
            return 21600

    def get_esa_cutout_width(self) -> int:
        """Get requested cutout width (pixels) for ESA cutouts."""
        raw_value = self._get_mosaic_option("esa_cutout_width", "768")
        try:
            return max(64, min(2048, int(str(raw_value).strip())))
        except ValueError:
            return 768

    def get_esa_cutout_height(self) -> int:
        """Get requested cutout height (pixels) for ESA cutouts."""
        raw_value = self._get_mosaic_option("esa_cutout_height", "768")
        try:
            return max(64, min(2048, int(str(raw_value).strip())))
        except ValueError:
            return 768

    def get_esa_cutout_format(self) -> str:
        """Get image format for ESA HiPS cutout requests.

        Returns 'fits' (default) for 32-bit float data with WCS-derived bounds,
        or 'jpg' for 8-bit JPEG with geometric bounds (faster, lower quality).
        """
        raw_value = str(self._get_mosaic_option("esa_cutout_format", "fits")).strip().lower()
        return "fits" if raw_value in {"fits", "fit"} else "jpg"

    def get_mosaic_select_best_local_file(self) -> bool:
        """Choose local mosaic file strategy: False uses first match for speed, True scores candidates."""
        raw_value = str(self._get_mosaic_option("select_best_local_file", "false")).strip().lower()
        return raw_value in {"1", "true", "yes", "on"}

    def get_log_level(self) -> Optional[str]:
        """Terminal log level from [logging] level (upper-cased), or None when not set."""
        if not self.config_parser.has_option("logging", "level"):
            return None
        value = str(self.config_parser.get("logging", "level")).strip()
        return value.upper() or None

    def _get_view_int(self, option_name: str, default: int, minimum: int = 0) -> int:
        """Integer from the [view] section; default when missing or invalid."""
        if not self.config_parser.has_option("view", option_name):
            return default
        try:
            return max(minimum, int(str(self.config_parser.get("view", option_name)).strip()))
        except ValueError:
            logger.warning(f"[view] {option_name} is not an integer; using {default}")
            return default

    def get_view_settings(self) -> Dict[str, int]:
        """Sky map culling settings ([view] section), as keyword arguments for
        TraceCreator.configure_view."""
        return {
            "cull_min_clusters": self._get_view_int("cull_min_clusters", 5000),
            "max_points_sent": self._get_view_int("max_points_sent", 50000, minimum=1),
            "density_threshold": self._get_view_int("density_threshold", 50000, minimum=1),
        }

    def get_globe_settings(self) -> Dict[str, int]:
        """Globe overview settings ([view] section), as keyword arguments for
        sky_overview.configure_globe."""
        return {
            "nside_max": self._get_view_int("nside_max", 1024, minimum=8),
            "globe_max_cells": self._get_view_int("globe_max_cells", 3000, minimum=100),
            "map_enter_fov": self._get_view_float("map_enter_fov", 8.0),
            "globe_enter_fov": self._get_view_float("globe_enter_fov", 15.0),
            "aladin_enter_fov": self._get_view_float("aladin_enter_fov", 0.25),
        }

    def _get_view_float(self, option_name: str, default: float) -> float:
        """Positive number from the [view] section; default when missing or invalid."""
        if not self.config_parser.has_option("view", option_name):
            return default
        try:
            value = float(str(self.config_parser.get("view", option_name)).strip())
        except ValueError:
            value = -1.0
        if value <= 0:
            logger.warning(f"[view] {option_name} is not a positive number; using {default}")
            return default
        return value

    def validate_paths(self):
        """Validate that critical paths exist and return status"""
        issues = []

        # Check critical directories
        critical_dirs = [
            ("Base workspace", self._base_workspace),
            ("Base Data directory", self._data_base_dir),
        ]

        for name, path in critical_dirs:
            if not os.path.exists(path):
                issues.append(f"{name}: {path} does not exist")
            else:
                logger.info(f"{name}: {path}")

        # Check optional directories
        optional_dirs = [
            ("CATRED directory", self.catred_dir),
            ("Effective coverage mask directory", self.effcovmask_dir),
            ("Mosaic directory", self.mosaic_dir),
            ("DetIntile directory", self.detintile_dir),
            ("MergeDetCat directory", self.mergedetcat_dir),
            ("GlueMatchCat directory", self.gluematchcat_dir),
            ("Characterization directory", self.characterization_dir),
        ]

        for name, path in optional_dirs:
            if not os.path.exists(path):
                logger.warning(f"{name}: {path} does not exist (optional)")
            else:
                logger.info(f"{name}: {path}")

        return len(issues) == 0, issues

    def print_config_summary(self):
        """Log a summary of the current configuration (INFO)."""
        logger.info(
            "\n".join([
                "Cluster Visualization configuration",
                f"Configuration file: {self._config_file_used}",
                f"Base workspace: {self._base_workspace}",
                f"Project root (auto-detected): {self.project_root}",
                "Data directories:",
                f"  CATRED directory: {self.catred_dir}",
                f"  Effective coverage mask directory: {self.effcovmask_dir}",
                f"  Mosaic directory: {self.mosaic_dir}",
                "Working directories:",
                f"  DetIntile directory: {self.detintile_dir}",
                f"  MergeDetCat directory: {self.mergedetcat_dir}",
                f"  GlueMatchCat directory: {self.gluematchcat_dir}",
                f"  Characterization directory: {self.characterization_dir}",
            ])
        )


# Global configuration instance (lazy initialization)
_config: Optional[Config] = None


def get_config(config_file=None):
    """Get the global configuration instance or create a new one with custom config file"""
    global _config

    if config_file:
        # Return a new instance with custom config file (don't update global)
        return Config(config_file)

    # Return or create the global instance
    if _config is None:
        _config = Config()
    return _config


# Create a property-like access for backward compatibility
# This will be evaluated lazily when first accessed
class _ConfigProxy:
    """Proxy object for lazy config initialization"""

    def __getattr__(self, name):
        return getattr(get_config(), name)

    def __dir__(self):
        return dir(get_config())


config = _ConfigProxy()


def validate_environment():
    """Validate the current environment and return status"""
    return get_config().validate_paths()


# Environment variables fallback
def from_env(var_name, default_value):
    """Get value from environment variable with fallback to default"""
    return os.environ.get(var_name, default_value)


# Alternative configuration for different environments
class ConfigFromEnv(Config):
    """Configuration class that reads from environment variables with INI fallback"""

    def __init__(self, config_file=None):
        super().__init__(config_file)

        # Override with environment variables if they exist
        env_workspace = os.environ.get("EUCLID_WORKSPACE")
        if env_workspace:
            self._base_workspace = env_workspace
            logger.info(f"Using EUCLID_WORKSPACE from environment: {env_workspace}")

        # Re-setup paths with environment overrides
        self._setup_paths()


if __name__ == "__main__":
    # Test configuration when run directly
    config.print_config_summary()
    is_valid, issues = validate_environment()

    if not is_valid:
        logger.error(
            "Configuration issues found:\n"
            + "\n".join(f"  {issue}" for issue in issues)
            + "\nPlease update the paths in your config file to match your environment."
        )
    else:
        logger.info("Configuration is valid")
