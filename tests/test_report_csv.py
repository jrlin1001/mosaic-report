"""Synthetic report CSV contracts. Input files stay separate from report downloads."""
import csv
from pathlib import Path
import tempfile
import unittest
import zipfile

from report_csv import downloads
from workspace import Workspace


class ReportCSV(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.ws = Workspace(root.name)
        self.coded = self.ws.newdir()
        self.report = dict(
            primary="Source 1",
            counts=[dict(group="A", patients=2, samples=3, slides=3, cells=99, note="PRIVATE")],
            regions=[dict(scope="Whole", slides=3, cells=99)],
            batches=[dict(batch="Batch 2", group="A", slides=2, cells=60)],
        )

    def test_publication_list_and_aggregate_fields(self):
        for name in ("raw.csv", "private.csv", "recipe.json", "Whole.csv"):
            (self.coded / name).write_text("PRIVATE")
        tables = downloads(self.ws, self.coded, self.report)
        self.assertEqual([x["name"] for x in tables],
                         ["cohort_counts.csv", "region_counts.csv", "batch_counts.csv"])
        for table in tables:
            path = self.ws.files[table["download"]]
            self.assertEqual(path.name, table["name"])
            self.assertTrue(table["label"])
            self.assertNotIn(b"PRIVATE", path.read_bytes())
        with (self.coded / "cohort_counts.csv").open(encoding="utf-8-sig") as stream:
            self.assertEqual(list(csv.DictReader(stream)), [
                dict(set="Source 1", group="A", patients="2", samples="3", slides="3", cells="99")
            ])

    def test_optional_outputs_and_zip_are_the_same_files(self):
        (self.coded / "model").mkdir()
        names = ["results.csv", "patients.csv", "measurements.csv", "batch_qc.csv",
                 "roi_summary.csv", "gate_summary.csv", "ifm_components.csv",
                 "model/topic_weights.csv", "changes.csv", "exclusions.csv"]
        for name in names:
            (self.coded / name).write_bytes(b"key,value\r\nexample,42\r\n")
        tables = downloads(self.ws, self.coded, {})
        archive = self.ws.archive(self.coded, "coded-example.zip")
        self.assertEqual([x["name"] for x in tables[:3]], names[:3])
        self.assertEqual({x["name"] for x in tables}, {Path(name).name for name in names})
        with zipfile.ZipFile(self.ws.files[archive["download"]]) as z:
            for table in tables:
                path = self.ws.files[table["download"]]
                self.assertEqual(path.read_bytes(), z.read(path.relative_to(self.coded).as_posix()))

    def test_summary_weights_without_serialized_model(self):
        data = dict(weights=dict(markers=["CD3", "CD8"], matrix=[[.3, .7], [.7, .3]]))
        table, = downloads(self.ws, self.coded, data)
        path = self.ws.files[table["download"]]
        self.assertEqual(path, self.coded / "model" / "topic_weights.csv")
        self.assertFalse((path.parent / "fitted.npz").exists())
        with path.open(encoding="utf-8-sig") as stream:
            self.assertEqual(list(csv.reader(stream)), [
                ["feature", "topic_1", "topic_2"], ["CD3", "0.3", "0.7"], ["CD8", "0.7", "0.3"]
            ])

    def test_each_run_has_distinct_immutable_downloads(self):
        previous = downloads(self.ws, self.coded, self.report)
        self.report["counts"][0]["cells"] = 45
        current = downloads(self.ws, self.ws.newdir(), self.report)
        self.assertNotEqual(previous[0]["download"], current[0]["download"])
        self.assertIn(b",99", self.ws.files[previous[0]["download"]].read_bytes())
        self.assertIn(b",45", self.ws.files[current[0]["download"]].read_bytes())
