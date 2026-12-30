"""Incremental batch review and atomic report updates through the public protocol."""
import base64
import csv
import io
import json
import tempfile
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from projects import _replace
from tutorial_demo import FEATURES
from workspace import BASE, Workspace, jsonbytes


def mini(keep):
    """Select original native sections, preserving all gate, QC and ROI files."""
    buffer = io.BytesIO()
    with ZipFile(BASE / "demo" / "Mosaic-Mini.zip") as src, ZipFile(buffer, "w") as dst:
        reader = csv.DictReader(io.StringIO(src.read("manifest.csv").decode()))
        text = io.StringIO()
        writer = csv.DictWriter(text, fieldnames=reader.fieldnames)
        writer.writeheader()
        for row in reader:
            if keep(row):
                writer.writerow(row)
                for key in ("path", "rules", "qc", "membership"):
                    dst.writestr(row[key], src.read(row[key]))
        dst.writestr("manifest.csv", text.getvalue())
    return buffer.getvalue()


def render(report, folder, figures):
    (folder / "report.pdf").write_bytes(b"test")
    page = folder / "page.png"
    page.write_bytes(b"preview")
    return [page]


def table(slide, patient, sample, group="A", marker="CD8a", values=(1, 2, 3), batch="B1"):
    content = [f"slideName,patient_id,sample,cohort,batch,CellID,{marker}"]
    content.extend(f"{slide},{patient},{sample},{group},{batch},{i},{v}" for i, v in enumerate(values, 1))
    return ("\n".join(content) + "\n").encode()


