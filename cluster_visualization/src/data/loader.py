"""
Data loading and caching module for cluster visualization.

This module handles all data loading operations including:
- Merged cluster detection catalogs
- Individual tile data
- CATRED file information and polygons
- SNR range calculations
- Data validation and caching
"""

import datetime
import json
import os
import pdb
import pickle
import threading
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from astropy.io import fits
import glob
from loguru import logger

try:
    from cluster_visualization.utils.disk_cache import DiskCache, get_default_cache

    DISK_CACHE_AVAILABLE = True
except ImportError:
    logger.warning("Disk cache not available - using memory-only caching")
    DISK_CACHE_AVAILABLE = False

try:
    from cluster_visualization.utils.memory_manager import MemoryManager

    MEMORY_MANAGER_AVAILABLE = True
except ImportError:
    logger.warning("Memory manager not available - no memory limits enforced")
    MEMORY_MANAGER_AVAILABLE = False


# Member-catalog columns the app reads; the cache keeps only these
MEMBER_COLUMNS = ("ID_UNIQUE_CLUSTER", "OBJECT_ID", "PMEM_ZP", "PMEM_RS")

# CATRED tile polygons: {mertileid: Polygon}, and the legacy {CSV row uid: Polygon}
CATRED_POLYGONS_PKL = "catred_polygons_by_mertileid.pkl"
CATRED_POLYGONS_LEGACY_PKL = "catred_polygons_by_tileid.pkl"
_MIN_MERTILE_ID = 10**8  # MER tile IDs have 9 digits; legacy keys are row numbers


def _read_polygon_pickle(path: str) -> Optional[Dict[int, Any]]:
    if not os.path.exists(path):
        return None
    try:
        with open(path, "rb") as f:
            polygons = pickle.load(f)
    except Exception as e:
        logger.warning(f"Could not read CATRED polygons from {path}: {e}")
        return None
    return polygons if isinstance(polygons, dict) else None


def _write_polygon_pickle(path: str, polygons: Dict[int, Any]) -> None:
    try:
        with open(path, "wb") as f:
            pickle.dump(polygons, f)
        logger.info(f"Saved {len(polygons)} CATRED tile polygons to {path}")
    except OSError as e:  # e.g. a shared data folder without write access
        logger.warning(f"Could not save CATRED polygons to {path}: {e}")


def _keyed_by_tile(polygons: Dict[Any, Any]) -> bool:
    return bool(polygons) and all(isinstance(k, (int, np.integer)) and k >= _MIN_MERTILE_ID for k in polygons)


def _polygons_from_uid_pickle(df: pd.DataFrame, by_uid: Dict[Any, Any]) -> Optional[Dict[int, Any]]:
    """{mertileid: Polygon} from a legacy {uid: Polygon}, or None unless it fits ``df``.

    It fits when every row with a polygon has the polygon centred on its tile centre
    (ra_center, dec_center); without those columns the match cannot be checked."""
    if not {"ra_center", "dec_center"} <= set(df.columns):
        return None
    joined = df.assign(_polygon=pd.Series(by_uid, dtype=object)).dropna(subset=["_polygon"])
    checked = joined.dropna(subset=["ra_center", "dec_center"])
    if len(checked) < 0.5 * len(df):
        return None
    centroids = np.array([[p.centroid.x, p.centroid.y] for p in checked["_polygon"]])
    dra = (centroids[:, 0] - checked["ra_center"].to_numpy() + 180.0) % 360.0 - 180.0
    offset = np.hypot(dra * np.cos(np.radians(checked["dec_center"].to_numpy())),
                      centroids[:, 1] - checked["dec_center"].to_numpy())
    if (offset > 0.5).any():
        return None
    return {int(t): p for t, p in zip(joined["mertileid"], joined["_polygon"])}


def _snr_range(rows: np.ndarray) -> Tuple[Optional[float], Optional[float]]:
    """(min, max) SNR_CLUSTER of ``rows``; (None, None) when there are none (a catalog with
    no clusters of one algorithm), as for an algorithm that is not loaded."""
    if len(rows) == 0:
        return None, None
    return float(rows["SNR_CLUSTER"].min()), float(rows["SNR_CLUSTER"].max())


def _concatenate_common_columns(arrays: List[np.ndarray]) -> np.ndarray:
    """Rows of all ``arrays`` in one table, keeping the columns they all have (in the first
    one's order). The PZWAV and AMICO merged catalogs do not have the same columns, and
    numpy cannot join tables with different columns."""
    from numpy.lib import recfunctions

    common = [
        name for name in arrays[0].dtype.names if all(name in a.dtype.names for a in arrays[1:])
    ]
    dropped = sorted({n for a in arrays for n in a.dtype.names} - set(common))
    if dropped:
        logger.info(f"Merged catalogs: columns not in every catalog left out: {', '.join(dropped)}")
    return np.concatenate([recfunctions.repack_fields(a[common]) for a in arrays])


