"""Cross-slide analysis through the same inspect / run / revise path used by the app."""
import csv
import io
import json
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import pandas as pd

from mosaic_batch import Batch
from projects import _replace
from regional import CENTER, MARGIN, TABLES
from regional_pdf import groups
from tests.test_report import dummy
from tutorial_demo import FEATURES
from workspace import BASE, Section, Workspace, jsonbytes


class Regional(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Workspace(tmp.name)

    def call(self, action, **kw):
        return json.loads(jsonbytes(self.ws.dispatch(dict(action=action, **kw))))

    def add(self, patient, gate, group="A", visit="T0", **columns):
        n = len(gate)
        data = dict(CellID=range(n), CD8ap=gate, QC_Pass=[1]*n)
        slide = "PrivateSlide" + str(len(self.ws.sections))
        s = Section(pd.DataFrame({**data, **columns}), dict(dataset="PrivateSite", slideName=slide,
                    patient="PrivateName" + str(patient), cohort=group, timepoint=visit))
        self.ws.sections[s.meta["id"]] = s

    def inspect(self):
        self.info = self.call("cohort_inspect", kind="cells")
        area = self.info["regional"]
        self.codes = {o["label"]: o["code"] for o in area["options"]}
        self.assignments = [dict(code=o["code"], category=o["category"]) for o in area["options"]]
        self.settings = dict(mode="descriptive", repeat="equal", markers=["CD8ap"], families=["gate"],
                             qc=True, scopes=["Whole"], regional=dict(focus="CD8ap", mappings=self.assignments))
        return area

    def analyze(self, **kw):
        self.entry = self.call("cohort_run", token=self.info["token"], settings={**self.settings, **kw})
        with ZipFile(self.ws.files[self.entry["data"]["download"]]) as z:
            self.output = {k: z.read(k) for k in z.namelist()}
        return self.entry

    def rows(self, suffix, **where):
        stream = io.StringIO(self.output["regional_" + suffix + ".csv"].decode("utf-8-sig"))
        return [r for r in csv.DictReader(stream) if all(r[k] == v for k, v in where.items())]

    @patch("cohort_pdf.render", side_effect=dummy)
    def test_independent_patients_repeats_gradient_and_denominator(self, _):
        self.add(1, [1, None, 0, 0, 0], Compartment=[1, 1, 2, 2, 1], QC_Pass=[1, 1, 1, 1, 0])
        self.add(1, [0, 0, 0, 1], Compartment=[1, 1, 1, 2])
        self.add(2, [1, 1, 0, 0], Compartment=[1, 1, 2, 2])
        for p in (3, 4):
            self.add(p, [0, 0, 1, 1], group="B", Compartment=[1, 1, 2, 2])
        self.inspect()
        for repeat, expected in (("equal", 50), ("weighted", 25)):
            self.analyze(mode="groups", a="A", b="B", repeat=repeat)
            self.assertTrue(all(name in self.output for name, _ in TABLES))
            result, = self.rows("results", scope=CENTER)
            self.assertEqual((result["na"], result["nb"]), ("2", "2"))
            self.assertAlmostEqual(float(result["effect"]), (expected+100)/2)
            self.assertEqual(result["q"], result["p"])
            patient, = self.rows("patients", scope=CENTER, sections="2")
            self.assertEqual(patient["cells"], "4")
            self.assertAlmostEqual(float(patient["value"]), expected)
            whole = 100*(1/3 + 1/4)/2 if repeat == "equal" else 100*2/7
            self.assertAlmostEqual(float(patient["enrichment"]), expected-whole)
            self.assertAlmostEqual(float(patient["fold_enrichment"]), expected/whole)
            pair, = self.rows("pairs", patient=patient["patient"])
            difference = expected - (50 if repeat == "equal" else 100/3)
            self.assertAlmostEqual(float(pair["gradient"]), difference)
            heterogeneity, = self.rows("heterogeneity", patient=patient["patient"])
            self.assertAlmostEqual(float(heterogeneity["range"]), abs(difference))
            self.assertAlmostEqual(float(heterogeneity["sd"]), abs(difference)/2**.5)
        with self.assertRaisesRegex(ValueError, "Repeated samples"):
            self.analyze(repeat="reject")

    @patch("cohort_pdf.render", side_effect=dummy)
    def test_unions_overlap_missing_empty_and_minimum(self, _):
        # The first section drops out of the work list during QC.
        self.add(1, [1], ROI_Center=[1], QC_Pass=[0])
        self.add(2, [1, 0, 0, 1], ROI_Center=[1, 1, 0, 0], ROI_Core=[0, 1, 1, 0],
                 ROI_Margin=[0, 0, 1, 1], ROI_TLS=[0, 0, 0, 0])
        self.add(3, [0, 1, 1], ROI_Center=[1, 1, 0], ROI_Margin=[0, 0, 1])
        self.inspect()
        self.analyze(min_cells=2)
        row, = self.rows("mapping", scope=CENTER, members="3")
        self.assertEqual((row["within_union_overlap"], row["overlap"]), ("1", "1"))
        self.assertEqual({x["status"] for x in self.rows("mapping", scope="TLS / lymphoid")}, {"empty", "missing"})
        self.assertEqual(len(self.rows("mapping", scope=MARGIN, status="below minimum")), 1)
        result, = self.rows("results", scope="TLS / lymphoid")
        self.assertEqual((result["na"], result["a"], result["omitted_a"]), ("0", "", "2"))
        self.assertAlmostEqual(float(self.rows("results", scope=CENTER)[0]["a"]), 100*(1/3+1/2)/2)
        self.assertTrue(all(not x["q"] for x in self.rows("results")))
        self.assertTrue(any("Overlapping categories" in text for text in self.entry["warnings"]))

    @patch("cohort_pdf.render", side_effect=dummy)
    def test_paired_visits_require_both_measurements(self, _):
        for patient in range(3):
            self.add(patient, [1, 0], Compartment=[1, 2])
            self.add(patient, [0, 1], visit="T1", Compartment=[1, 2 if patient else 0])
        self.inspect()
        visits = self.ws.cohort.study["maps"]["timepoint"]
        self.analyze(mode="paired", a=visits["T0"], b=visits["T1"])
        margin, = self.rows("results", scope=MARGIN)
        center, = self.rows("results", scope=CENTER)
        self.assertEqual((margin["na"], margin["nb"], margin["omitted_a"]), ("2", "2", "1"))
        self.assertEqual((center["na"], center["nb"], center["omitted_a"]), ("3", "3", "0"))
        self.assertEqual(float(margin["effect"]), -100)
        self.assertEqual(float(center["effect"]), 100)
        self.assertEqual(len(self.rows("pairs")), 4)

    @patch("cohort_pdf.render", side_effect=dummy)
    def test_private_labels_section_override_and_stable_codes(self, render):
        for patient in (1, 2):
            self.add(patient, [1, 0], RegionLabel=["PrivateROI", "Stroma"])
        area = self.inspect()
        label = "RegionLabel · PrivateROI"
        code = self.codes[label]
        section = area["sections"][1]["code"]
        for m in self.assignments:
            if m["code"] == code:
                m.update(category="Custom 1", alias="PrivateAlias")
        self.assignments.append(dict(code=code, category=CENTER, section=section))
        self.analyze()
        self.assertEqual(len(self.rows("mapping", scope=CENTER, section=section, status="eligible")), 1)
        self.assertEqual(len(self.rows("mapping", scope="Custom 1", status="eligible")), 1)
        self.assertNotIn(b"Private", b"".join(self.output.values()) + jsonbytes(render.call_args.args[0]))
        recipe = self.entry["recipe"]["regional"]
        self.add(3, [0, 1], RegionLabel=["PrivateROI", "Stroma"], ROI_Aardvark=[0, 1])
        new = self.inspect()
        self.assertEqual(code, self.codes[label])
        self.assertEqual(section, new["sections"][1]["code"])
        self.analyze(regional=recipe)
        self.assertEqual(len(self.rows("mapping", scope="Custom 1", status="eligible")), 2)
        override = dict(code=code, section=section, category="")
        self.analyze(regional=dict(mappings=[*recipe["mappings"][:-1], override]))
        self.assertEqual(len(self.rows("mapping", scope="Custom 1", status="missing")), 1)

    @patch("cohort_pdf.render", side_effect=dummy)
    def test_reject_invalid_or_ambiguous_mapping(self, _):
        self.add(1, [0, 0], CT_IM=[1, 2])
        self.inspect()
        a, b = self.assignments
        for mappings in ([a], [a, b, a], [a, dict(b, section="unknown")],
                         [a, dict(b, code="unknown")], [a, dict(b, category="PrivateAlias")]):
            with self.assertRaises(ValueError):
                self.analyze(regional=dict(mappings=mappings))
        with self.assertRaisesRegex(ValueError, "focus"):
            self.analyze(regional=dict(mappings=[a, b], focus="PrivateAlias"))
        self.analyze()
        self.assertTrue(all(r["fold_enrichment"] == "" for r in self.rows("patients")))

    @patch("cohort_pdf.render", side_effect=dummy)
    def test_disjoint_regions_and_original_units(self, render):
        self.add(1, [0, 1], ROI_Center=[1, 0], SMA=[2.5, 1.5])
        self.add(2, [1, 0], ROI_Margin=[1, 1], SMA=[3.5, 4.5])
        self.inspect()
        self.settings["regional"]["focus"] = "SMA"
        self.analyze(families=["mean"], markers=["SMA"])
        row, = self.rows("patients", scope=CENTER)
        self.assertEqual((row["units"], row["value"], row["enrichment"]), ("original", "2.5", "0.5"))
        self.assertFalse(row["fold_enrichment"])
        self.assertTrue(any("gradients are unavailable" in s for s in self.entry["warnings"]))
        pages = {key: list(items) for key, _, items in groups(render.call_args.args[0])}
        self.assertIn("enrichment", pages["regional_pairs"][0].heading)
        self.assertFalse(pages["regional_volcano"])

    def mini(self):
        batch = Batch(self.ws)
        try:
            path = BASE / "demo" / "Mosaic-Mini.zip"
            batch.append(path.name, path.read_bytes(), 0)
            batch.scan()
            batch.load(self.ws, dict(report=True, replace=True))
        finally:
            batch.close()
        self.inspect()
        return self.ws.cohort.study["maps"]["timepoint"]["T0"]

    @patch("cohort_pdf.render", side_effect=dummy)
    def test_spatial_topics_reuse_assignment_and_preserve_specimen_ifm(self, render):
        visit = self.mini()
        self.settings["regional"]["focus"] = "Topic 1"
        self.analyze(timepoint=visit, lda=True, topics=3, lda_markers=FEATURES, ifm=True,
                     families=["topic", "ifm"], markers=[])
        self.assertIn("ifm_components.csv", self.output)
        self.assertEqual(render.call_args.args[0]["regional"]["focus"], "topic:Topic 1")
        self.assertTrue(all(x["family"] == "topic" for x in self.rows("results")))
        for mapping in self.rows("mapping", scope=CENTER):
            rows = self.rows("measurements", scope=CENTER, section=mapping["section"])
            self.assertEqual(len(rows), 3)
            self.assertAlmostEqual(sum(float(r["value"]) for r in rows), 1)
            self.assertEqual(sum(int(r["numerator"]) for r in rows), int(rows[0]["denominator"]))
            self.assertLessEqual(int(rows[0]["denominator"]), int(mapping["members"]))

    def test_native_mini_pdf_csv_revision_and_project(self):
        visit = self.mini()
        first = self.analyze(mode="groups", a="A", b="B", timepoint=visit)
        keys = {item["key"] for item in first["outline"]}
        self.assertTrue({"regional", "regional_heatmap", "regional_pairs", "regional_volcano"} <= keys)
        for scope, expected in (("Whole", 0.026), (CENTER, 7.961), (MARGIN, -7.895)):
            row, = self.rows("results", scope=scope)
            self.assertAlmostEqual(float(row["effect"]), expected, places=3)
        coded = self.ws.cohort.codes.copy()
        saved = self.call("project_save", name="Mini", ui=dict(version=1, cohort=dict(history=[first])))
        _replace(self.ws, self.ws.files[saved["download"]])
        self.assertEqual(coded, self.ws.cohort.codes)
        second = self.call("report_revise", run=first["id"], layout=[dict(key="regional_heatmap", visible=False)])
        self.assertEqual(len(second["pages"]), len(first["pages"])-1)
        with ZipFile(self.ws.files[second["data"]["download"]]) as archive:
            for filename, _ in TABLES:
                self.assertEqual(archive.read(filename), self.output[filename])
