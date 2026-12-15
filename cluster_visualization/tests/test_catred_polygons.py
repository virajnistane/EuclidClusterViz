"""CATRED tile polygons are matched to catred_fileinfo.csv rows by MER tile ID.

The old polygon pickle (catred_polygons_by_tileid.pkl) is keyed by the CSV row number
(uid). A CSV written in another row order (e.g. by scripts/make_fileinfo_csv.py) then
gave every tile another tile's polygon, so no tile matched the zoom box and cluster
members were not plotted.
"""

import os
import pickle
import tempfile
import unittest

import pandas as pd
from shapely.geometry import Polygon

from cluster_visualization.src.data.loader import DataLoader

LEGACY_PKL = "catred_polygons_by_tileid.pkl"
NEW_PKL = "catred_polygons_by_mertileid.pkl"

# tile ID -> (RA, Dec) centre; each tile is a 0.5 deg square around it
TILES = {102018211: (10.0, -40.0), 102018212: (50.0, -30.0), 102018213: (90.0, -20.0)}


def square(ra, dec, half=0.25):
    return Polygon([(ra - half, dec - half), (ra + half, dec - half),
                    (ra + half, dec + half), (ra - half, dec + half)])


def tile_xml(path, tile):
    ra, dec = TILES[tile]
    vertices = "".join(
        f"<Vertex><C1>{x}</C1><C2>{y}</C2></Vertex>"
        for x, y in list(square(ra, dec).exterior.coords)[:-1]
    )
    with open(path, "w") as f:
        f.write(
            '<?xml version="1.0"?>\n'
            '<p:DpdLE3clFullInputCat xmlns:p="http://euclid.esa.org/schema/dpd/le3/cl">'
            f"<Data><TileIndex>{tile}</TileIndex>"
            f"<SpatialCoverage><Polygon>{vertices}</Polygon></SpatialCoverage></Data>"
            "</p:DpdLE3clFullInputCat>"
        )


class TestCatredPolygonsByTile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.catred_dir = os.path.join(self.root, "DpdLE3clFullInputCat")
        os.makedirs(self.catred_dir)
        self.xml = {}
        for tile in TILES:
            path = os.path.join(self.catred_dir, f"catred-{tile}.xml")
            tile_xml(path, tile)
            self.xml[tile] = path
        self.csv = os.path.join(self.root, "catred_fileinfo.csv")
        self.paths = {
            "catred_fileinfo_csv": self.csv,
            "catred_polygon_pkl": os.path.join(self.root, NEW_PKL),
        }
        self.loader = DataLoader(None, use_disk_cache=False)

    def tearDown(self):
        self.tmp.cleanup()

    def write_csv(self, tile_order, centres=True):
        rows = []
        for tile in tile_order:
            row = {"mertileid": tile}
            if centres:
                row["ra_center"], row["dec_center"] = TILES[tile]
            row.update(dataset_release="TR1_v3", xml_file=self.xml[tile],
                       fits_file=self.xml[tile].replace(".xml", ".fits"))
            rows.append(row)
        df = pd.DataFrame(rows)
        df.index.name = "uid"
        df.to_csv(self.csv)

    def write_legacy_pickle(self, tile_order):
        """{uid: polygon} for the CSV that had rows in ``tile_order``."""
        with open(os.path.join(self.root, LEGACY_PKL), "wb") as f:
            pickle.dump({uid: square(*TILES[t]) for uid, t in enumerate(tile_order)}, f)

    def assert_own_polygons(self, df):
        for _, row in df.iterrows():
            ra, dec = TILES[int(row["mertileid"])]
            c = row["polygon"].centroid
            self.assertAlmostEqual(c.x, ra, places=6, msg=f"tile {row['mertileid']}")
            self.assertAlmostEqual(c.y, dec, places=6, msg=f"tile {row['mertileid']}")

    def test_legacy_pickle_from_another_row_order(self):
        """CSV rewritten in a new order, legacy pickle from the old order."""
        old_order = [102018211, 102018212, 102018213]
        self.write_legacy_pickle(old_order)
        self.write_csv(list(reversed(old_order)))
        df = self.loader._load_catred_info(self.paths)
        self.assertEqual(len(df), 3)
        self.assert_own_polygons(df)

    def test_reordered_csv_with_legacy_pickle_as_configured(self):
        """The reported bug: config pointing at the {uid: polygon} pickle, CSV rewritten."""
        old_order = [102018211, 102018212, 102018213]
        self.write_legacy_pickle(old_order)
        self.write_csv([102018212, 102018213, 102018211])
        self.paths["catred_polygon_pkl"] = os.path.join(self.root, LEGACY_PKL)
        df = self.loader._load_catred_info(self.paths)
        self.assert_own_polygons(df)

    def test_legacy_pickle_without_centres_is_not_trusted(self):
        """Without ra/dec centres the uid join cannot be checked: polygons come from the XMLs."""
        old_order = [102018211, 102018212, 102018213]
        self.write_legacy_pickle(old_order)
        self.write_csv([102018213, 102018211, 102018212], centres=False)
        df = self.loader._load_catred_info(self.paths)
        self.assert_own_polygons(df)

    def test_aligned_legacy_pickle_is_converted_without_reading_xml(self):
        order = [102018211, 102018212, 102018213]
        self.write_legacy_pickle(order)
        self.write_csv(order)
        for path in self.xml.values():
            os.remove(path)  # conversion must not need the XMLs
        df = self.loader._load_catred_info(self.paths)
        self.assert_own_polygons(df)
        with open(self.paths["catred_polygon_pkl"], "rb") as f:
            saved = pickle.load(f)
        self.assertEqual(sorted(saved), sorted(TILES))

    def test_pickle_by_tile_survives_csv_reorder(self):
        self.write_csv([102018211, 102018212, 102018213], centres=False)
        self.loader._load_catred_info(self.paths)  # writes the tile-keyed pickle
        self.write_csv([102018212, 102018213, 102018211], centres=False)
        for path in self.xml.values():
            os.remove(path)  # second load must come from the pickle
        df = self.loader._load_catred_info(self.paths)
        self.assert_own_polygons(df)

    def test_legacy_pickle_is_left_untouched(self):
        """Older app versions still read the legacy file."""
        order = [102018211, 102018212, 102018213]
        self.write_legacy_pickle(order)
        legacy = os.path.join(self.root, LEGACY_PKL)
        before = open(legacy, "rb").read()
        self.write_csv(list(reversed(order)))
        self.loader._load_catred_info(self.paths)
        self.assertEqual(open(legacy, "rb").read(), before)


if __name__ == "__main__":
    unittest.main()
