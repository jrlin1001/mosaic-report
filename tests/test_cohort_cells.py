"""Synthetic cell-to-report integration checks."""
import base64
import csv
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
import pandas as pd

from cohort_cells import from_cells
from workspace import BASE, Section, Workspace


class ReportCells(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        src = BASE / "demo" / "immune"
        self.cells = []
        with (src / "manifest.csv").open() as f:
            for m in csv.DictReader(f):
                df = pd.read_csv(src / m["path"])
                df["CD3epCD8ap"] = df.CD3ep * df.CD8ap
                df["ROI"] = np.where(df.Region.eq(1), 5, 0)
                df["Phenotype"] = np.where(df.CD3ep.eq(1), "T", "Other")
                df["QC_Pass"] = 1
                df["Marker"] = 2.5
                self.cells.append(Section(df, m))
        self.cfg = dict(markers=["CD3ep", "CD3epCD8ap", "Marker"], roi="ROI",
                        lda=True, lda_markers=["CD3ep", "SMAp", "CD8ap"], topics=3, window=100,
                        ifm=True, graph=True, phenotype="Phenotype", distance=40, permutations=9)

    def test_gate_names_with_internal_p_and_joint_calls(self):
        s = self.cells[0]
        singles = ["Trop2p", "EpCAMp", "pERKp", "pS6p", "Hsp70p"]
        for name in singles:
            s.df[name] = s.df.CD3ep
        s.df["Trop2pEpCAMp"] = s.df.Trop2p * s.df.EpCAMp
        data = from_cells([s], dict(markers=singles+["Trop2pEpCAMp"]), self.folder)
        self.assertEqual(set(data["rows"][0]["values"]),
                         {"gate:" + n for n in singles} | {"double:Trop2pEpCAMp"})
        w = Workspace(self.folder)
        w.sections[s.meta["id"]] = s
        info = w.dispatch(dict(action="cohort_inspect", kind="cells"))
        self.assertIn("Trop2pEpCAMp", info["joint_gates"])
        self.assertFalse(set(singles).intersection(info["joint_gates"]))

    def test_whole_and_roi_audits_no_mutation(self):
        original = self.cells[0].df.copy()
        result = from_cells(self.cells, self.cfg, self.folder)
        json.dumps(result, allow_nan=False)
        self.assertEqual(len(result["rows"]), 18)
        w, a, b = result["rows"][:3]
        self.assertEqual([s["scope"] for s in (w, a, b)], ["Whole", "InsideROI", "OutsideROI"])
        self.assertEqual(w["n"], a["n"] + b["n"])
        self.assertEqual(w["values"]["gate:CD3ep"], .1)
        self.assertEqual(w["values"]["double:CD3epCD8ap"], .1)
        self.assertEqual(w["values"]["mean:Marker"], 2.5)
        self.assertEqual(w["numerators"]["gate:CD3ep"], 2)
        self.assertEqual(w["denominators"]["gate:CD3ep"], 20)
        self.assertAlmostEqual(sum(v for k, v in w["values"].items() if k.startswith("topic:")), 1)
        np.testing.assert_allclose(np.sum(result["weights"]["matrix"], axis=0), 1)
        self.assertIn("graph:Other|T", w["values"])
        t = w["graph_tests"]["graph:Other|T"]
        self.assertAlmostEqual(w["values"]["graph:Other|T"], t["observed"] / t["expected"])
        self.assertLessEqual(t["p"], t["q"])
        for name in ("ifm:IFM1", "ifm:IFM2"):
            self.assertEqual([r["values"][name] for r in result["rows"][::3]], [0,1,2,2,3,4])
            self.assertEqual(len(w["ifm_components"][name]), 4)
            self.assertNotIn(name, a["values"])
        pd.testing.assert_frame_equal(original, self.cells[0].df)
        self.assertEqual({p.name for p in self.folder.rglob('*') if p.is_file()},
                         {"fitted.npz", "topic_weights.csv", "reference.json"})

    def test_frozen_replay_and_mismatch(self):
        opts = dict(self.cfg, graph=False)
        result = from_cells(self.cells, opts, self.folder)
        root = self.folder / "model"
        opts.update(ifm_config=dict(method="frozen", reference=json.loads((root/"reference.json").read_text())),
                    lda_model=base64.b64encode((root/"fitted.npz").read_bytes()).decode())
        self.cells[0].meta["role"] = "apply"
        follow = from_cells(self.cells[:1], opts, self.folder / 'again')
        self.assertEqual(result["rows"][:3], follow["rows"])
        self.assertEqual(result["weights"], follow["weights"])
        with self.assertRaisesRegex(ValueError, "frozen LDA"):
            from_cells(self.cells, dict(opts, topics=4), self.folder / 'bad')

    def test_missing_region_or_call_does_not_remove_whole_tissue(self):
        self.cells[0].df.drop(columns=["ROI", "SMAp"], inplace=True)
        self.cells[1].df["Region"] = 1
        self.cells[1].df.loc[0, "QC_Pass"] = 0
        r = from_cells(self.cells, dict(self.cfg, graph=False, qc=True), self.folder)
        self.assertEqual(len(r["rows"]), 16)
        self.assertEqual(r["rows"][0]["scope"], "Whole")
        self.assertIn("ifm:IFM1", r["rows"][0]["values"])
        self.assertNotIn("ifm:IFM2", r["rows"][0]["values"])
        self.assertNotIn("ifm:IFM1", r["rows"][1]["values"])
        self.assertEqual(r["rows"][1]["n"], 19)
        self.assertIn("ROI", str(r["warnings"]))
        self.assertTrue(r["exclusions"])

    def test_specimens_pool_sections_once(self):
        s = self.cells[0]
        extra = Section(s.df.iloc[:1], dict(s.meta, section="2"))
        result = from_cells([*self.cells, extra], dict(ifm=True), self.folder)
        self.assertEqual(sum("ifm:IFM1" in row["values"] for row in result["rows"]), 6)
        self.assertEqual(result["rows"][0]["denominators"]["ifm:IFM1"], 21)
        self.assertEqual(result["rows"][0]["ifm_components"]["ifm:IFM1"][0]["denominator"], 11)

    def test_ifm_invalid_call_and_outside_only_border(self):
        self.cells[0].df.loc[0, "CD8ap"] = 2
        self.cells[1].spatial_cols.add("Region")
        r = from_cells(self.cells, dict(ifm=True, markers=["SMAp"]), self.folder)
        self.assertNotIn("ifm:IFM1", r["rows"][0]["values"])
        self.assertIn("ifm:IFM2", r["rows"][0]["values"])
        self.assertNotIn("ifm:IFM2", r["rows"][1]["values"])
        self.assertIn("ifm:IFM1", r["rows"][2]["values"])

    def test_privacy_and_missing_linkage(self):
        section = self.cells[0]
        section.df["Phenotype"] = "Unreviewed name"
        section.df["patient_id"] = 42
        result = from_cells([section], dict(graph=True, distance=40, permutations=9), self.folder)
        self.assertNotIn("Unreviewed name", str(result))
        self.assertIn("graph:Class 1|Class 1", result["rows"][0]["values"])
        for field in ["CellID", "patient_id", "Xt", "barcode", "X_centroid"]:
            with self.assertRaises(ValueError):
                from_cells([section], dict(markers=[field]), self.folder)
        section.meta["patient"] = ""
        with self.assertRaisesRegex(ValueError, "patient"):
            from_cells([section], dict(markers=["CD3ep"]), self.folder)

    def test_copies_are_descriptive_only(self):
        w = Workspace(self.folder)
        w.load(dict(copies=3))
        r = from_cells(w.sections, dict(markers=["CD45p","CD45pECADp"]), self.folder)
        self.assertTrue(r["demo"])
        self.assertEqual(len({v["patient"] for v in r["rows"]}), 3)
        self.assertTrue(all(v["numerators"]["double:CD45pECADp"] == 510 for v in r["rows"]))
