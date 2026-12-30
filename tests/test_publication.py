"""End-to-end contracts for report composition, review and coded export."""
import csv
import io
import json
import tempfile
import unittest
import zipfile
from unittest.mock import patch

import publication
from cohort_pdf import _Page, _pages
from tests.test_report import file, study
from workspace import Workspace


def rows(data):
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


class Publication(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.ws = Workspace(folder.name)

    def call(self, action, **kwargs):
        return self.ws.dispatch(dict(action=action, **kwargs))

    def bundle(self, entry):
        with zipfile.ZipFile(self.ws.files[entry["data"]["download"]]) as archive:
            self.assertIsNone(archive.testzip())
            data = {name: archive.read(name) for name in archive.namelist()}
        for table in entry["tables"]:
            self.assertEqual(self.ws.files[table["download"]].read_bytes(), data[table["name"]])
        return data

    def first(self):
        info = self.call("cohort_inspect", kind="summary", files=[file("Whole.csv", study())])
        return self.call("cohort_run", token=info["token"], settings=dict(mode="groups", a="R", b="NR",
                         publication=dict(template="response", format="executive")))

    def test_short_reports_retain_legacy_simulation_and_copy_warnings(self):
        first = self.first()
        report = self.ws.cohort.history[first["id"]]["base"]
        report.pop("_simulated", None)
        for warning, expected in [
            ("Simulated cohort. These data illustrate the reporting workflow only.", "SIMULATED DATA"),
            ("Exemplar copies duplicate one field. Counts include repeated cells. No patient tests were run.", "REPEATED FIELD")
        ]:
            report["warnings"] = [warning]
            revised = self.call("report_revise", run=first["id"], layout=[],
                                publication=dict(template="overview", format="executive"))
            from publication_page import summary
            page = summary(report, revised["publication"])
            self.addCleanup(page.fig.clear)
            self.assertIn(expected, [t.get_text() for t in page.fig.texts])

    def test_author_edits_and_provenance_are_run_specific(self):
        entry = self.first()
        self.assertEqual(len(entry["pages"]), 2)
        original = self.bundle(entry)
        findings = rows(original["findings.csv"])
        self.assertEqual(len(findings), 2)
        self.assertAlmostEqual(float(findings[0]["effect"]), 30)
        self.assertEqual(findings[0]["na"], "2")
        self.assertTrue(all(b"Private" not in data for data in original.values()))
        self.assertEqual([r["section"] for r in rows(original["report_sections.csv"]) if r["first_page"]],
                         ["findings", "gate"])
        text = "Review the two eligible patients in each group."
        edits = [dict(id=findings[0]["id"], text=text), dict(id=findings[1]["id"], visible=False)]
        settings = entry["recipe"]["publication"]
        with patch("cohort_stats.compute", side_effect=AssertionError("must not refit")):
            updated = self.call("report_revise", run=entry["id"], layout=entry["recipe"]["layout"],
                                publication=dict(settings, edits=edits))
        bundle = self.bundle(updated)
        self.assertEqual(original["results.csv"], bundle["results.csv"])
        self.assertEqual(original, self.bundle(entry))
        revised, = rows(bundle["findings.csv"])
        self.assertEqual(revised["text"], text)
        self.assertEqual(revised["original"], findings[0]["text"])
        self.assertEqual(revised["edited"], "True")
        self.assertNotIn(text.encode(), bundle["recipe.json"])
        self.assertEqual(json.loads(bundle["recipe.json"])["publication"], settings)
        # A hidden page leaves no copy of a prior author's wording in the new ZIP.
        layout = [dict(key="findings", visible=False)]
        hidden = self.call("report_revise", run=updated["id"], publication=dict(settings, edits=edits),
                           layout=layout)
        self.assertNotIn("findings.csv", self.bundle(hidden))
        self.assertNotIn("findings.csv", {t["name"] for t in hidden["tables"]})

    def test_invalid_mode_stale_edits_and_tampering(self):
        for mode, template in [("roi", "slide"), ("groups", "longitudinal"),
                               ("paired", "response"), ("descriptive", "response")]:
            with self.assertRaises(ValueError):
                publication.settings(dict(template=template, format="scientific"), mode)
        item = dict(id="item", text="Coded result")
        for edits in [[dict(id="stale")], [dict(id="item", text="x"*221)], [dict(id="item", text=" ")],
                      [dict(id="item", visible="false")], [dict(id="item")]*2]:
            with self.assertRaises(ValueError):
                publication._review([dict(item)], edits)
        safe = dict(item)
        publication._review([safe], [dict(id="item", text="=Review", source="raw.csv", a=100)])
        self.assertNotIn("a", safe)
        self.assertNotIn("source", safe)
        self.assertTrue(safe["edited"])

    def test_pagination_and_caption_only_records(self):
        for length, expected in [("executive", 2), ("scientific", 10), ("complete", 15)]:
            def make_pages(n):
                for _ in range(n):
                    yield _Page("Test", "Marker", "Synthetic")
            report = dict(_publication=dict(template="slide", title="Slide", format=length, findings=[]),
                          _profile=[("overview", "Profile", make_pages(1)),
                                    ("empty", "Unavailable", make_pages(0)),
                                    ("markers", "Markers", make_pages(12)),
                                    ("methods", "Methods", make_pages(1))],
                          _layout={"overview": dict(auto=True, caption="Profile")})
            rendered = list(_pages(report))
            for page in rendered:
                page.fig.clear()
            self.assertEqual(len(rendered), expected)
            self.assertEqual([x["key"] for x in report["_outline"]],
                             ["findings", "overview", "markers", "methods"])
            self.assertEqual(rendered[1].caption, "Profile")
            self.assertEqual(report["_outline"][2]["total"], 12)
            self.assertEqual(sum(x["pages"] for x in report["_outline"]), expected)

    def test_legacy_and_template_change(self):
        first = self.first()
        revised = self.call("report_revise", run=first["id"], reselect=True,
                            publication=dict(template="custom", format="complete"),
                            layout=[dict(key="overview", visible=False, caption="Keep this")])
        self.assertTrue(all(r["visible"] and r["pages"] == r["total"] for r in revised["outline"]))
        self.assertEqual(revised["outline"][1]["caption"], "Keep this")
        self.assertEqual(self.bundle(first)["results.csv"], self.bundle(revised)["results.csv"])
        legacy = self.call("cohort_run", token=self.ws.cohort.study["token"],
                           settings=dict(mode="groups", a="R", b="NR"))
        self.assertNotIn("publication", legacy)
        self.assertNotIn("findings.csv", self.bundle(legacy))
        self.assertEqual(legacy["outline"][0]["key"], "overview")