class Incremental(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ws = Workspace(temp.name)
        # Rendering has its own tests. Exercise real numerical integration,
        # project serialization, output references and all exported tables here.
        fake = patch("cohort_pdf.render", side_effect=render)
        fake.start()
        self.addCleanup(fake.stop)

    def call(self, action, **kwargs):
        return json.loads(jsonbytes(self.ws.dispatch(dict(action=action, **kwargs))))

    def stage(self, data):
        token = self.call("mosaic_begin")["token"]
        name = "batch.zip" if data.startswith(b"PK") else "table.csv"
        self.call("mosaic_chunk", token=token, name=name, data=base64.b64encode(data).decode(), offset=0)
        self.call("mosaic_scan", token=token)
        return token

    def start(self, data=None, **settings):
        self.call("mosaic_load", token=self.stage(data or table("slide1", "Private1", "sample1")))
        if data is None and not settings:
            settings = dict(mode="descriptive", markers=["CD8ap"],
                            preparation=dict(gates=[dict(marker="CD8a", threshold=2, op=">=")]))
        info = self.call("cohort_inspect", kind="cells")
        return self.call("cohort_run", token=info["token"], settings=settings)

    def download(self, item):
        return self.ws.files[item["download"]].read_bytes()

    def test_pre_regional_project_restores_choices(self):
        self.call("mosaic_load", token=self.stage(mini(lambda row: True)))
        info = self.call("cohort_inspect", kind="cells")
        # Format 1 projects from 2.2 did not include this inspection.
        info.pop("regional")
        self.ws.cohort.study.pop("regional")
        self.ws.cohort.study.pop("_regional_sources")
        self.ws.cohort.study["simulation"] = info["simulation"] = False
        for section in self.ws.sections.values():
            del section.simulation
        item = self.call("project_save", name="legacy", ui={"version":1, "cohort":{"study":info}})
        result = _replace(self.ws, self.ws.files[item["download"]])
        study = result["ui"]["cohort"]["study"]
        self.assertTrue(study["simulation"])
        self.assertIn("Tumor center", {r["category"] for r in study["regional"]["options"]})
        self.assertEqual(study["regional"], self.ws.cohort.study["regional"])

    def test_prior_measurement_and_patient_drift_abort_before_commit(self):
        first = self.start()
        for filename, error in (("measurements.csv", "section measurement"), ("patients.csv", "unchanged patient")):
            with self.subTest(file=filename):
                token = self.stage(table("slide2", "Private2", "sample2"))
                preview = self.call("update_preview", token=token, run=first["id"])
                report = self.ws.cohort.history[first["id"]]
                path = report["coded"] / filename
                previous = path.read_bytes()
                rows = list(csv.DictReader(io.StringIO(previous.decode("utf-8-sig"))))
                rows[0]["value"] = "97"
                from cohort import _write_csv
                _write_csv(path, rows)
                with self.assertRaisesRegex(ValueError, error):
                    self.call("update_apply", token=preview["token"])
                path.write_bytes(previous)
                self.assertEqual(list(self.ws.cohort.history), [first["id"]])
                self.assertEqual(len(self.ws.sections), 1)

    def test_aliases_with_report_time_gate(self):
        first = self.start()
        incoming = self.stage(table("slide2", "Private2", "sample2", marker="Marker8", batch="B2"))
        request = dict(token=incoming, run=first["id"])
        check = self.call("update_preview", **request)
        self.assertTrue(check["errors"])
        check = self.call("update_preview", **request, aliases={"Marker8":"CD8a"})
        self.assertFalse(check["errors"], check)
        self.assertEqual((check["gates"], check["new_patients"]), (1, 1))
        self.assertEqual(len(self.ws.sections), 1)
        updated = self.call("update_apply", token=check["token"])
        self.assertEqual(updated["entry"]["counts"][0]["patients"], 2)
        self.assertEqual(updated["entry"]["recipe"]["preparation"], first["recipe"]["preparation"])
        archive = self.download(updated["entry"]["data"])
        with ZipFile(io.BytesIO(archive)) as z:
            self.assertEqual(len(list(csv.DictReader(io.StringIO(z.read("patients.csv").decode("utf-8-sig"))))), 2)
            for name in z.namelist():
                self.assertNotIn(b"Private2", z.read(name))
        self.assertIn(first["id"], self.ws.cohort.history)
        with self.assertRaises(ValueError):
            self.call("update_apply", token=check["token"])

    def test_review_id_conflicts_and_repeats(self):
        first = self.start()
        for data in (table("slide1", "Private1", "sample1", values=(1, 2, 4)),
                     table("other", "Private2", "sample1")):
            check = self.call("update_preview", run=first["id"], token=self.stage(data))
            self.assertTrue(check["errors"])
            self.assertEqual(check["rows"][0]["status"], "conflict")
        check = self.call("update_preview", run=first["id"], token=self.stage(table("slide1", "Private1", "sample1")))
        self.assertEqual((check["skipped"], check["sections"]), (1, 0))
        self.assertIsNone(check["token"])
        check = self.call("update_preview", run=first["id"], token=self.stage(table("slide2", "Private1", "sample1")))
        self.assertEqual((check["overlap_patients"], check["overlap_samples"]), (1, 1))
        self.assertFalse(check["errors"])
        with self.assertRaisesRegex(ValueError, "Confirm"):
            self.call("update_apply", token=check["token"])
        out = self.call("update_apply", token=check["token"], confirm_repeats=True)
        self.assertEqual(out["entry"]["counts"][0]["patients"], 1)
        self.assertEqual(len(self.ws.sections), 2)

    def test_cancel_failure_and_stale_inputs_cannot_change_the_cohort(self):
        first = self.start()
        files, codes = self.ws.files.copy(), self.ws.cohort.codes.copy()
        request = dict(token=self.stage(table("slide2", "Private2", "sample2", marker="CD-8a")), run=first["id"])
        first_plan = self.call("update_preview", **request)
        self.assertFalse(first_plan["errors"])
        self.assertEqual(first_plan["markers"], [dict(source="CD-8a", target="CD8a")])
        self.call("update_cancel", token=first_plan["token"])
        with self.assertRaises(ValueError):
            self.call("update_apply", token=first_plan["token"])
        plan = self.call("update_preview", **request)
        with patch("cohort_pdf.render", side_effect=ValueError("forced render failure")):
            with self.assertRaisesRegex(ValueError, "forced render failure"):
                self.call("update_apply", token=plan["token"])
        self.assertEqual(len(self.ws.sections), 1)
        self.assertEqual(self.ws.cohort.codes, codes)
        self.assertEqual(self.ws.files, files)
        self.assertEqual(list(self.ws.cohort.history), [first["id"]])
        next(iter(self.ws.sections.values())).df.loc[0, "CD8a"] = 99
        with self.assertRaisesRegex(ValueError, "Inputs changed"):
            self.call("update_apply", token=plan["token"])

    def test_reopened_mini_preserves_models_and_skips_old_sections(self):
        first = self.start(mini(lambda r: r["patient_id"] != "MS004"),
                           mode="groups", a="A", b="B", timepoint="Visit 1", markers=["CD8ap"],
                           qc=True, ifm=True, lda=True, topics=3, window=150, lda_markers=FEATURES)
        before = self.download(first["data"])
        file = self.call("project_save", name="cohort", ui={"version":1,"cohort":{"history":[first]}})
        _replace(self.ws, self.ws.files[file["download"]])
        token = self.stage((BASE / "demo" / "Mosaic-Mini.zip").read_bytes())
        check = self.call("update_preview", run=first["id"], token=token)
        self.assertFalse(check["errors"], check)
        self.assertEqual(set(check["frozen"]), {"IFM1", "IFM2", "Spatial LDA"})
        self.assertEqual((check["skipped"], check["new_patients"], check["sections"]), (7, 1, 1))
        result = self.call("update_apply", token=check["token"])
        updated = result["entry"]
        self.assertTrue(updated["recipe"]["usesFrozenLDA"])
        self.assertEqual(updated["recipe"]["ifm_config"]["method"], "frozen")
        self.assertEqual(result["study"]["patients"], 4)
        self.assertEqual(result["study"]["sections"], 8)
        self.assertEqual(before, self.download(first["data"]))
        self.assertEqual(updated["counts"][1]["patients"], 2)
        with ZipFile(io.BytesIO(before)) as a, ZipFile(io.BytesIO(self.download(updated["data"]))) as b:
            self.assertEqual(base64.b64decode(result["model"]["data"]), a.read("model/fitted.npz"))
            self.assertEqual(a.read("model/topic_weights.csv"), b.read("model/topic_weights.csv"))
            self.assertEqual(json.loads(a.read("model/reference.json"))["models"],
                             json.loads(b.read("model/reference.json"))["models"])
            old = set(a.read("patients.csv").decode("utf-8-sig").splitlines())
            new = set(b.read("patients.csv").decode("utf-8-sig").splitlines())
            self.assertTrue(old.issubset(new))
            self.assertIn("changes.csv", b.namelist())
        self.assertIs(self.ws.cohort.ws, self.ws)
        self.assertIsNone(self.ws.mosaic_batch)

    def test_native_rules_apply_without_overwriting_supplied_calls(self):
        native = io.BytesIO()
        with ZipFile(native, "w") as z:
            z.writestr("field/cells.csv", table("slide1", "Private1", "sample1"))
            z.writestr("field/gates.json", json.dumps(dict(version=1, gates=[
                dict(marker="CD8a", threshold=2, op=">")])))
        first = self.start(native.getvalue(), mode="descriptive", markers=["CD8ap"])
        incoming = table("slide2", "Private2", "sample2")
        # Incorrect supplied calls must never be silently replaced by the old threshold.
        wrong = b"\n".join(row + (b",CD8ap" if i == 0 else b",1")
                            for i, row in enumerate(incoming.splitlines()))
        result = self.call("update_preview", run=first["id"], token=self.stage(wrong))
        self.assertTrue(result["errors"])
        self.assertEqual(len(self.ws.sections), 1)
        result = self.call("update_preview", run=first["id"], token=self.stage(incoming))
        self.assertFalse(result["errors"])
        self.assertEqual(result["gates"], 1)
        out = self.call("update_apply", token=result["token"])
        section = self.ws.sections[out["state"]["active"]]
        self.assertEqual(section.df.CD8ap.tolist(), [0, 0, 1])
        self.assertEqual(section.rules["gates"][0]["op"], ">")

    def test_reopened_snapshot_is_reused_and_missing_snapshot_blocks_apply(self):
        baseline = table("slide1", "Private1", "sample1", marker="CD8ap", values=(0, 0, 1))
        self.call("mosaic_load", token=self.stage(baseline))
        sid = next(iter(self.ws.sections))
        item = self.call("report_add", spec=dict(type="populations", id=sid))
        info = self.call("cohort_inspect", kind="cells")
        first = self.call("cohort_run", token=info["token"], added=[item["id"]],
                          settings=dict(mode="descriptive", markers=["CD8ap"]))
        ui = dict(version=1, cohort=dict(history=[first]), studio=dict(archive=[item], added=first["added"]))
        file = self.call("project_save", name="snapshots", ui=ui)
        _replace(self.ws, self.ws.files[file["download"]])
        new = table("slide2", "Private2", "sample2", marker="CD8ap", values=(1, 0, 1))
        plan = self.call("update_preview", run=first["id"], token=self.stage(new))
        self.assertTrue(any("snapshot" in text for text in plan["warnings"]))
        saved = self.ws.attachments.pop(item["id"])
        with self.assertRaisesRegex(ValueError, "missing or stale"):
            self.call("update_apply", token=plan["token"])
        self.ws.attachments[item["id"]] = saved
        out = self.call("update_apply", token=plan["token"])
        self.assertEqual(out["entry"]["added"], [item["id"]])
        with ZipFile(io.BytesIO(self.download(first["data"]))) as a, ZipFile(io.BytesIO(self.download(out["entry"]["data"]))) as b:
            snapshot = [name for name in a.namelist() if name.startswith("analysis_")]
            self.assertTrue(snapshot)
            for name in snapshot:
                self.assertEqual(a.read(name), b.read(name))

    def test_new_regional_labels_preserve_existing_mappings(self):
        def fields(slide, center, margin):
            rows = table(slide, slide, slide, marker="CD8ap", values=(1, 0, 0)).splitlines()
            extra = [f"{center},{margin}".encode(), b"1,0", b"0,1", b"0,1"]
            return b"\n".join(a + b"," + b for a, b in zip(rows, extra))
        self.call("mosaic_load", token=self.stage(fields("Old", "ROI_CT", "ROI_IM")))
        info = self.call("cohort_inspect", kind="cells")
        original = [dict(code=r["code"], category=r["category"], section="") for r in info["regional"]["options"]]
        cfg = dict(mode="descriptive", markers=["CD8ap"], regional=dict(focus="CD8ap", mappings=original))
        first = self.call("cohort_run", token=info["token"], settings=cfg)
        batch = self.stage(fields("New", "ROI_Core", "ROI_Margin"))
        plan = self.call("update_preview", run=first["id"], token=batch)
        self.assertFalse(plan["errors"])
        self.assertEqual(len(plan["regional"]), 2)
        with self.assertRaisesRegex(ValueError, "newly added"):
            self.call("update_apply", token=plan["token"], regions={original[0]["code"]:"Custom 1"})
        new = {r["code"]:r["category"] for r in plan["regional"]}
        result = self.call("update_apply", token=plan["token"], regions=new)
        mapped = result["entry"]["recipe"]["regional"]["mappings"]
        self.assertEqual(mapped[:2], original)
        self.assertEqual({r["code"]:r["category"] for r in mapped[2:]}, new)
        with ZipFile(io.BytesIO(self.download(result["entry"]["data"]))) as z:
            self.assertNotIn(b"ROI_Core", z.read("regional_mapping.csv"))
            self.assertNotIn(b"ROI_Margin", z.read("regional_mapping.csv"))

    def test_simulation_isolation_and_tutorial_holdout(self):
        demo = self.call("demo_open", size="Mini")
        study = self.call("demo_copy", token=demo["token"], holdout=True)
        info = self.call("cohort_inspect", kind="cells")
        cfg = study["tutorial_settings"]
        cfg["timepoint"] = self.ws.cohort.study["maps"]["timepoint"]["T0"]
        cfg["regional"] = dict(focus="CD8ap", mappings=[
            dict(code=r["code"], category=r["category"]) for r in info["regional"]["options"] if r["category"]])
        first = self.call("cohort_run", token=info["token"], settings=cfg, lda_model=study["tutorial_lda"])
        with self.assertRaisesRegex(ValueError, "[Ss]imulated"):
            self.call("update_preview", run=first["id"], token=self.stage(table("other", "Private2", "M2")))
        incoming = self.download(study["holdout"])
        plan = self.call("update_preview", run=first["id"], token=self.stage(incoming))
        self.assertFalse(plan["errors"])
        self.assertEqual((plan["new_patients"], plan["sections"]), (2, 3))
        output = self.call("update_apply", token=plan["token"])
        self.assertEqual(output["study"]["patients"], 4)
        with ZipFile(io.BytesIO(self.download(output["entry"]["data"]))) as z:
            def read(name):
                return list(csv.DictReader(io.StringIO(z.read(name).decode("utf-8-sig"))))
            summary, = read("update_summary.csv")
            self.assertEqual(summary["stable_patients"], "2")
            self.assertEqual(len(read("update_models.csv")), 2)
            self.assertTrue(read("update_batches.csv"))
            effects = {r["scope"]:float(r["effect"]) for r in read("regional_results.csv")
                       if r["feature"] == "gate:CD8ap"}
            self.assertAlmostEqual(effects["Tumor center"], 7.96, places=2)
            self.assertAlmostEqual(effects["Invasive margin"], -7.89, places=2)
