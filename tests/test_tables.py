"""Mosaic table interchange and Exemplar-001 checks. No network or image files."""
import io
import json
import math
from pathlib import Path
import unittest

import numpy as np
import pandas as pd
from openpyxl import Workbook

from tables import apply_gates, gate_table, join_table, qc, read_table, roi_membership

DEMO = Path(__file__).resolve().parents[1] / "demo"


class Tables(unittest.TestCase):
    def test_read_measurements(self):
        raw = ('\ufeffObjectNumber\tslideName\tM-1\tclass\n'
               '12\t001\t0.1\tregulatory T cell\n'
               '4\t001\t\tB\n').encode()
        data = read_table(raw, "cells.tsv")
        self.assertEqual(data.CellID.tolist(), [12, 4])
        self.assertEqual(data["slideName"].tolist(), ["001", "001"])
        self.assertEqual(data["M-1"].iloc[0], 0.1)
        self.assertTrue(pd.isna(data["M-1"].iloc[1]))
        self.assertEqual(read_table(b"foo,B\n2,0\n", "s.csv", "foo").CellID.iloc[0], 2)

    def test_table_validation(self):
        for raw in [b"CellID,X\n1\n", b"CellID,X,X\n1,2,3\n", b"CellID\n1\n01\n",
                    b"CellID\n0\n", b"CellID\n4294967296\n", b"CellID\n3.5\n",
                    b"CellID,X\n,2\n", b"CellID,X\n", b"Sample,Size\nx,1\n"]:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                read_table(raw, "bad.csv")

    def test_safe_join(self):
        base = pd.DataFrame({"CellID": [3, 1, 2], "N": [6, 7, 8]}, index=[19, 3, 5])
        extra = pd.DataFrame({"CellID": [2, 3, 9], "UMAP1": [-4, 2, 6]})
        merged, stats = join_table(base, extra)
        self.assertEqual(stats, {"matched": 2, "missing": 1, "extra": 1, "columns": ["UMAP1"]})
        pd.testing.assert_frame_equal(base, merged[list(base)])
        np.testing.assert_allclose(merged.UMAP1, [2, np.nan, -4])
        self.assertNotIn("UMAP1", base)
        for invalid in [extra.rename(columns={"UMAP1":"N"}), extra.assign(CellID=[2, 2, 3]),
                        extra.assign(slideName=["B"] * 3)]:
            with self.assertRaises(ValueError):
                join_table(base.assign(slideName="A"), invalid)

    def test_gates_and_missing_pairs(self):
        df = pd.DataFrame({"A": [0, 1, 2, np.nan, 0], "B": [2, 1, 2, 0, np.nan]})
        spec = {"version": 1, "gates": [{"pair":["A", "B"]}, {"marker":"B", "threshold":0, "scale":"cycif"},
                                        {"marker":"A","threshold":1, "scale":"ln"}]}
        result = apply_gates(df, spec)
        self.assertEqual(list(result), ["ApBp", "Bp", "Ap"])
        np.testing.assert_allclose(result.ApBp, [0, 0, 1, np.nan, np.nan])
        np.testing.assert_allclose(result.Ap, [0, 1, 1, np.nan, 0])
        np.testing.assert_allclose(result.Bp, [1, 0, 1, 0, np.nan])
        self.assertEqual(list(df), ["A", "B"])
        for scale in ("raw", "log10", "ln", "asinh"):
            called = apply_gates(df, [dict(marker="A", threshold=1, scale=scale, op=">")])
            np.testing.assert_allclose(called.Ap, [0, 0, 1, np.nan, 0])

    def test_protect_inputs(self):
        df = pd.DataFrame({"A": [1, 2], "Ap": [0, 0], "B": [3, 4]})
        rule = dict(marker="A", threshold=1)
        for spec in [[rule], [{"pair":["A", "B"]}], [dict(rule, replace=True, op=">=", scale="cycif")],
                     [dict(rule, replace=True, threshold=np.nan)], [dict(rule, replace=True, op="<")],
                     [dict(rule, replace=True)] * 2, {"version":2, "gates":[]}]:
            with self.assertRaises(ValueError):
                apply_gates(df, spec)
        self.assertEqual(apply_gates(df, [dict(rule, replace=True)]).Ap.sum(), 2)
        self.assertEqual(df.Ap.sum(), 0)
        with self.assertRaises(ValueError):
            apply_gates(df.assign(Ap=[2, 3]), [dict(rule, replace=True)])

    def test_gate_table_units(self):
        raw = b"slideName,A,B\n001,0,\n002,NaN,0\n"
        cells = pd.DataFrame({"A": [1, 2], "B":[0, 1]})
        cycif = gate_table(raw, "gates.csv", "cycif")
        self.assertEqual(list(cycif), ["001", "002"])
        self.assertEqual(apply_gates(cells, cycif["001"]).Ap.tolist(), [0, 1])
        self.assertEqual(apply_gates(cells, gate_table(raw, "gates.csv", "ln")["001"]).Ap.tolist(), [1, 1])
        self.assertEqual(gate_table(f"slideName,A\ns,{math.log(1500)}".encode(), "g.csv", "ln")
                         ["s"]["gates"][0]["threshold"], 1500)
        with self.assertRaises(ValueError):
            gate_table(raw, "gates.csv", "raw")
        with self.assertRaises(ValueError):
            gate_table(b"slideName,A\ns,1\ns,2\n", "g.csv", "raw")

    def test_gate_workbook(self):
        book = Workbook()
        sheet = book.create_sheet("Gating")
        sheet.append(["slideName","A","B"])
        sheet.append(["002",1,None])
        out = io.BytesIO()
        book.save(out)
        gates = gate_table(out.getvalue(), "gates.xlsx", "raw")
        self.assertEqual(gates["002"]["gates"], [dict(marker="A", threshold=1)])
        sheet["C2"] = "=1+2"
        out = io.BytesIO()
        book.save(out)
        with self.assertRaises(ValueError):
            gate_table(out.getvalue(), "gates.xlsx", "raw")

    def test_qc_priority_log_and_inclusive_thresholds(self):
        cells = pd.DataFrame({"Area": [1, 2, 0, 3, np.nan], "DNA":[1, math.e, np.nan, -1, 100]})
        flags = qc(cells, {"area":dict(column="Area", lo=1, hi=2), "dna":dict(column="DNA", lo=0, hi=1)})
        self.assertEqual(flags.QC_Status.tolist(), ["Pass","Pass","Review","Fail","Fail"])
        self.assertEqual(flags.QC_Pass.tolist(), [1,1,0,0,0])
        self.assertTrue(flags.QC_ROI.isna().all())
        self.assertTrue(flags.QC_Cycle.isna().all())
        for text in ("Area high", "DNA negative"):
            self.assertIn(text, flags.QC_Reason[3])

    def test_qupath_offset_holes_and_multiregion(self):
        df = pd.DataFrame({"Xt": [0,1,2,3,4,5,8,np.nan], "Yt":[2]*8})
        outside = [[0,0],[4,0],[4,4],[0,4],[0,0]]
        hole = [[1,1],[3,1],[3,3],[1,3],[1,1]]
        island = [[8,1],[9,1],[9,3],[8,3],[8,1]]
        region = {"type":"Feature","properties":{"classification":{"name":"Ring"}, "qcRole":"include"},
                  "geometry":{"type":"MultiPolygon","coordinates":[[outside,hole],[island]]}}
        annot = {"type":"Feature","properties":{"name":"Exclusion","objectType":"detection"},
                 "geometry":{"type":"Polygon","coordinates":[outside]}}
        data = json.dumps([region, annot]).encode()
        result = roi_membership(df, {}, data, "a.geojson")
        self.assertEqual(result.attrs["roles"], {"ROI_Ring":"include"})
        np.testing.assert_allclose(result.ROI_Ring, [1,0,0,1,0,0,1,np.nan])
        native = roi_membership(df, {"units":"um"}, data, "a.geojson")
        np.testing.assert_allclose(native.ROI_Ring, [1,0,0,0,1,0,1,np.nan])
        flags = qc(result, {"roi":{"include":["ROI_Ring"]}})
        self.assertEqual(flags.QC_Status.iloc[-1], "Review")


