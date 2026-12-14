"""scripts/make_fileinfo_csv.py: file-info CSV for any product type, on synthetic XMLs."""

import contextlib
import importlib.util
import io
import os
import tempfile
import unittest
from pathlib import Path

import pandas as pd

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "make_fileinfo_csv.py"
_spec = importlib.util.spec_from_file_location("make_fileinfo_csv", SCRIPT)
mf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mf)

NS = "http://euclid.esa.org/schema/dpd/test"


def _header(product, release="TR1_v1", created="2026-03-13T12:24:23.384000Z"):
    return (
        f"<Header><ProductType>{product}</ProductType><DataSetRelease>{release}</DataSetRelease>"
        f"<Purpose>ON_THE_FLY</Purpose><ManualValidationStatus>UNKNOWN</ManualValidationStatus>"
        f"<CreationDate>{created}</CreationDate></Header>"
    )


def catred_xml(tile, fits, **kw):
    return (
        f'<p:DpdLE3clFullInputCat xmlns:p="{NS}">{_header("DpdLE3clFullInputCat", **kw)}'
        f"<Data><TileIndex>{tile}</TileIndex><Catalog><DataContainer filestatus='PROPOSED'>"
        f"<FileName>{fits}</FileName></DataContainer></Catalog></Data></p:DpdLE3clFullInputCat>"
    )


def effcov_xml(tile, fits, **kw):
    return (
        f'<p:DpdHealpixEffectiveCoverageVMPZ xmlns:p="{NS}">'
        f'{_header("DpdHealpixEffectiveCoverageVMPZ", **kw)}'
        f"<Data><EffectiveCoverageMaskHealpix><DataContainer><FileName>{fits}</FileName>"
        f"</DataContainer></EffectiveCoverageMaskHealpix><EffectiveCoverageMaskHealpixParams>"
        f"<PatchTileList><TileIndexList>{tile}</TileIndexList></PatchTileList>"
        f"</EffectiveCoverageMaskHealpixParams></Data></p:DpdHealpixEffectiveCoverageVMPZ>"
    )


def infomap_xml(tile, fits, map_type, **kw):
    return (
        f'<p:DpdHealpixInfoMapVMPZ xmlns:p="{NS}">{_header("DpdHealpixInfoMapVMPZ", **kw)}'
        f"<Data><InfoMapHealpix><DataContainer><FileName>{fits}</FileName></DataContainer>"
        f"</InfoMapHealpix><SpatialCoverage/><InfoMapHealpixParams><PatchTileList>"
        f"<TileIndexList>{tile}</TileIndexList></PatchTileList><NsideWork>1024</NsideWork>"
        f"<InformationMapType>{map_type}</InformationMapType></InfoMapHealpixParams></Data>"
        f"</p:DpdHealpixInfoMapVMPZ>"
    )


def mertile_xml(ra, dec):
    return (f'<p:DpdMerTile xmlns:p="{NS}"><Data><RaCen>{ra}</RaCen><DecCen>{dec}</DecCen>'
            f"</Data></p:DpdMerTile>")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def run(argv):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        code = mf.main(argv)
    return code, err.getvalue()


class MakeFileinfoCsvTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    # ---------------------------------------------------------------- InfoMaps
    def _infomaps(self):
        d = self.root / "DpdHealpixInfoMapVMPZ_GalaxyNumberDensity"
        _write(d / "TR1_v1" / "a-galaxynumberdensity-healpix-0.xml",
               infomap_xml(102000001, "DENS-102000001.fits", "GalaxyNumberDensity"))
        _write(d / "TR1_v1" / "b-galaxynumberdensity-healpix-1.xml",
               infomap_xml(102000002, "DENS-102000002.fits", "GalaxyNumberDensity"))
        # Same tile and release, newer: replaces a
        _write(d / "TR1_v1" / "c-galaxynumberdensity-healpix-0.xml",
               infomap_xml(102000001, "DENS-102000001-new.fits", "GalaxyNumberDensity",
                           created="2026-03-13T13:00:00.000000Z"))
        # Another map type and an unrelated XML in the same tree: skipped
        _write(d / "DR1_R1" / "x-galaxyrelphzseventyrms-healpix-0.xml",
               infomap_xml(102000003, "RMS.fits", "GalaxyRelPhZSeventyRms", release="DR1_R1"))
        _write(d / "DR1_R1" / "other.xml", "<Something><Data/></Something>")
        _write(d / "notes.txt", "not xml")
        return d

    def test_infomap_default_name_subtype_and_columns(self):
        d = self._infomaps()
        code, log = run(["--product_dir", str(d)])
        self.assertEqual(code, 0, log)
        out = d / "infomap_galdens_fileinfo.csv"
        df = pd.read_csv(out)
        self.assertEqual(list(df.columns), [
            "uid", "mertileid", "dataset_release", "creation_date", "xml_file", "fits_file",
            "manual_validation_status", "remarks", "purpose", "product_type", "nside_work",
            "information_map_type",
        ])
        self.assertEqual(sorted(df["mertileid"]), [102000001, 102000002])
        self.assertTrue(set(df["information_map_type"]) == {"GalaxyNumberDensity"})
        newest = df[df["mertileid"] == 102000001].iloc[0]
        self.assertEqual(newest["fits_file"], str(d / "TR1_v1" / "DENS-102000001-new.fits"))
        self.assertEqual(newest["creation_date"], "2026-03-13")
        self.assertEqual(newest["dataset_release"], "TR1_v1")
        self.assertEqual(int(newest["nside_work"]), 1024)
        self.assertIn("matched: 3", log)
        self.assertIn("other product/type: 2", log)

        dups = pd.read_csv(d / "infomap_galdens_fileinfo_with_duplicates.csv")
        self.assertEqual(len(dups), 3)
        self.assertEqual(int((dups["remarks"] == "duplicate").sum()), 2)

    def test_progress_by_subdir(self):
        d = self._infomaps()
        groups = mf.list_xml_by_subdir(str(d))
        self.assertEqual([g for g, _ in groups], ["DR1_R1", "TR1_v1"])
        self.assertEqual([len(p) for _, p in groups], [2, 3])

        code, log = run(["--product_dir", str(d)])
        self.assertEqual(code, 0, log)
        self.assertIn("TR1_v1: 3 XML, 3 matched, 0 other, 0 skipped", log)
        self.assertIn("DR1_R1: 2 XML, 0 matched, 2 other, 0 skipped", log)

        code, log = run(["--product_dir", str(d), "--overwrite", "--no_progress"])
        self.assertEqual(code, 0, log)
        self.assertNotIn("TR1_v1: 3 XML", log)
        self.assertIn("matched: 3", log)  # the final summary stays

    def test_other_infomap_type_by_product_type(self):
        d = self._infomaps()
        out = self.root / "out" / "rms.csv"
        code, log = run(["--product_dir", str(d), "--csv_file_path", str(out),
                         "--product_type", "DpdHealpixInfoMapVMPZ_GalaxyRelPhZSeventyRms"])
        self.assertEqual(code, 0, log)
        df = pd.read_csv(out)
        self.assertEqual(list(df["mertileid"]), [102000003])
        self.assertFalse((self.root / "out" / "rms_with_duplicates.csv").exists())

    def test_existing_csv_needs_overwrite(self):
        d = self._infomaps()
        (d / "infomap_galdens_fileinfo.csv").write_text("keep me")
        code, log = run(["--product_dir", str(d)])
        self.assertEqual(code, 2)
        self.assertIn("--overwrite", log)
        self.assertEqual((d / "infomap_galdens_fileinfo.csv").read_text(), "keep me")
        code, log = run(["--product_dir", str(d), "--overwrite"])
        self.assertEqual(code, 0, log)

    # ---------------------------------------------------------------- CATRED / effcov
    def test_catred_with_tile_centres(self):
        d = self.root / "DpdLE3clFullInputCat"
        _write(d / "cat-0.xml", catred_xml(102000010, "CAT-10.fits"))
        _write(d / "DR1" / "cat-1.xml", catred_xml(102000011, "CAT-11.fits", release="DR1"))
        tiles = self.root / "DpdMerTile"
        _write(tiles / "EUC_MER_TILE-102000010_def.xml", mertile_xml(52.5, -28.1))
        code, log = run(["--product_dir", str(d), "--add_mertile_radec_center",
                         "--mertile_definition_dir_path", str(tiles)])
        self.assertEqual(code, 0, log)
        df = pd.read_csv(d / "catred_fileinfo.csv")
        self.assertEqual(list(df.columns[:4]), ["uid", "mertileid", "ra_center", "dec_center"])
        row = df[df["mertileid"] == 102000010].iloc[0]
        self.assertAlmostEqual(row["ra_center"], 52.5)
        self.assertAlmostEqual(row["dec_center"], -28.1)
        self.assertTrue(pd.isna(df[df["mertileid"] == 102000011].iloc[0]["ra_center"]))
        self.assertIn("Missing MER tile definitions (1): [102000011]", log)
        self.assertNotIn("information_map_type", df.columns)  # no InfoMap fields in CATRED
        self.assertEqual(df[df["mertileid"] == 102000011].iloc[0]["fits_file"],
                         str(d / "DR1" / "CAT-11.fits"))

    def test_effcov_tile_index_list(self):
        d = self.root / "DpdHealpixEffectiveCoverageVMPZ"
        _write(d / "DR1_R2" / "e.xml", effcov_xml(102000020, "EFF.fits"))
        code, log = run(["--product_dir", str(d)])
        self.assertEqual(code, 0, log)
        df = pd.read_csv(d / "effcovmask_fileinfo.csv")
        self.assertEqual(list(df["mertileid"]), [102000020])
        self.assertEqual(df.iloc[0]["product_type"], "DpdHealpixEffectiveCoverageVMPZ")

    # ---------------------------------------------------------------- helpers / errors
    def test_helpers(self):
        self.assertEqual(mf.parse_product_type("DpdHealpixInfoMapVMPZ_GalaxyNumberDensity"),
                         ("DpdHealpixInfoMapVMPZ", "GalaxyNumberDensity"))
        self.assertEqual(mf.parse_product_type("DpdLE3clFullInputCat"),
                         ("DpdLE3clFullInputCat", None))
        self.assertEqual(mf.default_csv_name("DpdHealpixInfoMapVMPZ_GalaxyRelPhZSeventyRms"),
                         "infomap_galrelphz_fileinfo.csv")
        self.assertEqual(mf.default_csv_name("DpdFoo"), "DpdFoo_fileinfo.csv")

    def test_multi_tile_list_gives_one_row_per_tile(self):
        path = self.root / "m.xml"
        _write(path, effcov_xml("102000030 102000031", "M.fits"))
        rows = mf.extract_fileinfo(str(path))
        self.assertEqual([r["mertileid"] for r in rows], [102000030, 102000031])

    def test_mertile_dir_required_with_flag(self):
        d = self._infomaps()
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            mf.parse_args(["--product_dir", str(d), "--add_mertile_radec_center"])

    def test_nothing_matched_is_an_error(self):
        d = self.root / "DpdNothing"
        _write(d / "a.xml", catred_xml(1, "x.fits"))
        code, log = run(["--product_dir", str(d)])
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(d / "DpdNothing_fileinfo.csv"))


if __name__ == "__main__":
    unittest.main()
