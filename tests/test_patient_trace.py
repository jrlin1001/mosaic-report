"""Check traces against completed report exports, without rendering figures."""
import base64
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd

from patient_trace import trace
from workspace import BASE, Section, Workspace


def _render(report, folder, figures):
    (folder / "report.pdf").write_bytes(b"test")
    return []


class PatientTrace(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ws = Workspace(Path(temp.name))

    def report(self, settings, rows=None, kind="cells"):
        if rows:
            text = "slideName,patient_id,cohort,timepoint,source,GroupCount,mean_CD8ap\n"
            text += "\n".join(f"PrivateSlide{i},{row}" for i, row in enumerate(rows))
            files = [dict(name="Whole.csv", data=base64.b64encode(text.encode()).decode())]
            study = self.ws.dispatch(dict(action="cohort_inspect", kind="summary", files=files))
        else:
            study = self.ws.dispatch(dict(action="cohort_inspect", kind=kind))
        with patch("cohort_pdf.render", side_effect=_render):
            run = self.ws.dispatch(dict(action="cohort_run", token=study["token"], settings=settings))
        self.run_id = run["id"]
        return self.ws.files[run["settings"]["download"]].parent

    def test_qc_roi_and_repeated_patient(self):
        cells = pd.read_csv(BASE / "demo" / "Single-cell-study.csv")
        cells["CD8ap"] = (cells.CD8a >= 500).astype(int)
        for slide, frame in cells.groupby("slideName"):
            row = frame.iloc[0]
            self.ws.sections[slide] = Section(frame, dict(slideName=slide, patient=row.patient_id,
                sample=row["sample"], cohort=row.cohort, units="um"))
        folder = self.report(dict(a="A", b="B", markers=["CD8a", "CD8ap"], qc=True, roi="ROI"))
        out = trace(folder, {})
        self.assertEqual((out["index"], out["units"], out["total"]), (1, "percent", 8))
        self.assertEqual(out["choices"][1], dict(set="All", scope="Whole", feature="gate:CD8ap"))
        self.assertAlmostEqual(out["result"]["effect"], -9.2077422239269)
        self.assertAlmostEqual(out["result"]["ratio"], 0.6654483831135188)
        self.assertEqual(sum(p["cells"] for p in out["patients"]), 2257)
        repeated, = [p for p in out["patients"] if p["sections"] == 2]
        self.assertAlmostEqual(repeated["value"], 21.3301043219076)
        self.assertEqual(sum(s["numerator"] for s in repeated["parts"]), 123)
        for s in repeated["parts"]:
            self.assertAlmostEqual(s["value"], 100 * s["numerator"] / s["denominator"])
        raw = trace(folder, {"index": 0})
        self.assertEqual(raw["units"], "mean")
        self.assertAlmostEqual(raw["groups"][0]["mean"], 273.9876664678776)
        self.assertIsNone(raw["patients"][0]["parts"][0]["numerator"])
        roi = trace(folder, {"index": 3})
        self.assertEqual(roi["result"]["scope"], "InsideROI")
        self.assertEqual(sum(p["cells"] for p in roi["patients"]), 1082)

    def test_summary_filter_and_source_sets(self):
        rows = ["PrivateA,A,,Left,100,0", "PrivateA,A,,Right,300,0.4", "PrivateA,A,,Right,9,0.8",
                "PrivateB,B,,Left,100,0.9", "PrivateC,B,,Right,100,0.6"]
        folder = self.report(dict(a="A", b="B", repeat="weighted", min_cells=10, sensitivity=True,
                                  primary="Source 1"), rows)
        out = trace(folder, {"folder": "../", "min_cells": 1})
        self.assertEqual((out["level"], out["index"], out["repeat"]), ("summary", 1, "weighted"))
        self.assertNotIn("Private", json.dumps(out, allow_nan=False))
        patient = out["patients"][0]
        self.assertEqual((patient["value"], patient["cells"], patient["sections"]), (30, 400, 2))
        self.assertIsNone(patient["parts"][0]["numerator"])
        source = trace(folder, {"index": 0})
        self.assertEqual((source["total"], source["patients"][0]["cells"]), (2, 100))
        self.assertEqual(source["patients"][0]["value"], 0)

    def test_paired_interleaved_and_incomplete_visits(self):
        rows = ["P1,A,V1,X,100,.25", "P2,A,V1,X,100,.5", "P3,A,V1,X,100,.9",
                "P2,A,V2,X,100,.4", "P1,A,V2,X,100,.15", "P3,A,V2,X,3,.1"]
        folder = self.report(dict(mode="paired", a="Visit 2", b="Visit 1", min_cells=5), rows)
        out = trace(folder, {})
        self.assertEqual(out["total"], 4)
        self.assertEqual(out["groups"][1]["omitted"], 1)
        for i in (0, 2):
            a, b = out["patients"][i:i+2]
            self.assertEqual(a["patient"], b["patient"])
            self.assertEqual((a["group"], b["group"]), ("Visit 2", "Visit 1"))
            self.assertAlmostEqual(a["parts"][0]["value"] - b["parts"][0]["value"], -10)

    def test_descriptive_paging_and_empty_files(self):
        folder = self.report(dict(mode="descriptive"), [f"P{i},A,,X,50,.25" for i in range(31)])
        first, last = trace(folder, {}), trace(folder, {"offset": 30})
        self.assertEqual(first["groups"], [dict(group="All", mean=25, n=31, omitted=0)])
        self.assertEqual((len(first["patients"]), len(last["patients"])), (30, 1))
        self.assertEqual(len({p["patient"] for p in first["patients"] + last["patients"]}), 31)
        for bad in ({"index": 1}, {"index": -1}, {"offset": -1}, {"index": "../other"}, {"offset": True}):
            with self.assertRaises(ValueError):
                trace(folder, bad)
        (folder / "patients.csv").unlink()
        self.assertEqual(trace(folder, {})["choices"], [])

    def test_ifm_uses_specimen(self):
        folder = self.report(dict(a="A", b="B", ifm=True, families=["ifm"],
            ifm_config=dict(model="IFM1", method="median", regions="column", column="Region", ct="1", im="2")),
            kind="demo")
        out = trace(folder, {})
        self.assertEqual((out["level"], out["units"]), ("specimen", "score"))
        part = out["patients"][0]["parts"][0]
        self.assertTrue(part["sample"])
        self.assertFalse(part["section"] or part["slide"])

    def test_request_cannot_switch_runs_via_path_or_override_settings(self):
        self.report(dict(mode="descriptive"), ["P1,A,,X,100,.2", "P1,A,,X,5,.8"])
        original = self.run_id
        other = self.report(dict(mode="descriptive"), ["P2,A,,X,100,.1"])
        req = dict(action="cohort_trace", run=original, folder=str(other), repeat="weighted", min_cells=10)
        self.assertEqual(self.ws.dispatch(req)["patients"][0]["value"], 50)
        with self.assertRaises(ValueError):
            self.ws.dispatch(dict(req, run=str(other)))

    def test_mismatched_patient_values_are_rejected(self):
        folder = self.report(dict(mode="descriptive"), ["P1,A,,X,100,.2"])
        path = folder / "measurements.csv"
        data = path.read_text(encoding="utf8")
        path.write_text(data.replace(",0.2,", ",0.8,"), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "patient estimate"):
            trace(folder, {})