class Exemplar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = DEMO / "Exemplar-001.csv"
        cls.df = read_table(path.read_bytes(), path.name)

    def test_reference_calls(self):
        spec = json.loads((DEMO / "Exemplar-001.gates.json").read_text())
        df = self.df
        self.assertEqual(len(df), 10991)
        derived = apply_gates(df.drop(columns=["CD45p","ECADp"]), spec)
        self.assertEqual(derived.sum().tolist(), [2198,5907,510])
        np.testing.assert_equal(df.CD45p.values, derived.CD45p.values)
        np.testing.assert_equal(df.ECADp.values, derived.ECADp.values)
        pair_only = apply_gates(df, [{"pair":["CD45","ECAD"]}])
        pd.testing.assert_series_equal(derived.CD45pECADp, pair_only.CD45pECADp)

    def test_reference_cycles(self):
        result = qc(self.df, {"cycle":{"reference":"DNA_6","targets":["DNA_7","DNA_8"]}})
        self.assertEqual(result.QC_Status.value_counts().to_dict(), {"Pass":10795,"Fail":181,"Review":15})
        self.assertEqual(result.attrs["limits"]["cycle"], {"lo":-0.1696, "hi":0.1696})

    def test_full_resolution_regions(self):
        masks = []
        for ext in ["geojson","csv"]:
            path = DEMO / f"Exemplar-001-rois.{ext}"
            rois = roi_membership(self.df, {"x":"X_centroid","y":"Y_centroid"}, path.read_bytes(), path.name)
            masks.append(rois)
            self.assertEqual(rois.sum().tolist(), [406,221,451,513])
            self.assertEqual(rois.any(axis=1).sum(), 1492)
            self.assertEqual((rois.iloc[:,0] & rois.iloc[:,2]).sum(), 99)
            self.assertEqual(set(rois.attrs["roles"].values()), {"annotation"})
            flags = qc(rois, {"roi":{"include":[rois.columns[0]],"exclude":[rois.columns[2]]}})
            self.assertEqual(flags.QC_Pass.sum(), 307)
        pd.testing.assert_frame_equal(*masks)


if __name__ == "__main__":
    unittest.main()
