"""Save once and reopen through the public chunk protocol in a new workspace."""
import base64
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import projects

import pandas as pd

from workspace import Workspace, Section, jsonbytes
from tests.test_report import file, study


class TestProjects(unittest.TestCase):
    def setUp(self):
        self.new()

    def new(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Workspace(tmp.name)

    def call(self, action, **opts):
        return json.loads(jsonbytes(self.ws.dispatch(dict(action=action, **opts))))

    def fetch(self, item):
        return self.ws.files[item["download"]].read_bytes()

    def save(self, **ui):
        info = self.call("project_save", name="Slide 1", ui=dict(version=1, **ui))
        self.assertEqual(info["name"], "Slide 1.mosaic-report")
        return self.fetch(info)

    def reopen(self, data):
        token = self.call("project_begin")["token"]
        for pos in range(0, len(data), 256000):
            self.call("project_chunk", token=token, offset=pos,
                      data=base64.b64encode(data[pos:pos + 256000]).decode())
        return self.call("project_open", token=token)

    def test_values_labels_and_settings(self):
        df = pd.DataFrame(dict(CellID=["0001", "0002", "0003"], Name=["NA", "", "T,α\nβ"],
                               CD3=[1/17, None, 1e-20], CD3p=pd.array([pd.NA, 1, 0], dtype="Int8"),
                               QC_Pass=pd.array([True, None, False], dtype="boolean")))
        s = Section(df, dict(slideName="S1", patient="007"))
        s.mosaic = {"gates": ["CD3p"], "roi": [], "qc": ["QC_Pass"]}
        s.identity_columns = {"CellID"}
        sid = s.meta["id"]
        self.ws.sections[sid] = s
        self.ws.lda = self.ws.analysis = self.ws.newdir()
        self.ws.jobs.append(self.ws.lda)
        (self.ws.lda / "fitted.npz").write_bytes(b"serialized model")
        data = self.save(active=sid, selected=[2], scope="CD3p", panels=[dict(kind="map")])
        self.new()
        restored = self.reopen(data)
        pd.testing.assert_frame_equal(s.df, self.ws.sections[sid].df, check_exact=True)
        self.assertEqual(self.ws.sections[sid].identity_columns, {"CellID"})
        self.assertEqual(s.mosaic, self.ws.sections[sid].mosaic)
        self.assertEqual(restored["ui"]["selected"], [2])
        self.assertEqual(self.fetch(self.call("export", mode="model")), b"serialized model")
        self.assertEqual(self.ws.jobs, [self.ws.analysis])
        self.assertEqual(self.call("project_new")["state"]["sections"], [])
        self.assertFalse(self.ws.files)

    def test_profile_and_edited_inputs(self):
        meta = self.call("load", copies=1, replace=True)["sections"][0]
        sid = meta["id"]
        added = self.call("report_add", spec=dict(type="populations", id=sid))
        req = dict(id=sid, fingerprint=self.call("profile_inspect", id=sid)["fingerprint"],
                   settings=dict(mode="slide", markers=["CD45p", "ECADp"], focus="CD45p"), added=[added["id"]])
        entry = self.call("profile_run", **req)
        archive = self.fetch(entry["data"])
        ui = dict(active=sid, cohort=dict(history=[entry]), studio=dict(archive=[added], added=req["added"]))
        data = self.save(**ui)
        self.new()
        self.assertEqual(self.reopen(data)["stale"], [])
        self.assertEqual(self.fetch(entry["data"]), archive)
        new = self.call("profile_run", **req, layout=[dict(key="overview", caption="Revised")])
        self.assertEqual(new["outline"][0]["caption"], "Revised")
        with zipfile.ZipFile(io.BytesIO(archive)) as a, zipfile.ZipFile(io.BytesIO(self.fetch(new["data"]))) as b:
            self.assertEqual(a.read("measurements.csv"), b.read("measurements.csv"))
            self.assertTrue(any(n.startswith("analysis_") for n in b.namelist()))
        self.ws.sections[sid].meta["sample"] = "Updated"
        self.assertEqual(self.call("project_status", runs=[entry["id"]])["stale"], [entry["id"]])
        self.assertIn(entry["id"], self.reopen(self.save(**ui))["stale"])
        self.assertEqual(self.fetch(entry["data"]), archive)

    def test_summaries_and_coded_history(self):
        info = self.call("cohort_inspect", kind="summary", files=[dict(file("input.csv", study()), scope="Whole")])
        req = dict(token=info["token"], settings=dict(mode="groups", a="R", b="NR"))
        first = self.call("cohort_run", **req)
        codes = self.ws.cohort.codes.copy()
        data = self.save(cohort=dict(history=[first], study=info, cfg=req["settings"]))
        self.new()
        self.assertEqual(self.reopen(data)["stale"], [])
        self.assertEqual(self.ws.cohort.codes, codes)
        changed = self.call("report_revise", run=first["id"], layout=[dict(key="gate", caption="Saved")])
        self.assertEqual(changed["outline"][0]["caption"], "Saved")
        repeated = self.call("cohort_run", previous=first["id"], **req)
        self.assertIn("No numerical changes", repeated["changes"][0])

    def test_models_in_cohort_revision(self):
        info = self.call("cohort_inspect", kind="demo")
        req = dict(token=info["token"], settings=dict(a="A", b="B", ifm=True, lda=True, topics=3, roi="ROI"))
        entry = self.call("cohort_run", **req)
        archive = self.fetch(entry["data"])
        data = self.save(cohort=dict(history=[entry]))
        self.new()
        self.assertFalse(self.reopen(data)["stale"])
        revision = self.call("report_revise", run=entry["id"], layout=[])
        with zipfile.ZipFile(io.BytesIO(archive)) as a, zipfile.ZipFile(io.BytesIO(self.fetch(revision["data"]))) as b:
            for name in ("model/fitted.npz", "model/reference.json", "ifm_components.csv", "results.csv"):
                self.assertEqual(a.read(name), b.read(name))
            model = base64.b64encode(b.read("model/fitted.npz")).decode()
        self.assertIn("No numerical changes", self.call("cohort_run", previous=entry["id"], lda_model=model,
                                                        **req)["changes"][0])

    def test_tutorial_partial_progress_and_workspace(self):
        original = self.call("load", copies=1, replace=True)
        ready = self.call("demo_open", size="Mini")
        entry = self.call("demo_run", token=ready["token"], mode="slide")
        pdf = self.fetch(entry["report"])
        data = self.save(demo=dict(mode="slide", pages={"slide": 1}))
        self.new()
        result = self.reopen(data)
        self.assertEqual(len(result["tutorial"]["results"]), 1)
        token = result["tutorial"]["study"]["token"]
        self.assertNotEqual(token, ready["token"])
        self.assertEqual(self.fetch(entry["report"]), pdf)
        self.assertTrue(self.call("demo_validate", token=token, run=entry["id"])["passed"])
        roi = self.call("demo_run", token=token, mode="roi")
        self.assertTrue(self.call("demo_validate", token=token, run=roi["id"])["passed"])
        self.call("demo_close", token=token)
        self.assertEqual(self.call("state")["sections"], original["sections"])

    def test_tutorial_reference_is_portable_across_windows_checkouts(self):
        expected = projects._reference("Mini")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "demo"
            (root / "Mini").mkdir(parents=True)
            for name in ("Mini/fitted.npz", "Mini/reference.json", "tutorial_truth.json"):
                data = (projects.BASE / "demo" / name).read_bytes()
                if name.endswith(".json"):
                    data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
                (root / name).write_bytes(data)
            with patch.object(projects, "BASE", Path(temp)):
                self.assertEqual(projects._reference("Mini"), expected)
                self.assertNotEqual(projects._reference("Mini", windows=False), expected)
                for i, name in enumerate(("Mini/fitted.npz", "Mini/reference.json", "tutorial_truth.json")):
                    with (root / name).open("ab") as f:
                        f.write(b"changed")
                    self.assertNotEqual(projects._reference("Mini")[i], expected[i])

    def test_bad_upload_keeps_previous_session(self):
        self.ws.jobs = [self.ws.newdir()]
        (self.ws.jobs[0] / "measurements.csv").write_bytes(b"sample")
        data = self.save()
        for case in ("truncated", "extra", "hash", "path", "schema", "ui"):
            with self.subTest(case=case):
                out = io.BytesIO()
                with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dest:
                    doc = json.loads(src.read("manifest.json"))
                    for key in src.namelist():
                        if key != "manifest.json":
                            dest.writestr(key, b"broken" if case == "hash" else src.read(key))
                    if case == "path":
                        doc["jobs"][0][0][0] = ["..", "outside.csv"]
                    if case == "schema":
                        doc["schema"] += 1
                    if case == "ui":
                        doc["ui"]["cohort"] = {"history": "bad"}
                    if case == "extra":
                        dest.writestr("../outside.csv", b"never")
                    dest.writestr("manifest.json", jsonbytes(doc))
                with self.assertRaises(ValueError):
                    self.reopen(data[:80] if case == "truncated" else out.getvalue())
                self.assertFalse((self.ws.root / "outside.csv").exists())
                self.assertEqual((self.ws.jobs[0] / "measurements.csv").read_bytes(), b"sample")
        token = self.call("project_begin")["token"]
        with self.assertRaises(ValueError):
            self.call("project_chunk", token=token, offset=5, data="YQ==")
        self.call("project_cancel", token=token)
        with self.assertRaises(ValueError):
            self.call("project_open", token=token)
