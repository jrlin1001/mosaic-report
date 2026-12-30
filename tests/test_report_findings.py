"""Compare finding drafts with independent cell counts and primary result rows."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cohort import _write_csv
from cohort_stats import compute
from profile_report import build
from report_findings import findings
from tests.test_profile_report import sample, settings


def row(feature="gate:CD8ap", scope="Whole", **overrides):
    return dict(dict(feature=feature, scope=scope, set="All", a=12., b=4., na=12, nb=12,
                     effect=8., low=5., high=10., p=.3, q=.7), **overrides)


class ReportFindings(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.coded = Path(temp.name)
        self.report = dict(mode="groups", primary="All", a="A", b="B")

    def write(self, rows, filename="results.csv"):
        _write_csv(self.coded / filename, rows)

    def profile(self, **changes):
        blocks, _ = build(sample(), dict(settings(), **changes), self.coded)
        for block in blocks:
            for page in block["pages"]:
                self.addCleanup(page.fig.clear)

    def test_roi_overlaps_measured_cells_only(self):
        self.profile()
        first, second = findings({"_profile": []}, self.coded, "roi", focus="CD8p")
        self.assertEqual((first["source"], first["row"]), ("roi_contrasts.csv", 1))
        self.assertEqual((first["na"], first["nb"]), (2, 2))
        self.assertEqual((first["a"], first["b"], first["effect"]), (50., 50., 0.))
        self.assertEqual([first[k] for k in ("low", "high", "q")], [None]*3)
        self.assertEqual((second["a"], second["b"], second["unit"]), (60., 40., "raw"))
        self.assertNotIn("percentage", second["text"])
        self.assertNotIn("Private", json.dumps([first, second]))
        self.assertNotIn("Local_", json.dumps([first, second]))

    def test_profile_focus_and_sparse_measurements(self):
        self.profile(mode="slide", rois=[])
        rows = findings({"_profile": []}, self.coded, "custom", "CD8")
        self.assertEqual([r["row"] for r in rows], [2, 1])
        self.assertEqual(rows[0]["a"], (120+0+80+95)/4)
        self.assertIsNone(rows[0]["b"])
        self.assertIn("2 of 4 measured cells", rows[1]["text"])
        self.assertEqual(rows[1]["a"], 50.)

    def test_unavailable_roi_does_not_become_a_zero(self):
        self.write([dict(marker="CD8p", region="ROI 1", unit="%", measured=0, value=None, positive=None),
                    dict(marker="CD8p", region="ROI 2", unit="%", measured=9, value=100., positive=9)],
                   "measurements.csv")
        self.write([dict(marker="CD8p", region_a="ROI 1", region_b="ROI 2", a=None, b=100.,
                         difference=None)], "roi_contrasts.csv")
        item, = findings({"_profile": []}, self.coded, "roi", "CD8p")
        self.assertEqual((item["scope"], item["source"], item["row"]), ("ROI 2", "measurements.csv", 2))
        self.assertIsNone(item["effect"])

    def test_primary_only_no_selection_by_effect_or_q(self):
        self.write([row(set="Source 1", a=99., effect=95.), row("gate:X", na=2, nb=3),
                    row("gate:Y"), row("gate:Z", a=95., effect=91., q=.00001),
                    row("gate:Unmeasured", na=0, a=None, effect=None)])
        selected = findings(self.report, self.coded, "response")
        self.assertEqual([r["row"] for r in selected], [3, 4, 2])
        self.assertEqual(selected[0]["feature"], "gate:Y")
        self.assertEqual(selected[0]["q"], .7)
        self.assertEqual(selected, findings(self.report, self.coded, "response"))
        changed = row("gate:Y", na=13)
        self.write([changed])
        revised, = findings(self.report, self.coded, "response")
        self.assertNotEqual(revised["id"], selected[0]["id"])
        self.write([row("gate:Y")])
        moved, = findings(self.report, self.coded, "response")
        self.assertEqual(moved["id"], selected[0]["id"])

    def test_regional_reversal_with_original_csv_indices(self):
        self.report["regional"] = {"focus": "gate:CD8ap"}
        self.write([row(), row("ifm:IFM1")])
        self.write([row(scope="Invasive margin", a=4., b=12., effect=-8.),
                    row("gate:X"), row(a=6.8, b=6.8, effect=1e-15),
                    row(scope="Tumor center")], "regional_results.csv")
        rows = findings(self.report, self.coded, "overview")
        self.assertEqual([r["row"] for r in rows], [3, 4, 1])
        self.assertEqual([r["section"] for r in rows], ["regional"]*3)
        self.assertIn("0.00 percentage points", rows[0]["text"])
        self.assertIn("+8.00 percentage points", rows[1]["text"])
        self.assertIn("-8.00 percentage points", rows[2]["text"])
        with (self.coded / "regional_results.csv").open(encoding="utf-8-sig") as stream:
            data = list(csv.DictReader(stream))
        for item in rows:
            self.assertEqual(float(data[item["row"]-1]["effect"]), item["effect"])

    def test_immune_coverage_and_units(self):
        self.write([row(), row("ifm:IFM1", a=3., b=1., effect=2.),
                    row("ifm:IFM2", a=2., b=2., effect=0.),
                    row("topic:Topic 1", na=4, nb=4), row("topic:Topic 2")])
        a, b, c = findings(self.report, self.coded, "immune")
        self.assertEqual([r["section"] for r in (a, b, c)], ["ifm", "topic", "gate"])
        self.assertEqual((a["unit"], b["unit"]), ("score", "%"))
        self.assertEqual(b["feature"], "topic:Topic 2")
        self.assertNotIn("%", a["text"])

    def test_complete_pairs_order_and_omissions(self):
        coded = [dict(timepoint=visit, patient=str(i), n=20, values={"gate:X": value})
                 for visit, values in [("Visit 1", [.4, .5, .1]), ("Visit 2", [.3, .2])]
                 for i, value in enumerate(values)]
        cfg = dict(mode="paired", a="Visit 2", b="Visit 1")
        self.write(compute(coded, cfg)["results"])
        item, = findings(dict(self.report, **cfg), self.coded, "longitudinal")
        self.assertEqual(item["na"], 2)
        self.assertEqual(item["label_a"], "Visit 2")
        self.assertAlmostEqual(item["effect"], -20)
        self.assertIn("2 complete pairs", item["text"])
        self.assertIn("Visit 2 minus Visit 1", item["text"])
        self.assertNotIn("significant", item["text"])

    def test_sparse_descriptive_and_long_labels(self):
        self.write([row("pair:" + "A"*64 + "|" + "B"*64, na=1, nb=1, low=None, high=None, q=None)])
        item, = findings(self.report, self.coded, "response")
        self.assertLessEqual(len(item["text"]), 220)
        self.assertIn("Descriptive only", item["text"])
        self.assertEqual(item["unit"], "proximity")
        self.write([row("graph:A|B", na=1, nb=0, b=None, low=None, high=None, effect=None, q=None)])
        self.assertEqual(findings(self.report, self.coded, "response"), [])
        item, = findings(dict(self.report, mode="descriptive", a="All", b=""), self.coded, "overview")
        self.assertEqual(item["unit"], "ratio")
        self.assertIn("1 patient.", item["text"])
        self.assertIsNone(item["b"])
        self.assertNotIn("minus", item["text"])