class DataLoader:
    """Handles loading and caching of cluster detection data."""

    NO_INDIVIDUAL_CLTILE_DATA_MESSAGE = "No individual CL-tile data available"

    def _required_xml_text(self, xml_file: str, element_path: str) -> str:
        """Return text for a required XML element or raise a clear error."""
        element = self.get_xml_element(xml_file, element_path)
        if element is None or element.text is None:
            raise ValueError(f"Missing XML element '{element_path}' in file: {xml_file}")

        value = element.text.strip()
        if not value:
            raise ValueError(
                f"Empty XML text for element '{element_path}' in file: {xml_file}"
            )
        return value

    def _optional_xml_text(self, xml_file: str, element_path: str) -> Optional[str]:
        """Return text for an optional XML element, or None when absent/empty."""
        element = self.get_xml_element(xml_file, element_path)
        if element is None or element.text is None:
            return None

        value = element.text.strip()
        return value if value else None

    def __init__(self, config=None, use_disk_cache=True, max_memory_gb=None):
        """
        Initialize DataLoader with configuration.

        Args:
            config: Configuration object with path information
            use_disk_cache: Enable disk caching for faster subsequent loads (default: True)
            max_memory_gb: Maximum memory to use in GB (default: auto-detect 50% of RAM)
        """
        self.config = config
        self.data_cache = {}  # In-memory cache
        # Dash callbacks run in parallel threads; serialize loads so each runs once
        self._load_lock = threading.RLock()
        self._members: Dict[str, np.ndarray] = {}  # members FITS path -> pruned, ID-sorted rows
        self.paths = {}

        # Initialize memory manager
        if MEMORY_MANAGER_AVAILABLE:
            if max_memory_gb is None:
                max_memory_gb = MemoryManager.recommend_cache_size()
            self.memory_manager: Optional[MemoryManager] = MemoryManager(
                max_memory_gb=max_memory_gb
            )
        else:
            self.memory_manager = None

        # Initialize disk cache
        self.use_disk_cache = use_disk_cache and DISK_CACHE_AVAILABLE
        if self.use_disk_cache:
            self.disk_cache: Optional[DiskCache] = get_default_cache()
            logger.debug("Disk caching enabled")
        else:
            self.disk_cache = None

        # Import utilities from package structure
        try:
            from cluster_visualization.utils.myutils import get_xml_element

            self.get_xml_element = get_xml_element

        except ImportError as e:
            raise ImportError(f"Failed to import utilities: {e}")

    def load_data(self, select_algorithm: str = "PZWAV") -> Dict[str, Any]:
        """Load data for an algorithm; concurrent callers wait and reuse the first load."""
        with self._load_lock:
            return self._load_data_locked(select_algorithm)

    def _load_data_locked(self, select_algorithm: str = "PZWAV") -> Dict[str, Any]:
        """
        Load and prepare all data for visualization.

        Args:
            select_algorithm: Algorithm choice ('PZWAV', 'AMICO', or 'BOTH')

        Returns:
            Dict containing all loaded data:
            - data_detcluster_mergedcat: Merged cluster catalog
            - data_detcluster_by_cltile: Individual tile data by tile ID
            - catred_info: CATRED file information DataFrame
            - algorithm: Selected algorithm
            - snr_min/snr_max: SNR range for slider bounds

        Raises:
            FileNotFoundError: If required data files are missing
            ValueError: If algorithm is not supported
        """
        # Cleanup memory if needed before loading
        if self.memory_manager:
            current_mem = self.memory_manager.get_memory_stats()["rss_mb"]
            logger.debug("Memory check: {:.1f} MB before loading {}", current_mem, select_algorithm)
            self.memory_manager.cleanup_if_needed(self.data_cache)

        # Check cache first
        if select_algorithm in self.data_cache:
            logger.debug("Memory cache hit: {}", select_algorithm)
            if self.memory_manager:
                self.memory_manager.mark_accessed(select_algorithm)
            data: Dict[str, Any] = self.data_cache[select_algorithm]
            return data

        logger.info(f"Loading data for {select_algorithm}")

        # Validate algorithm choice
        if select_algorithm not in ["PZWAV", "AMICO", "BOTH"]:
            logger.warning(f"Unknown algorithm '{select_algorithm}'. Using 'PZWAV' as default.")
            select_algorithm = "PZWAV"

        # Get paths based on configuration
        paths = self._get_paths(select_algorithm)

        # Validate critical paths
        self._validate_paths(paths)

        # Load data components and calculate SNR ranges - check for gluematchcat first, fallback to separate files
        (
            data_detcluster_mergedcat,
            snr_min_pzwav,
            snr_max_pzwav,
            snr_min_amico,
            snr_max_amico,
        ) = self._load_data_detcluster_mergedcat_with_minmax_snr(paths, select_algorithm)
        data_detcluster_by_cltile = self._load_data_detcluster_by_cltile(paths, select_algorithm)
        has_individual_cltile_data = bool(data_detcluster_by_cltile)

        # Members FITS is large (~1 GB) and only used by the members modal: loaded on first use,
        # pruned and shared across algorithms (get_gluematchcat_members)
        data_gluematchcat_members = None
        catred_fileinfo_df = self._load_catred_info(paths)
        catred_dsr = self.config.get_catred_dsr() if self.config else None
        effcovmask_fileinfo_df = self._load_effcovmask_info(paths)
        effcovmask_dsr = self.config.get_effcovmask_dsr() if self.config else None
        corrected_mask_path = (
            self.config.get_corrected_mask_fits()
            if self.config and hasattr(self.config, "get_corrected_mask_fits")
            else None
        )

        # # Calculate SNR range for UI slider
        # snr_min = float(data_detcluster_mergedcat['SNR_CLUSTER'].min())
        # snr_max = float(data_detcluster_mergedcat['SNR_CLUSTER'].max())
        # print(f"SNR range: {snr_min:.3f} to {snr_max:.3f}")

        # Calculate redshift range for UI slider
        z_min = float(data_detcluster_mergedcat["Z_CLUSTER"].min())
        z_max = float(data_detcluster_mergedcat["Z_CLUSTER"].max())
        ranges = [f"z {z_min:.3f} to {z_max:.3f}"]

        if "RICHNESS_ZP" not in data_detcluster_mergedcat.dtype.names or "RICHNESS_RS" not in data_detcluster_mergedcat.dtype.names:
            logger.warning("RICHNESS_ZP or RICHNESS_RS columns not found in merged catalog. Skipping richness range calculation.")
            richness_zp_min = None
            richness_zp_max = None
            richness_rs_min = None
            richness_rs_max = None
        else:
            # Calculate the richness range for UI slider
            zp_vals = data_detcluster_mergedcat["RICHNESS_ZP"]
            rs_vals = data_detcluster_mergedcat["RICHNESS_RS"]
            richness_zp_min = float(np.nanmin(zp_vals)) if np.any(np.isfinite(zp_vals)) else None
            richness_zp_max = float(np.nanmax(zp_vals)) if np.any(np.isfinite(zp_vals)) else None
            richness_rs_min = float(np.nanmin(rs_vals)) if np.any(np.isfinite(rs_vals)) else None
            richness_rs_max = float(np.nanmax(rs_vals)) if np.any(np.isfinite(rs_vals)) else None
            if richness_zp_min is not None:
                ranges.append(f"richness-ZP {richness_zp_min:.3f} to {richness_zp_max:.3f}")
            if richness_rs_min is not None:
                ranges.append(f"richness-RS {richness_rs_min:.3f} to {richness_rs_max:.3f}")
        logger.info(f"{select_algorithm} ranges: " + ", ".join(ranges))

        # Assemble final data structure
        data = {
            "data_detcluster_mergedcat": data_detcluster_mergedcat,
            "data_gluematchcat_members": data_gluematchcat_members,
            "data_detcluster_by_cltile": data_detcluster_by_cltile,
            "has_individual_cltile_data": has_individual_cltile_data,
            "individual_cltile_data_message": (
                "" if has_individual_cltile_data else self.NO_INDIVIDUAL_CLTILE_DATA_MESSAGE
            ),
            "catred_info": catred_fileinfo_df,
            "catred_dsr": catred_dsr,
            "effcovmask_info": effcovmask_fileinfo_df,
            "effcovmask_dsr": effcovmask_dsr,
            "corrected_mask_path": corrected_mask_path,
            "algorithm": select_algorithm,
            "snr_threshold_lower": None,  # Will be set by UI
            "snr_threshold_upper": None,  # Will be set by UI
            "snr_min_pzwav": snr_min_pzwav,
            "snr_max_pzwav": snr_max_pzwav,
            "snr_min_amico": snr_min_amico,
            "snr_max_amico": snr_max_amico,
            "z_min": z_min,
            "z_max": z_max,
            "richness_zp_min": richness_zp_min,
            "richness_zp_max": richness_zp_max,
            "richness_rs_min": richness_rs_min,
            "richness_rs_max": richness_rs_max,
            "paths": paths,
        }

        # Check if we have room to cache in memory
        if self.memory_manager:
            mem_before = self.memory_manager.check_memory()
            current_mem_mb = mem_before / 1024**2
            max_mem_mb = self.memory_manager.max_memory_bytes / 1024**2


            # Try caching and check if we're still under threshold
            self.data_cache[select_algorithm] = data
            mem_after = self.memory_manager.check_memory()

            if mem_after < self.memory_manager.warning_threshold_bytes:
                # Successfully cached and still under limit
                self.memory_manager.mark_accessed(select_algorithm)
                new_mem_mb = mem_after / 1024**2
                data_size_mb = (mem_after - mem_before) / 1024**2
                logger.debug(
                    f"Cached {select_algorithm} in memory (+{data_size_mb:.1f} MB); now {new_mem_mb:.1f} MB "
                    f"of {max_mem_mb:.1f} MB ({(new_mem_mb/max_mem_mb)*100:.1f}%)"
                )
            else:
                # Would exceed limit - remove from cache
                del self.data_cache[select_algorithm]
                logger.warning(
                    f"Not caching {select_algorithm} in memory ({current_mem_mb:.1f} MB of {max_mem_mb:.1f} MB "
                    "used, would exceed the limit); next request loads it from the disk cache"
                )
        else:
            # No memory manager - cache everything
            self.data_cache[select_algorithm] = data
            logger.debug(f"Cached {select_algorithm} in memory (no memory limit)")

        return data

    def get_individual_cltile_data_availability(self, algorithm: str) -> Tuple[bool, str]:
        """Return whether individual CL-tile data is available for the selected algorithm."""
        if self.config is None:
            return False, self.NO_INDIVIDUAL_CLTILE_DATA_MESSAGE

        try:
            detfiles_list_files_dict = self._resolve_detintile_list_files(algorithm)
        except Exception as error:
            logger.warning(f"Failed to resolve DetInTile list files for {algorithm}: {error}")
            return False, self.NO_INDIVIDUAL_CLTILE_DATA_MESSAGE

        has_individual_cltile_data = self._has_resolved_detintile_entries(detfiles_list_files_dict)
        if has_individual_cltile_data:
            return True, ""

        return False, self.NO_INDIVIDUAL_CLTILE_DATA_MESSAGE

    def _resolve_detintile_list_files(self, algorithm: str) -> Dict[str, Any]:
        """Resolve DetInTile list files from config, falling back to merged XML metadata when needed."""
        assert self.config, "Configuration is not set"

        detfiles_list_files_dict: Dict[str, Any] = self.config.get_detintile_list_files(algorithm)
        if self._has_resolved_detintile_entries(detfiles_list_files_dict):
            return detfiles_list_files_dict

        self._populate_detintile_paths_from_merged_xml(algorithm)

        detfiles_list_files_dict_2: Dict[str, Any] = self.config.get_detintile_list_files(algorithm)
        return detfiles_list_files_dict_2

    def _populate_detintile_paths_from_merged_xml(self, algorithm: str) -> None:
        """Attempt to populate missing DetInTile list paths from merged catalog XML metadata."""
        assert self.config, "Configuration is not set"

        gluematchcat_clusters_xml = self.config.get_gluematchcat_clusters_xml()
        use_gluematchcat = gluematchcat_clusters_xml is not None and os.path.exists(gluematchcat_clusters_xml)

        if use_gluematchcat:
            self._set_detintile_paths_from_merged_xml(gluematchcat_clusters_xml)
            return

        mergedetcat_xml_files_dict: Dict[str, str] = self.config.get_mergedetcat_xml_files(algorithm)
        if algorithm == "BOTH":
            for alg in ["PZWAV", "AMICO"]:
                merged_xml = mergedetcat_xml_files_dict.get(f"mergedetcat_{alg.lower()}")
                if merged_xml and os.path.exists(merged_xml):
                    self._set_detintile_paths_from_merged_xml(merged_xml)
            return

        merged_xml = mergedetcat_xml_files_dict.get(f"mergedetcat_{algorithm.lower()}")
        if merged_xml and os.path.exists(merged_xml):
            self._set_detintile_paths_from_merged_xml(merged_xml)

    def _has_resolved_detintile_entries(
        self, detfiles_list_files_dict: Optional[Dict[str, str]]
    ) -> bool:
        """Check whether any DetInTile list resolves to at least one readable XML entry."""
        if not detfiles_list_files_dict:
            return False

        return any(
            self._detintile_list_has_any_entries(list_path)
            for list_path in detfiles_list_files_dict.values()
        )

    def _detintile_list_has_any_entries(self, detfiles_list_path: str) -> bool:
        """Check whether a DetInTile JSON list contains at least one resolvable XML file."""
        if not detfiles_list_path or not os.path.exists(detfiles_list_path):
            return False

        try:
            with open(detfiles_list_path, "r") as file_handle:
                detfiles_list = json.load(file_handle)
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return False

        if not isinstance(detfiles_list, list):
            return False

        return any(self._resolve_detintile_xml_path(xml_file) for xml_file in detfiles_list)

    def _resolve_detintile_list_path(self, detintile_list_path: str) -> Optional[str]:
        """Resolve a DetInTile list file path against configured working directories."""
        if not detintile_list_path:
            return None

        if os.path.isabs(detintile_list_path) and os.path.exists(detintile_list_path):
            return detintile_list_path

        if os.path.exists(detintile_list_path):
            return detintile_list_path

        for dir_check in self._get_detintile_candidate_dirs():
            potential_path = os.path.join(dir_check, detintile_list_path)
            if os.path.exists(potential_path):
                return potential_path

        return None

    def _resolve_detintile_xml_path(self, detintile_xml_path: str) -> Optional[str]:
        """Resolve a DetInTile XML path against configured working directories."""
        if not detintile_xml_path:
            return None

        if os.path.isabs(detintile_xml_path) and os.path.exists(detintile_xml_path):
            return detintile_xml_path

        for dir_check in self._get_detintile_candidate_dirs():
            potential_path = os.path.join(dir_check, detintile_xml_path)
            if os.path.exists(potential_path):
                return potential_path

        return None

    def _get_detintile_candidate_dirs(self) -> List[str]:
        """Return candidate directories used to resolve DetInTile paths."""
        if not self.config:
            return []

        candidate_dirs: List[str] = []
        for dir_path in [self.config.mergedetcat_dir, self.config.detintile_dir]:
            if not dir_path:
                continue
            candidate_dirs.append(dir_path)
            candidate_dirs.append(os.path.join(dir_path, "inputs"))

        deduplicated_dirs: List[str] = []
        for dir_path in candidate_dirs:
            if dir_path not in deduplicated_dirs:
                deduplicated_dirs.append(dir_path)

        return deduplicated_dirs

    def _get_paths(self, algorithm: str) -> Dict[str, Any]:
        """Get file paths based on configuration or fallback."""
        assert self.config, "Configuration is not set"

        # Check if gluematchcat exists
        gluematchcat_clusters_xml = self.config.get_gluematchcat_clusters_xml()
        use_gluematchcat = gluematchcat_clusters_xml is not None and os.path.exists(gluematchcat_clusters_xml)

        gluematchcat_members_xml = self.config.get_gluematchcat_members_xml()
        if gluematchcat_members_xml is not None and not os.path.exists(gluematchcat_members_xml):
            logger.warning(f"GlueMatchCat members XML not found: {gluematchcat_members_xml}")
            gluematchcat_members_xml = None

        if not use_gluematchcat:
            # If not using gluematchcat, we need the separate mergedetcat XML files for merged data.
            mergedetcat_xml_files_dict: Dict[str, str] = self.config.get_mergedetcat_xml_files(
                algorithm
            )
        else:
            mergedetcat_xml_files_dict = {}

        self._populate_detintile_paths_from_merged_xml(algorithm)

        # Always get detintile files for per-tile data
        detfiles_list_files_dict = self._resolve_detintile_list_files(algorithm)

        if use_gluematchcat:
            logger.debug("Merged data from GlueMatchCat (PZWAV and AMICO); per-tile data from DetInTile files")
            paths = {
                "use_gluematchcat": True,
                "gluematchcat_dir": self.config.gluematchcat_dir,
                "gluematchcat_clusters_xml": gluematchcat_clusters_xml,
                "gluematchcat_members_xml": gluematchcat_members_xml,
                "mergedetcat_dir": self.config.mergedetcat_dir,
                "detintile_dir": self.config.detintile_dir,
                "detfiles_list_files_dict": detfiles_list_files_dict,
                "catred_fileinfo_csv": self.config.get_catred_fileinfo_csv(),
                "catred_polygon_pkl": self.config.get_catred_polygons_pkl(),
                "effcovmask_fileinfo_csv": self.config.get_effcovmask_fileinfo_csv(),
            }
        else:
            logger.debug(f"Merged data from separate MergeDetCat files for {algorithm}")

            paths = {
                "use_gluematchcat": False,
                "gluematchcat_members_xml": gluematchcat_members_xml,
                "mergedetcat_dir": self.config.mergedetcat_dir,
                "mergedetcat_xml_files_dict": mergedetcat_xml_files_dict,
                "detintile_dir": self.config.detintile_dir,
                "detfiles_list_files_dict": detfiles_list_files_dict,
                "catred_fileinfo_csv": self.config.get_catred_fileinfo_csv(),
                "catred_polygon_pkl": self.config.get_catred_polygons_pkl(),
                "effcovmask_fileinfo_csv": self.config.get_effcovmask_fileinfo_csv(),
            }

        return paths

    def _validate_paths(self, paths: Dict[str, Any]) -> None:
        """Validate that critical paths exist."""
        if paths.get("use_gluematchcat"):
            critical_paths = ["gluematchcat_clusters_xml", "gluematchcat_dir", "detintile_dir"]
        else:
            critical_paths = ["mergedetcat_xml_files_dict", "mergedetcat_dir", "detintile_dir"]

        for path_key in critical_paths:
            if path_key == "mergedetcat_xml_files_dict":
                path_value = paths[path_key]
                if not isinstance(path_value, dict):
                    raise ValueError(
                        f"Expected dict for 'mergedetcat_xml_files_dict', got {type(path_value)}"
                    )
                for xml_path in path_value.values():
                    if not os.path.exists(xml_path):
                        raise FileNotFoundError(f"MergeDetCat XML not found: {xml_path}")
            else:
                path = paths[path_key]
                if not os.path.exists(path):
                    raise FileNotFoundError(
                        f"{path_key.replace('_', ' ').title()} not found: {path}"
                    )

    def _load_data_detcluster_mergedcat_with_minmax_snr(
        self, paths: Dict[str, Any], algorithm: str
    ) -> Tuple[np.ndarray, Optional[float], Optional[float], Optional[float], Optional[float]]:
        """Load merged detection catalog from XML and FITS files."""
        # Try disk cache first
        if self.use_disk_cache and self.disk_cache is not None:
            cache_key = f"merged_catalog_{algorithm}"
            source_files = self._get_merged_catalog_source_files(paths)

            table = self.disk_cache.get_table(cache_key, source_files)
            if table is not None:
                arr, meta = table
                return (arr, *meta["snr"])

            cached: Optional[
                Tuple[
                    np.ndarray, Optional[float], Optional[float], Optional[float], Optional[float]
                ]
            ] = self.disk_cache.get(cache_key, source_files)
            if cached is not None:
                # Legacy pickle: rewrite once as Parquet so later starts take the fast path
                self.disk_cache.set_table(
                    cache_key, cached[0], source_files, {"snr": list(cached[1:])}
                )
                return cached  # Tuple of (data, snr_min_pzwav, snr_max_pzwav, snr_min_amico, snr_max_amico)

        # Cache miss - load data
        if paths.get("use_gluematchcat"):
            # Load from gluematchcat
            gluematchcat_clusters_xml = paths["gluematchcat_clusters_xml"]
            if not os.path.exists(gluematchcat_clusters_xml):
                raise FileNotFoundError(f"GlueMatchCat XML not found: {gluematchcat_clusters_xml}")

            # Extract FITS filename from XML
            fits_filename = self._required_xml_text(
                gluematchcat_clusters_xml, "Data/FullDetectionsFile/DataContainer/FileName"
            )
            fitsfile = os.path.join(paths["gluematchcat_dir"], "data", fits_filename)

            # Check if file exists, if not try without checking (will raise error with better message)
            if not os.path.exists(fitsfile):
                logger.warning(f"FITS file not found at {fitsfile} (path configuration issue?)")

            logger.debug(f"Loading clusters from GlueMatchCat: {os.path.basename(fitsfile)}")
            with fits.open(fitsfile, mode="readonly", memmap=True) as hdul:
                # Convert to numpy array immediately to avoid memmap issues
                data_all = np.array(hdul[1].data)

            # Filter by algorithm if not BOTH
            if algorithm == "BOTH":
                data_merged = data_all
                snr_min_pzwav, snr_max_pzwav = _snr_range(
                    data_merged[data_merged["DET_CODE_NB"] == 2]
                )
                snr_min_amico, snr_max_amico = _snr_range(
                    data_merged[data_merged["DET_CODE_NB"] == 1]
                )
                logger.info(f"Loaded {len(data_merged)} clusters (PZWAV + AMICO) from {os.path.basename(fitsfile)}")
            else:
                # Filter by DET_CODE_NB or ID_DET_AMICO columns
                if algorithm == "PZWAV":
                    # Keep rows where DET_CODE_NB is 2
                    data_merged = data_all[data_all["DET_CODE_NB"] == 2]
                    logger.info(f"Loaded {len(data_merged)} PZWAV clusters from {os.path.basename(fitsfile)}")
                    snr_min_pzwav = float(data_merged["SNR_CLUSTER"].min())
                    snr_max_pzwav = float(data_merged["SNR_CLUSTER"].max())
                    snr_min_amico = None
                    snr_max_amico = None
                elif algorithm == "AMICO":
                    # Keep rows where DET_CODE_NB is 1
                    data_merged = data_all[data_all["DET_CODE_NB"] == 1]
                    logger.info(f"Loaded {len(data_merged)} AMICO clusters from {os.path.basename(fitsfile)}")
                    snr_min_pzwav = None
                    snr_max_pzwav = None
                    snr_min_amico = float(data_merged["SNR_CLUSTER"].min())
                    snr_max_amico = float(data_merged["SNR_CLUSTER"].max())
        else:
            # Load from separate mergedetcat files
            mergedetcat_xml_files_dict = paths["mergedetcat_xml_files_dict"]

            if algorithm == "BOTH":
                # Load both files and combine
                all_data = []
                assert isinstance(mergedetcat_xml_files_dict, dict)
                for det_xml_key, det_xml in mergedetcat_xml_files_dict.items():
                    if not os.path.exists(det_xml):
                        raise FileNotFoundError(f"Merged detection XML not found: {det_xml}")

                    fits_filename = self._required_xml_text(
                        det_xml, "Data/ClustersFile/DataContainer/FileName"
                    )
                    fitsfile = os.path.join(paths["mergedetcat_dir"], "data", fits_filename)

                    logger.debug(f"Loading merged catalog from: {os.path.basename(fitsfile)}")
                    with fits.open(fitsfile, mode="readonly", memmap=True) as hdul:
                        _arr = np.array(hdul[1].data)
                    # Inject synthetic DET_CODE_NB if absent (per-algorithm catalogs lack it)
                    if _arr.dtype.names is not None and "DET_CODE_NB" not in _arr.dtype.names:
                        _det_code = 2 if det_xml_key == "mergedetcat_pzwav" else 1
                        _new_dt = np.dtype(_arr.dtype.descr + [("DET_CODE_NB", np.int32)])
                        _new_arr = np.empty(len(_arr), dtype=_new_dt)
                        for _col in _arr.dtype.names:
                            _new_arr[_col] = _arr[_col]
                        _new_arr["DET_CODE_NB"] = _det_code
                        _arr = _new_arr
                    all_data.append(_arr)

                    if det_xml_key == "mergedetcat_pzwav":
                        logger.info(f"Loaded {len(all_data[-1])} PZWAV merged clusters from {os.path.basename(fitsfile)}")
                        snr_min_pzwav = float(all_data[-1]["SNR_CLUSTER"].min())
                        snr_max_pzwav = float(all_data[-1]["SNR_CLUSTER"].max())
                    elif det_xml_key == "mergedetcat_amico":
                        logger.info(f"Loaded {len(all_data[-1])} AMICO merged clusters from {os.path.basename(fitsfile)}")
                        snr_min_amico = float(all_data[-1]["SNR_CLUSTER"].min())
                        snr_max_amico = float(all_data[-1]["SNR_CLUSTER"].max())
                    else:
                        snr_min_pzwav = None
                        snr_max_pzwav = None
                        snr_min_amico = None
                        snr_max_amico = None

                # Combine arrays
                data_merged = _concatenate_common_columns(all_data)
                logger.info(f"Loaded {len(data_merged)} merged clusters in total (combined)")
            else:
                # Load single file
                assert isinstance(mergedetcat_xml_files_dict, dict)
                det_xml = mergedetcat_xml_files_dict[f"mergedetcat_{algorithm.lower()}"]
                if not os.path.exists(det_xml):
                    raise FileNotFoundError(f"Merged detection XML not found: {det_xml}")

                fits_filename = self._required_xml_text(
                    det_xml, "Data/ClustersFile/DataContainer/FileName"
                )
                fitsfile = os.path.join(paths["mergedetcat_dir"], "data", fits_filename)

                logger.debug(f"Loading merged catalog from: {os.path.basename(fitsfile)}")
                with fits.open(fitsfile, mode="readonly", memmap=True) as hdul:
                    data_merged = np.array(hdul[1].data)
                # Inject synthetic DET_CODE_NB if absent (per-algorithm catalogs lack it)
                if data_merged.dtype.names is not None and "DET_CODE_NB" not in data_merged.dtype.names:
                    _det_code = 2 if algorithm == "PZWAV" else 1
                    _new_dt = np.dtype(data_merged.dtype.descr + [("DET_CODE_NB", np.int32)])
                    _new_arr = np.empty(len(data_merged), dtype=_new_dt)
                    for _col in data_merged.dtype.names:
                        _new_arr[_col] = data_merged[_col]
                    _new_arr["DET_CODE_NB"] = _det_code
                    data_merged = _new_arr

                logger.info(f"Loaded {len(data_merged)} {algorithm} merged clusters from {os.path.basename(fitsfile)}")

                if algorithm == "PZWAV":
                    snr_min_pzwav = float(data_merged["SNR_CLUSTER"].min())
                    snr_max_pzwav = float(data_merged["SNR_CLUSTER"].max())
                    snr_min_amico = None
                    snr_max_amico = None
                elif algorithm == "AMICO":
                    snr_min_pzwav = None
                    snr_max_pzwav = None
                    snr_min_amico = float(data_merged["SNR_CLUSTER"].min())
                    snr_max_amico = float(data_merged["SNR_CLUSTER"].max())

        result = (data_merged, snr_min_pzwav, snr_max_pzwav, snr_min_amico, snr_max_amico)

        # Save to disk cache
        if self.use_disk_cache and self.disk_cache is not None:
            cache_key = f"merged_catalog_{algorithm}"
            source_files = self._get_merged_catalog_source_files(paths)
            if not self.disk_cache.set_table(
                cache_key, data_merged, source_files, {"snr": list(result[1:])}
            ):
                self.disk_cache.set(cache_key, result, source_files)

        return result

    def _set_detintile_paths_from_merged_xml(self, merged_catalog_xml: str) -> None:
        """Extract paths to individual tile detection files from gluematched/merged catalog XML and set in config."""

        try:
            detintile_pzwav_list = self._required_xml_text(
                merged_catalog_xml,
                "Parameters/Parameter[Key='InputDetectionsFiles_PZWAV']/StringValue",
            )

            resolved_pzwav_list = self._resolve_detintile_list_path(detintile_pzwav_list)
            if resolved_pzwav_list:
                self.config.config_parser.set("files", "detintile_pzwav_list", resolved_pzwav_list)
            else:
                raise FileNotFoundError(detintile_pzwav_list)
            logger.debug(f"detintile_pzwav_list from merged catalog XML: {resolved_pzwav_list}")
        except Exception as e:
            logger.warning(f"Could not set detintile_pzwav_list from the merged catalog XML: {e}")

        try:
            detintile_amico_list = self._required_xml_text(
                merged_catalog_xml,
                "Parameters/Parameter[Key='InputDetectionsFiles_AMICO']/StringValue",
            )
            resolved_amico_list = self._resolve_detintile_list_path(detintile_amico_list)
            if resolved_amico_list:
                self.config.config_parser.set("files", "detintile_amico_list", resolved_amico_list)
            else:
                raise FileNotFoundError(detintile_amico_list)
            logger.debug(f"detintile_amico_list from merged catalog XML: {resolved_amico_list}")
        except Exception as e:
            logger.warning(f"Could not set detintile_amico_list from the merged catalog XML: {e}")

    def _load_data_detcluster_by_cltile(
        self, paths: Dict[str, Any], algorithm: str
    ) -> Dict[str, Dict[str, Any]]:
        """Load individual tile detection data from separate detintile files."""
        # Try disk cache first
        if self.use_disk_cache and self.disk_cache is not None:
            cache_key = f"tile_data_{algorithm}"
            source_files = self._get_tile_data_source_files(paths)

            tiles = self._get_tile_tables(algorithm, source_files)
            if tiles is not None:
                return tiles

            cached: Optional[Dict[str, Dict[str, Any]]] = self.disk_cache.get(
                cache_key, source_files
            )
            if cached is not None:
                self._set_tile_tables(algorithm, cached, source_files)
                return cached

        # Cache miss - load data
        # Always load from separate detintile files (even when using gluematchcat for merged data)
        detfiles_list_files_dict: Dict[str, str] = paths["detfiles_list_files_dict"]

        data_by_tile = {}
        assert isinstance(detfiles_list_files_dict, dict)
        for detfiles_list_path_key, detfiles_list_path in detfiles_list_files_dict.items():
            if not os.path.exists(detfiles_list_path):
                logger.warning(f"Detection files list not found: {detfiles_list_path}")
                continue

            # Determine algorithm from the list file path
            tile_algorithm = None
            if detfiles_list_path_key == "detintile_pzwav_list":
                tile_algorithm = "PZWAV"
            elif detfiles_list_path_key == "detintile_amico_list":
                tile_algorithm = "AMICO"

            with open(detfiles_list_path, "r") as f:
                detfiles_list = json.load(f)

            _tile_id_list: list = [] # For debugging - track tile IDs we see in the lists

            for id_det_file, file in enumerate(detfiles_list):
                # Extract tile information from XML files
                xml_path = self._resolve_detintile_xml_path(file)
                if not xml_path:
                    logger.warning(f"XML file not found in expected directories: {file}")
                    continue

                logger.debug(f"Resolved detintile XML path: {xml_path}")
                dirpath = os.path.dirname(xml_path)
                while dirpath and not os.path.exists(os.path.join(dirpath, "data/")):
                    parent_dir = os.path.dirname(dirpath)
                    if parent_dir == dirpath:
                        break
                    dirpath = parent_dir

                if not os.path.exists(os.path.join(dirpath, "data/")):
                    logger.warning(f"Could not determine data directory for detintile XML: {xml_path}")
                    continue

                logger.debug(f"Determined directory path for data/ dir: {dirpath}")

                try:
                    tile_file = self._required_xml_text(
                        xml_path, "Data/SpatialInformation/DataContainer/FileName"
                    )
                except Exception as e:
                    logger.warning(f"Invalid tile metadata in {xml_path}: {e}")
                    continue
                # Use {dirpath}/data for tile data (even when using gluematchcat for merged data)
                tile_file_path = os.path.join(dirpath, "data", tile_file)

                if not os.path.exists(tile_file_path):
                    logger.warning(f"Tile definition file not found: {tile_file_path}")
                    continue

                with open(tile_file_path, "r") as tf:
                    tile_info = json.load(tf)
                tile_id = tile_info["TILE_ID"]

                if tile_id in _tile_id_list:
                    logger.warning(f"Duplicate tile ID found in detintile lists: {tile_id}")
                    tile_id = id_det_file  # Fallback to using index as tile ID to avoid overwriting
                    _tile_id_list.append(tile_id)
                else:
                    _tile_id_list.append(tile_id)

                logger.debug(f"tile_id_list: {_tile_id_list}")

                # When loading BOTH algorithms, use composite key to avoid overwriting
                # Format: "tileid" for single algorithm, "tileid_ALGORITHM" for BOTH
                if algorithm == "BOTH" and tile_algorithm:
                    tile_key = f"{tile_id}_{tile_algorithm}"
                else:
                    tile_key = tile_id

                try:
                    fits_file = self._required_xml_text(
                        xml_path, "Data/ClustersFile/DataContainer/FileName"
                    )
                except Exception as e:
                    logger.warning(f"Invalid cluster FITS metadata in {xml_path}: {e}")
                    continue
                # Load FITS data for this tile
                fits_path = os.path.join(dirpath, "data", fits_file)
                if not os.path.exists(fits_path):
                    logger.warning(f"FITS file not found: {fits_path}")
                    continue

                # Try to find density files
                dens_xml = None
                dens_fits = None
                for i in os.listdir(os.path.dirname(xml_path)):
                    try:
                        assert i.endswith(".xml")
                        dens_fits = self.get_xml_element(
                            os.path.join(os.path.dirname(xml_path), i),
                            "Data/PZWavDensFile/DataContainer/FileName",
                        ).text
                        assert "DENSITIES" in dens_fits
                        assert (
                            self.get_xml_element(
                                os.path.join(os.path.dirname(xml_path), i),
                                "Data/SpatialInformation/DataContainer/FileName",
                            ).text
                            == tile_file
                        )
                        dens_xml = os.path.join(os.path.dirname(xml_path), i)
                        break
                    except:
                        continue

                with fits.open(fits_path, mode="readonly", memmap=True) as hdul:
                    tile_data = hdul[1].data

                data_by_tile[tile_key] = {
                    "detxml_file": xml_path,
                    "detfits_file": fits_path,
                    "cltiledef_file": tile_file_path,
                    "densxml_file": dens_xml if dens_xml else None,
                    "densfits_file": (
                        os.path.join(dirpath, "data", dens_fits) if dens_fits else None
                    ),
                    "detfits_data": tile_data,
                    "algorithm": tile_algorithm,  # Add algorithm identifier
                    "tile_id": tile_id,  # Store original tile_id separately
                }

        data_by_tile = dict(sorted(data_by_tile.items()))
        logger.info(f"Loaded {len(data_by_tile)} individual tiles")

        # Save to disk cache
        if self.use_disk_cache and self.disk_cache is not None:
            cache_key = f"tile_data_{algorithm}"
            source_files = self._get_tile_data_source_files(paths)
            if not self._set_tile_tables(algorithm, data_by_tile, source_files):
                self.disk_cache.set(cache_key, data_by_tile, source_files)

        return data_by_tile

    def _set_tile_tables(
        self, algorithm: str, data_by_tile: Dict[str, Dict[str, Any]], source_files: list
    ) -> bool:
        """Cache tile rows as Parquet (one file per column layout) plus a small pickled index."""
        if self.disk_cache is None:
            return False
        groups: Dict[tuple, list] = {}
        for key, entry in data_by_tile.items():
            rows = entry.get("detfits_data")
            names = getattr(getattr(rows, "dtype", None), "names", None)
            if not names:
                return False
            layout = tuple((n, np.asarray(rows[n][:0]).dtype.str, np.asarray(rows[n][:0]).shape[1:]) for n in names)
            groups.setdefault(layout, []).append(key)

        index: Dict[str, Any] = {"groups": len(groups), "tiles": {}}
        for g, (layout, keys) in enumerate(groups.items()):
            dtype = np.dtype([(n, code, shape) for n, code, shape in layout])
            sizes = [len(data_by_tile[k]["detfits_data"]) for k in keys]
            rows = np.empty(sum(sizes), dtype=dtype)
            start = 0
            for key, size in zip(keys, sizes):
                src = data_by_tile[key]["detfits_data"]
                for n in dtype.names:
                    rows[n][start:start + size] = src[n]
                entry = {k: v for k, v in data_by_tile[key].items() if k != "detfits_data"}
                entry["_rows"] = (g, start, start + size)
                index["tiles"][key] = entry
                start += size
            if not self.disk_cache.set_table(f"tile_rows_{algorithm}_{g}", rows, source_files):
                return False
        self.disk_cache.set(f"tile_index_{algorithm}", index, source_files)
        return True

    def _get_tile_tables(
        self, algorithm: str, source_files: list
    ) -> Optional[Dict[str, Dict[str, Any]]]:
        """Rebuild the per-tile dict from the Parquet tile cache, or None when absent."""
        if self.disk_cache is None:
            return None
        index = self.disk_cache.get(f"tile_index_{algorithm}", source_files)
        if index is None:
            return None
        groups = []
        for g in range(index["groups"]):
            table = self.disk_cache.get_table(f"tile_rows_{algorithm}_{g}", source_files)
            if table is None:
                return None
            groups.append(table[0])
        data_by_tile = {}
        for key, entry in index["tiles"].items():
            g, start, stop = entry["_rows"]
            tile = {k: v for k, v in entry.items() if k != "_rows"}
            tile["detfits_data"] = groups[g][start:stop]
            data_by_tile[key] = tile
        return data_by_tile

    def _members_fits_path(self, paths: Dict[str, Any]) -> Optional[str]:
        """Resolve the GlueMatchCat members FITS file, or None if not configured/found."""
        gluematchcat_members_xml = paths.get("gluematchcat_members_xml")
        if gluematchcat_members_xml is None:
            return None

        gluematchcat_dir = paths.get("gluematchcat_dir")
        if gluematchcat_dir is None:
            logger.warning("gluematchcat_dir not available for members loading")
            return None

        try:
            fits_filename = self._required_xml_text(
                gluematchcat_members_xml, "Data/RichMembersFile/DataContainer/FileName"
            )
        except Exception as e:
            logger.warning(f"Could not extract members FITS filename from XML: {e}")
            return None

        fitsfile = os.path.join(gluematchcat_dir, "data", fits_filename)
        if not os.path.exists(fitsfile):
            logger.warning(f"Members FITS file not found: {fitsfile}")
            return None
        return fitsfile

    def _load_data_gluematchcat_members(
        self, paths: Dict[str, Any], fitsfile: Optional[str] = None
    ) -> Optional[np.ndarray]:
        """Load the members catalog: only MEMBER_COLUMNS, sorted by ID_UNIQUE_CLUSTER.

        The pruned table is disk-cached (Parquet, else pickle) keyed by the FITS and XML mtimes.
        """
        fitsfile = fitsfile or self._members_fits_path(paths)
        if fitsfile is None:
            return None
        source_files = [fitsfile, paths["gluematchcat_members_xml"]]
        if self.use_disk_cache and self.disk_cache is not None:
            table = self.disk_cache.get_table("members", source_files, list(MEMBER_COLUMNS))
            if table is not None:
                return table[0]
            cached = self.disk_cache.get("members_pruned", source_files)
            if cached is not None:
                return cached

        logger.debug(f"Loading cluster members from: {os.path.basename(fitsfile)}")
        with fits.open(fitsfile, mode="readonly", memmap=True) as hdul:
            rows = hdul[1].data
            names = [n for n in MEMBER_COLUMNS if n in rows.dtype.names]
            cols = {n: np.asarray(rows[n]) for n in names}
            data_members = np.empty(
                len(rows), dtype=[(n, cols[n].dtype.newbyteorder("="), cols[n].shape[1:]) for n in names]
            )
            for n in names:
                data_members[n] = cols[n]
            del cols
        if "ID_UNIQUE_CLUSTER" in names:
            data_members = data_members[np.argsort(data_members["ID_UNIQUE_CLUSTER"], kind="stable")]
        logger.info(f"Loaded {len(data_members)} member galaxy entries ({len(names)} columns) from {os.path.basename(fitsfile)}")

        if self.use_disk_cache and self.disk_cache is not None:
            if not self.disk_cache.set_table("members", data_members, source_files):
                self.disk_cache.set("members_pruned", data_members, source_files)
        return data_members

    def get_gluematchcat_members(self, data: Dict[str, Any]) -> Optional[np.ndarray]:
        """Return member galaxies (MEMBER_COLUMNS, ID-sorted), read once and shared by all algorithms."""
        if data.get("data_gluematchcat_members") is not None:
            return data["data_gluematchcat_members"]
        fitsfile = self._members_fits_path(data.get("paths") or {})
        if fitsfile is None:
            return None
        with self._load_lock:
            if fitsfile not in self._members:
                members = self._load_data_gluematchcat_members(data["paths"], fitsfile)
                if members is None:
                    return None
                self._members[fitsfile] = members
        return self._members[fitsfile]

    def members_for_cluster(self, members: np.ndarray, cluster_id: int) -> np.ndarray:
        """Rows of ``members`` for one cluster: binary search on the shared sorted catalog."""
        ids = members["ID_UNIQUE_CLUSTER"]
        if any(members is m for m in self._members.values()):
            lo = np.searchsorted(ids, cluster_id, side="left")
            hi = np.searchsorted(ids, cluster_id, side="right")
            return members[lo:hi]
        return members[ids == cluster_id]

    def _load_catred_info(self, paths: Dict[str, str]) -> pd.DataFrame:
        """Load CATRED file information and polygon data."""
        # Try disk cache first
        if self.use_disk_cache and self.disk_cache is not None:
            cache_key = "catred_fileinfo"
            catred_dir = self._get_catred_dir(paths)
            source_files = self._catred_cache_sources(paths, catred_dir)

            cached = self.disk_cache.get(cache_key, source_files)
            if cached is not None:
                return cached

        # Cache miss - load or generate data
        catred_fileinfo_csv = paths["catred_fileinfo_csv"]
        catred_polygon_pkl = paths["catred_polygon_pkl"]

        # Get catred directory from config
        if self.config and hasattr(self.config, "catred_dir"):
            catred_dir = self.config.catred_dir
        else:
            # Fallback to rr2_downloads/DpdLE3clFullInputCat
            catred_dir = os.path.join(
                os.path.dirname(paths["catred_fileinfo_csv"]), "DpdLE3clFullInputCat"
            )

        if not os.path.exists(catred_dir):
            logger.warning(f"CATRED directory not found at {catred_dir}")
            return pd.DataFrame()

        # Load CSV file info or generate it if it doesn't exist
        catred_fileinfo_df = pd.DataFrame()
        if os.path.exists(catred_fileinfo_csv):
            logger.debug(f"Reading catred_fileinfo.csv from {os.path.dirname(catred_fileinfo_csv)}")
            catred_fileinfo_df = pd.read_csv(catred_fileinfo_csv)
            catred_fileinfo_df.set_index("uid", inplace=True)
            try:
                catred_fileinfo_df_wd = pd.read_csv(
                    catred_fileinfo_csv.replace(".csv", "_with_duplicates.csv")
                )
                # Get list of XML files
                catredxmlfiles = [i for i in os.listdir(catred_dir) if i.endswith(".xml")]
                for subdir in os.listdir(catred_dir):
                    subdir_path = os.path.join(catred_dir, subdir)
                    if os.path.isdir(subdir_path):
                        subdir_xmlfiles = [i for i in os.listdir(subdir_path) if i.endswith(".xml")]
                        catredxmlfiles.extend([os.path.join(subdir, i) for i in subdir_xmlfiles])
                # Check for mismatch in number of entries
                if len(catred_fileinfo_df_wd) != len(catredxmlfiles):
                    logger.warning(
                        "Number of entries in catred_fileinfo.csv does not match number of CATRED XML files. Regenerating."
                    )
                    catred_fileinfo_df = self._generate_catred_fileinfo(
                        paths, catredxmlfiles=catredxmlfiles, add_mertile_radec_center=False
                    )
            except FileNotFoundError:
                pass
            logger.debug("Loaded catred file info")
        else:
            logger.info(f"catred_fileinfo.csv not found in {os.path.dirname(catred_fileinfo_csv)}; generating it")
            catred_fileinfo_df = self._generate_catred_fileinfo(paths)

        # Tile polygons, matched to the rows by MER tile ID (see _attach_catred_polygons)
        if not catred_fileinfo_df.empty:
            catred_fileinfo_df = self._attach_catred_polygons(catred_fileinfo_df, catred_polygon_pkl)
            none_count = int(catred_fileinfo_df["polygon"].isna().sum())
            if none_count > 0:
                missing_ids = catred_fileinfo_df.loc[catred_fileinfo_df["polygon"].isna(), "mertileid"].tolist()[:10]
                logger.warning(
                    f"{none_count}/{len(catred_fileinfo_df)} rows have no tile polygon (e.g. tiles {missing_ids})"
                )
        else:
            logger.warning("Cannot attach polygons - catred_fileinfo_df is empty")

        # Validate polygon coverage
        if not catred_fileinfo_df.empty and "polygon" in catred_fileinfo_df.columns:
            polygon_coverage = (1 - catred_fileinfo_df["polygon"].isna().sum() / len(catred_fileinfo_df)) * 100
            logger.debug(f"Polygon coverage: {polygon_coverage:.1f}%")

            if polygon_coverage < 95:
                logger.warning(f"Low polygon coverage ({polygon_coverage:.1f}%) - consider regenerating polygons")

        # Save to disk cache
        if self.use_disk_cache and not catred_fileinfo_df.empty and self.disk_cache is not None:
            cache_key = "catred_fileinfo"
            catred_dir = self._get_catred_dir(paths)
            source_files = self._catred_cache_sources(paths, catred_dir)
            self.disk_cache.set(cache_key, catred_fileinfo_df, source_files)

        return catred_fileinfo_df

    def _generate_catred_fileinfo(
        self,
        paths: Dict[str, str],
        catredxmlfiles: Optional[List[str]] = None,
        add_mertile_radec_center: Optional[bool] = True,
    ) -> pd.DataFrame:
        """
        Generate catred_fileinfo.csv from XML files.
         - If catredxmlfiles is provided, it will use that list of XML files instead of scanning the directory.
         This is useful for testing or if the XML files are located in a different directory.
         - If add_mertile_radec_center is True, it will also extract the RA and Dec of the tile center from the XML and add them as columns in the DataFrame.
         This can be useful for spatial queries or visualizations that require the tile center coordinates.

        """

        logger.info("Processing CATRED XML files to create catred_fileinfo")

        # Get catred directory from config
        if self.config and hasattr(self.config, "catred_dir"):
            catred_dir = self.config.catred_dir
        else:
            # Fallback to DpdLE3clFullInputCat
            catred_dir = os.path.join(
                os.path.dirname(paths["catred_fileinfo_csv"]), "DpdLE3clFullInputCat"
            )

        catred_fileinfo_csv = paths["catred_fileinfo_csv"]

        if not os.path.exists(catred_dir):
            logger.warning(f"CATRED directory not found at {catred_dir}")
            return pd.DataFrame()

        if catredxmlfiles is None:
            # Get list of XML files
            catredxmlfiles = [i for i in os.listdir(catred_dir) if i.endswith(".xml")]

            # Get xml files from each subdirectory (named for DSR) too
            for subdir in os.listdir(catred_dir):
                subdir_path = os.path.join(catred_dir, subdir)
                if os.path.isdir(subdir_path):
                    subdir_xmlfiles = [i for i in os.listdir(subdir_path) if i.endswith(".xml")]
                    catredxmlfiles.extend([os.path.join(subdir, i) for i in subdir_xmlfiles])

        if not catredxmlfiles:
            logger.warning(f"No XML files found in {catred_dir}")
            return pd.DataFrame()

        if add_mertile_radec_center:
            try:
                mertile_dir = os.path.join(self.config._data_base_dir, "DpdMerTile")
            except Exception as e:
                logger.error(f"Error determining mertile_dir for RA/Dec extraction: {e}")
                add_mertile_radec_center = False
            # print(
            #     "add_mertile_radec_center is True - will attempt to extract RA/Dec center from XML files and add to DataFrame"
            # )
            # xmlfiles_mertiledef = [i for i in os.listdir(mertile_dir) if i.endswith(".xml")]

        logger.info(f"Found {len(catredxmlfiles)} CATRED XML files")

        self.missing_mertile_definitions = []
        catred_fileinfo: Dict[int, Dict[str, Any]] = {}
        for uid, catredxmlfile in enumerate(catredxmlfiles):
            try:
                catred_fileinfo[uid] = {}
                # Store XML file path
                catred_fileinfo[uid]["xml_file"] = os.path.join(catred_dir, catredxmlfile)

                # Extract tile ID from XML
                mertileid = self.get_xml_element(
                    os.path.join(catred_dir, catredxmlfile), "Data/TileIndex"
                ).text
                catred_fileinfo[uid]["mertileid"] = int(mertileid)

                catred_fileinfo[uid]["ra_center"] = None
                catred_fileinfo[uid]["dec_center"] = None

                if add_mertile_radec_center:
                    try:
                        xmlfile_mertiledef = glob.glob(os.path.join(mertile_dir, f"*{mertileid}*.xml"))[
                            0
                        ]
                        if xmlfile_mertiledef:
                            ra_center = self.get_xml_element(xmlfile_mertiledef, "Data/RaCen").text
                            dec_center = self.get_xml_element(xmlfile_mertiledef, "Data/DecCen").text
                            catred_fileinfo[uid]["ra_center"] = float(ra_center)
                            catred_fileinfo[uid]["dec_center"] = float(dec_center)
                    except Exception as e:
                        logger.warning(
                            f"Failed to extract RA/Dec center for mertileid {mertileid} from mertile definition XML: {e}"
                        )
                        self.missing_mertile_definitions.append(mertileid)


                # Extract FITS file name from XML
                catred_fitsfile = self.get_xml_element(
                    os.path.join(catred_dir, catredxmlfile), "Data/Catalog/DataContainer/FileName"
                ).text
                catred_fileinfo[uid]["fits_file"] = os.path.join(
                    os.path.dirname(catred_fileinfo[uid]["xml_file"]), catred_fitsfile
                )

                # Extract dataset release version from XML
                dataset_release = self.get_xml_element(
                    os.path.join(catred_dir, catredxmlfile), "Header/DataSetRelease"
                ).text
                catred_fileinfo[uid]["dataset_release"] = dataset_release

                # Extract creation date from XML
                creation_date = self.get_xml_element(
                    os.path.join(catred_dir, catredxmlfile), "Header/CreationDate"
                ).text
                catred_fileinfo[uid]["creation_date"] = (
                    datetime.datetime.strptime(creation_date[:-2], "%Y-%m-%dT%H:%M:%S.%f")
                    .date()
                    .isoformat()
                )

                manualvalidationstatus = self.get_xml_element(
                    os.path.join(catred_dir, catredxmlfile), "Header/ManualValidationStatus"
                ).text
                catred_fileinfo[uid]["manual_validation_status"] = manualvalidationstatus

                # Add a column for remarks (empty for now)
                catred_fileinfo[uid]["remarks"] = ""

            except Exception as e:
                logger.warning(f"Failed to process {catredxmlfile}: {e}")
                continue

        if not catred_fileinfo:
            logger.warning("No valid CATRED file information could be extracted")
            return pd.DataFrame()

        # Create DataFrame
        catred_fileinfo_df = pd.DataFrame.from_dict(catred_fileinfo, orient="index")
        cols = [
            "mertileid",
            "dataset_release",
            "creation_date",
            "xml_file",
            "fits_file",
            "manual_validation_status",
            "remarks",
        ]
        if add_mertile_radec_center:
            cols.insert(1, "ra_center")
            cols.insert(2, "dec_center")
        catred_fileinfo_df = catred_fileinfo_df[cols]
        catred_fileinfo_df.index.name = "uid"

        # Handle duplicates:
        # If multiple rows with same mertileid and dataset_release exist, keep only the latest creation_date
        mertileid_valuecounts = catred_fileinfo_df[
            "mertileid"
        ].value_counts()  # count occurrences of each mertileid
        mertileid_valuecounts_mask = mertileid_valuecounts > len(
            catred_fileinfo_df["dataset_release"].unique()
        )  # create mask for mertileids with duplicates across dataset_releases
        duplicate_indices = mertileid_valuecounts[
            mertileid_valuecounts_mask
        ].index  # get the mertileids that are duplicated
        # method 1: loop through duplicates and drop older ones
        # for mertileid in duplicate_indices:
        #     duplicate_rows = catred_fileinfo_df[catred_fileinfo_df['mertileid'] == mertileid]
        #     for dataset_release in duplicate_rows['dataset_release'].unique():
        #         subset = duplicate_rows[duplicate_rows['dataset_release'] == dataset_release]
        #         if len(subset) > 1:
        #             latest_row = subset.loc[subset['creation_date'].idxmax()]
        #             rows_to_drop = subset.index.difference([latest_row.name])
        #             catred_fileinfo_df.drop(rows_to_drop, inplace=True)
        # method 2: groupby and filter
        duplicate_indices_allentries = catred_fileinfo_df[
            catred_fileinfo_df["mertileid"].isin(duplicate_indices)
        ]  # get all entries with duplicate mertileids
        rest = catred_fileinfo_df[
            ~catred_fileinfo_df["mertileid"].isin(duplicate_indices)
        ]  # get all entries without duplicate mertileids
        non_duplicate_combinations = duplicate_indices_allentries.groupby(
            ["mertileid", "dataset_release"]
        ).filter(
            lambda x: len(x) == 1
        )  # get non-duplicated (mertileid, dataset_release) combinations
        duplicate_combinations = duplicate_indices_allentries.groupby(
            ["mertileid", "dataset_release"]
        ).filter(
            lambda x: len(x) > 1
        )  # get duplicated (mertileid, dataset_release) combinations
        if not duplicate_combinations.empty:
            logger.info(
                f"Found {len(duplicate_combinations)} duplicate CATRED entries based on "
                f"(mertileid, dataset_release) combinations. Keeping only latest creation_date entries."
            )
            duplicate_combinations["remarks"] = "duplicate"
            catred_fileinfo_df_wd = pd.concat(
                [rest, non_duplicate_combinations, duplicate_combinations]
            )
            catred_fileinfo_df_wd = catred_fileinfo_df_wd.sort_index(inplace=False)
            catred_fileinfo_df_wd = catred_fileinfo_df_wd.reset_index(drop=True, inplace=False)
            catred_fileinfo_df_wd.index.name = "uid"
            catred_fileinfo_df_wd.index = catred_fileinfo_df_wd.index.astype(int)
            catred_fileinfo_df_wd.to_csv(
                catred_fileinfo_csv.replace(".csv", "_with_duplicates.csv"), index=True
            )
        latest_duplicates_by_creationdate = duplicate_combinations.loc[
            duplicate_combinations.groupby(["mertileid", "dataset_release"])[
                "creation_date"
            ].idxmax()
        ]  # for duplicated combinations, keep only the latest creation_date entry

        # reassemble the dataframe
        catred_fileinfo_df = pd.concat(
            [rest, non_duplicate_combinations, latest_duplicates_by_creationdate]
        )
        catred_fileinfo_df = catred_fileinfo_df.sort_index(inplace=False)
        catred_fileinfo_df = catred_fileinfo_df.reset_index(drop=True, inplace=False)
        catred_fileinfo_df.index.name = "uid"

        # Save the DataFrame to a CSV file
        output_csv = paths["catred_fileinfo_csv"]
        os.makedirs(os.path.dirname(output_csv), exist_ok=True)
        catred_fileinfo_df.to_csv(output_csv, index=True)
        logger.info(f"Saved catred_fileinfo.csv to {output_csv}")

        return catred_fileinfo_df

    @staticmethod
    def _catred_cache_sources(paths: Dict[str, str], catred_dir: str) -> List[str]:
        """Files whose mtimes key the cached catred_info: the CATRED folder, the CSV (it can be
        replaced in place without touching the folder) and the tile polygons."""
        folder = os.path.dirname(paths["catred_polygon_pkl"])
        return [catred_dir, paths["catred_fileinfo_csv"], os.path.join(folder, CATRED_POLYGONS_PKL)]

    def _attach_catred_polygons(self, catred_fileinfo_df: pd.DataFrame, polygon_pkl: str) -> pd.DataFrame:
        """Add the "polygon" column: each row gets the polygon of its MER tile (mertileid).

        Polygons are stored in catred_polygons_by_mertileid.pkl as {mertileid: Polygon}; a
        tile's polygon is the same in every dataset release, so the row order of
        catred_fileinfo.csv does not matter. The legacy catred_polygons_by_tileid.pkl is
        keyed by CSV row number (uid) and only matches the CSV it was made with: it is
        converted only when every polygon lies on its row's tile centre, else the polygons
        are read again from the XMLs. The legacy file itself is never changed.
        """
        folder = os.path.dirname(polygon_pkl)
        tile_pkl = os.path.join(folder, CATRED_POLYGONS_PKL)

        polygons = _read_polygon_pickle(tile_pkl)
        if polygons is None or not _keyed_by_tile(polygons):
            polygons = None
            for legacy_pkl in dict.fromkeys([polygon_pkl, os.path.join(folder, CATRED_POLYGONS_LEGACY_PKL)]):
                legacy = _read_polygon_pickle(legacy_pkl) if legacy_pkl != tile_pkl else None
                if not legacy:
                    continue
                if _keyed_by_tile(legacy):
                    polygons = legacy
                else:
                    polygons = _polygons_from_uid_pickle(catred_fileinfo_df, legacy)
                    if polygons is None:
                        logger.info(
                            f"{os.path.basename(legacy_pkl)} is keyed by CSV row and does not match "
                            "catred_fileinfo.csv; reading the tile polygons from the XMLs"
                        )
                if polygons is not None:
                    _write_polygon_pickle(tile_pkl, polygons)
                    break
            if polygons is None:
                polygons = self._extract_catred_polygons(catred_fileinfo_df)
                if polygons:
                    _write_polygon_pickle(tile_pkl, polygons)

        df = catred_fileinfo_df.copy()
        df["polygon"] = [polygons.get(int(t)) for t in df["mertileid"]]
        return df

    def _extract_catred_polygons(self, catred_fileinfo_df: pd.DataFrame) -> Dict[int, Any]:
        """{mertileid: Polygon} from Data/SpatialCoverage/Polygon, one XML read per tile."""
        try:
            from shapely.geometry import Polygon as ShapelyPolygon
        except ImportError:
            logger.warning("Shapely not available - cannot generate polygon data")
            return {}

        def polygon_from_xml(xml_file):
            try:
                merpolygon = self.get_xml_element(xml_file, "Data/SpatialCoverage/Polygon")
                vertices = [
                    (float(v.find("C1").text), float(v.find("C2").text)) for v in merpolygon.findall("Vertex")
                ]
                return ShapelyPolygon(vertices)
            except Exception as e:
                logger.warning(f"Failed to extract polygon from {xml_file}: {e}")
                return None

        xml_by_tile = catred_fileinfo_df.groupby("mertileid", sort=False)["xml_file"].apply(list)
        logger.info(f"Extracting CATRED polygons of {len(xml_by_tile)} MER tiles from their XML files")
        polygons = {}
        for tile, xml_files in xml_by_tile.items():
            for xml_file in xml_files:  # same tile in every release: the first readable XML is enough
                polygon = polygon_from_xml(xml_file)
                if polygon is not None:
                    polygons[int(tile)] = polygon
                    break
        if not polygons:
            logger.error("No valid polygons could be extracted")
        return polygons

    def _load_effcovmask_info(self, paths: Dict[str, str]) -> pd.DataFrame:
        """Load effective coverage mask file info, generating if not exists (based on notebook cell 29)."""
        effcovmask_fileinfo_csv = paths["effcovmask_fileinfo_csv"]

        # Get effcovmask_dir from config
        if self.config and hasattr(self.config, "effcovmask_dir"):
            effcovmask_dir = self.config.effcovmask_dir
        else:
            # Fallback to rr2_downloads/DpdHealpixEffectiveCoverageVMPZ
            effcovmask_dir = os.path.join(
                os.path.dirname(paths["effcovmask_fileinfo_csv"]), "DpdHealpixEffectiveCoverageVMPZ"
            )

        if not os.path.exists(effcovmask_dir):
            logger.warning(f"Effective coverage mask directory not found at {effcovmask_dir}")
            return pd.DataFrame()

        # Check if CSV file exists
        if os.path.exists(effcovmask_fileinfo_csv):
            logger.debug(f"Reading effcovmask_fileinfo.csv from {os.path.dirname(effcovmask_fileinfo_csv)}")
            effcovmask_fileinfo_df = pd.read_csv(effcovmask_fileinfo_csv)
            effcovmask_fileinfo_df.set_index("uid", inplace=True)
            try:
                effcovmask_fileinfo_df_wd = pd.read_csv(
                    effcovmask_fileinfo_csv.replace(".csv", "_with_duplicates.csv")
                )
                # Get list of XML files
                effcovxmlfiles = [
                    i
                    for i in os.listdir(effcovmask_dir)
                    if i.endswith(".xml") and "DpdHealpixEffectiveCoverageVMPZ" in i
                ]
                for subdir in os.listdir(effcovmask_dir):
                    subdir_path = os.path.join(effcovmask_dir, subdir)
                    if os.path.isdir(subdir_path):
                        subdir_files = [
                            os.path.join(subdir, f)
                            for f in os.listdir(subdir_path)
                            if f.endswith(".xml") and "DpdHealpixEffectiveCoverageVMPZ" in f
                        ]
                        effcovxmlfiles.extend(subdir_files)
                # Check for mismatch in number of entries
                if len(effcovmask_fileinfo_df_wd) != len(effcovxmlfiles):
                    logger.warning(
                        "Number of entries in effcovmask_fileinfo.csv does not match number of effective coverage XML files. Regenerating."
                    )
                    effcovmask_fileinfo_df = self._generate_effcovmask_fileinfo(paths)
            except FileNotFoundError:
                pass

            logger.debug("effcovmask_fileinfo loaded from CSV file")
        else:
            logger.info(f"effcovmask_fileinfo.csv not found at {effcovmask_fileinfo_csv}; generating it")
            effcovmask_fileinfo_df = self._generate_effcovmask_fileinfo(paths)

        return effcovmask_fileinfo_df

    def _generate_effcovmask_fileinfo(self, paths: Dict[str, str], effcovxmlfiles: Optional[list] = None) -> pd.DataFrame:
        """Generate effcovmask_fileinfo.csv from XML files (based on notebook cell 29)."""
        logger.info("Processing effective coverage mask XML files to create effcovmask_fileinfo")

        # Get effcovmask_dir from config
        if self.config and hasattr(self.config, "effcovmask_dir"):
            effcovmask_dir = self.config.effcovmask_dir
        else:
            # Fallback to rr2_downloads/DpdHealpixEffectiveCoverageVMPZ
            effcovmask_dir = os.path.join(
                os.path.dirname(paths["effcovmask_fileinfo_csv"]), "DpdHealpixEffectiveCoverageVMPZ"
            )

        if not os.path.exists(effcovmask_dir):
            logger.warning(f"Effective coverage mask directory not found at {effcovmask_dir}")
            return pd.DataFrame()

        if effcovxmlfiles is None:
            # Get list of XML files
            effcovxmlfiles = [i for i in os.listdir(effcovmask_dir) if i.endswith(".xml") and "DpdHealpixEffectiveCoverageVMPZ" in i]

            # Get xml files from each subdirectory (named for DSR) too
            for subdir in os.listdir(effcovmask_dir):
                subdir_path = os.path.join(effcovmask_dir, subdir)
                if os.path.isdir(subdir_path):
                    subdir_files = [f for f in os.listdir(subdir_path) if f.endswith(".xml") and "DpdHealpixEffectiveCoverageVMPZ" in f]
                    effcovxmlfiles.extend([os.path.join(subdir, i) for i in subdir_files])

        if not effcovxmlfiles:
            logger.warning(f"No effective coverage XML files found in {effcovmask_dir}")
            return pd.DataFrame()

        logger.info(f"Found {len(effcovxmlfiles)} effective coverage XML files")

        effcovmask_fileinfo: Dict[int, Dict[str, Any]] = {}
        for uid, effcovxmlfile in enumerate(effcovxmlfiles):
            try:
                effcovmask_fileinfo[uid] = {}
                effcovmask_fileinfo[uid]["xml_file"] = os.path.join(effcovmask_dir, effcovxmlfile)

                # Extract tile ID from XML (different path than catred)
                mertileid = self.get_xml_element(
                    os.path.join(effcovmask_dir, effcovxmlfile),
                    "Data/EffectiveCoverageMaskHealpixParams/PatchTileList/TileIndexList",
                ).text
                effcovmask_fileinfo[uid]["mertileid"] = int(mertileid)

                # Extract FITS file name from XML (different path than catred)
                effcov_fitsfile = self.get_xml_element(
                    os.path.join(effcovmask_dir, effcovxmlfile),
                    "Data/EffectiveCoverageMaskHealpix/DataContainer/FileName",
                ).text
                effcovmask_fileinfo[uid]["fits_file"] = os.path.join(
                    os.path.dirname(effcovmask_fileinfo[uid]["xml_file"]), effcov_fitsfile
                )

                # Extract dataset release version from XML
                dataset_release = self.get_xml_element(
                    os.path.join(effcovmask_dir, effcovxmlfile), "Header/DataSetRelease"
                ).text
                effcovmask_fileinfo[uid]["dataset_release"] = dataset_release

                # Extract creation date from XML
                creation_date = self.get_xml_element(
                    os.path.join(effcovmask_dir, effcovxmlfile), "Header/CreationDate"
                ).text
                effcovmask_fileinfo[uid]["creation_date"] = (
                    datetime.datetime.strptime(creation_date[:-2], "%Y-%m-%dT%H:%M:%S.%f")
                    .date()
                    .isoformat()
                )

                # Add a column for remarks (empty for now)
                effcovmask_fileinfo[uid]["remarks"] = ""

            except Exception as e:
                logger.warning(f"Failed to process {effcovxmlfile}: {e}")
                continue

        if not effcovmask_fileinfo:
            logger.warning("No valid effective coverage file information could be extracted")
            return pd.DataFrame()

        # Create DataFrame
        effcovmask_fileinfo_df = pd.DataFrame.from_dict(effcovmask_fileinfo, orient="index")
        effcovmask_fileinfo_df = effcovmask_fileinfo_df[
            ["mertileid", "dataset_release", "creation_date", "xml_file", "fits_file", "remarks"]
        ]
        effcovmask_fileinfo_df.index.name = "uid"

        # Handle duplicates:
        # If multiple rows with same mertileid and dataset_release exist, keep only the latest creation_date

        mertileid_valuecounts = effcovmask_fileinfo_df[
            "mertileid"
        ].value_counts()  # count occurrences of each mertileid
        mertileid_valuecounts_mask = mertileid_valuecounts > len(
            effcovmask_fileinfo_df["dataset_release"].unique()
        )  # create mask for mertileids with duplicates across dataset_releases
        duplicate_indices = mertileid_valuecounts[
            mertileid_valuecounts_mask
        ].index  # get the mertileids that are duplicated
        # method: groupby and filter
        duplicate_indices_allentries = effcovmask_fileinfo_df[
            effcovmask_fileinfo_df["mertileid"].isin(duplicate_indices)
        ]  # get all entries with duplicate mertileids
        rest = effcovmask_fileinfo_df[
            ~effcovmask_fileinfo_df["mertileid"].isin(duplicate_indices)
        ]  # get all entries without duplicate mertileids
        non_duplicate_combinations = duplicate_indices_allentries.groupby(
            ["mertileid", "dataset_release"]
        ).filter(
            lambda x: len(x) == 1
        )  # get non-duplicated (mertileid, dataset_release) combinations
        duplicate_combinations = duplicate_indices_allentries.groupby(
            ["mertileid", "dataset_release"]
        ).filter(
            lambda x: len(x) > 1
        )  # get duplicated (mertileid, dataset_release) combinations
        if not duplicate_combinations.empty:
            logger.info(
                f"Found {len(duplicate_combinations)} duplicate effective coverage mask entries based on "
                f"(mertileid, dataset_release) combinations. Keeping only latest creation_date entries."
            )
            duplicate_combinations["remarks"] = "duplicate"
            effcovmask_fileinfo_df_wd = pd.concat(
                [rest, non_duplicate_combinations, duplicate_combinations]
            )
            effcovmask_fileinfo_df_wd = effcovmask_fileinfo_df_wd.sort_index(inplace=False)
            effcovmask_fileinfo_df_wd = effcovmask_fileinfo_df_wd.reset_index(
                drop=True, inplace=False
            )
            effcovmask_fileinfo_df_wd.index.name = "uid"
            effcovmask_fileinfo_df_wd.to_csv(
                paths["effcovmask_fileinfo_csv"].replace(".csv", "_with_duplicates.csv"), index=True
            )
        latest_duplicates_by_creationdate = duplicate_combinations.loc[
            duplicate_combinations.groupby(["mertileid", "dataset_release"])[
                "creation_date"
            ].idxmax()
        ]  # for duplicated combinations, keep only the latest creation_date entry

        # reassemble the dataframe
        effcovmask_fileinfo_df = pd.concat(
            [rest, non_duplicate_combinations, latest_duplicates_by_creationdate]
        )
        effcovmask_fileinfo_df = effcovmask_fileinfo_df.sort_index(inplace=False)
        effcovmask_fileinfo_df = effcovmask_fileinfo_df.reset_index(drop=True, inplace=False)
        effcovmask_fileinfo_df.index.name = "uid"

        logger.info(f"Generated effcovmask_fileinfo for {len(effcovmask_fileinfo_df)} files")

        # Save the DataFrame to a CSV file
        output_csv = paths["effcovmask_fileinfo_csv"]
        os.makedirs(os.path.dirname(output_csv), exist_ok=True)
        effcovmask_fileinfo_df.to_csv(output_csv, index=True)
        logger.info(f"Saved effcovmask_fileinfo.csv to {output_csv}")

        return effcovmask_fileinfo_df

    def clear_cache(self) -> None:
        """Clear the data cache to free memory."""
        self.data_cache.clear()
        logger.info("Data cache cleared")
        if self.use_disk_cache:
            logger.info("Disk cache still contains data. Use clear_disk_cache() to clear it.")

    def clear_disk_cache(self, key) -> None:
        """Clear disk cache entries.

        Args:
            key: Specific cache key to clear (None = clear all)
        """
        if self.use_disk_cache and self.disk_cache is not None:
            self.disk_cache.clear(key)
        else:
            logger.warning("Disk cache not available")

    def get_cache_info(self) -> Dict[str, Any]:
        """Get disk cache information and statistics."""
        if self.use_disk_cache and self.disk_cache is not None:
            return self.disk_cache.get_cache_info()
        else:
            return {"status": "Disk cache not available"}

    def _get_merged_catalog_source_files(self, paths: Dict[str, Any]) -> list:
        """Get list of source files for merged catalog (for cache invalidation)."""
        source_files = []
        if paths.get("use_gluematchcat"):
            if os.path.exists(paths.get("gluematchcat_clusters_xml", "")):
                source_files.append(paths["gluematchcat_clusters_xml"])
        else:
            for xml_path in paths.get("mergedetcat_xml_files_dict", {}).values():
                if os.path.exists(xml_path):
                    source_files.append(xml_path)
        return source_files

    def _get_tile_data_source_files(self, paths: Dict[str, Any]) -> list:
        """Get list of source files for tile data (for cache invalidation)."""
        source_files = []
        for list_path in paths.get("detfiles_list_files_dict", {}).values():
            if os.path.exists(list_path):
                source_files.append(list_path)
        return source_files

    def get_memory_stats(self) -> Optional[Dict[str, Any]]:
        """
        Get memory usage statistics.

        Returns:
            Dictionary with memory stats or None if memory manager not available
        """
        if self.memory_manager:
            return self.memory_manager.get_memory_stats()
        return None

    def print_memory_report(self) -> None:
        """Log a detailed memory and cache usage report (INFO)."""
        if self.memory_manager:
            self.memory_manager.print_cache_report(self.data_cache)
        else:
            logger.warning("Memory manager not available - cannot generate report")

    def clear_memory_cache(self) -> None:
        """Manually clear all in-memory cached data."""
        cleared = len(self.data_cache)
        self.data_cache.clear()
        if self.memory_manager:
            self.memory_manager.access_times.clear()
        logger.info(f"Cleared {cleared} items from memory cache")

    def _get_catred_dir(self, paths: Dict[str, str]) -> str:
        """Get CATRED directory path."""
        if (
            self.config
            and hasattr(self.config, "catred_dir")
            and isinstance(self.config.catred_dir, str)
        ):
            return self.config.catred_dir
        else:
            return os.path.join(
                os.path.dirname(paths.get("catred_fileinfo_csv", "")), "DpdLE3clFullInputCat"
            )

    def get_cached_algorithms(self) -> list:
        """Get list of currently cached algorithms."""
        return list(self.data_cache.keys())
