"""Combined matrices, ordinary per-slide files and native exports share one staged intake."""
import csv
import io
import json
import unittest
from unittest.mock import patch
import zipfile

from tests import test_mosaic_batch as fixtures
from tests.test_report import dummy


class CombinedCells(unittest.TestCase):
    setUp = fixtures.MosaicBatch.setUp
    stage = fixtures.MosaicBatch.stage
    send = fixtures.MosaicBatch.send
    begin = fixtures.MosaicBatch.begin
    put = fixtures.MosaicBatch.put

    def test_section_local_ids_and_codes_survive_automatic_detection(self):
        data = (b'\xef\xbb\xbfpatient_id,slide_id,specimen_id,visit,group,section,Site,Batch,ObjectNumber,CD8,X_centroid,Y_centroid\r\n'
                b'001,003,0010,01,A,01,07,0033,1,19,2,2\r\n'
                b'001,003,0010,01,A,02,07,0033,1,23,3,2\r\n'
                b'002,007,0001,01,B,01,07,0033,1,31,4,2\r\n'
                b'001,003,0010,01,A,01,07,0033,2,55,5,2\r\n')
        self.begin()
        self.put("matrix.zip", fixtures.archived({"study/cells.csv": data}))
        preview = self.send("headers")
        self.assertEqual(preview["mapping"]["id_column"], "ObjectNumber")
        self.assertEqual(preview["mapping"]["x"], "X_centroid")
        self.assertNotIn("0033", json.dumps(preview))
        plan = self.send("scan")
        self.assertEqual(len(plan["rows"]), 3)
        self.send("load")
        a, b, c = self.ws.sections.values()
        self.assertEqual(a.df.CellID.tolist(), [1, 2])
        self.assertEqual(a.df.CD8.tolist(), [19, 55])
        self.assertEqual(b.df.CellID.tolist(), [1])
        self.assertEqual(b.df.CD8.tolist(), [23])
        self.assertEqual(c.df.CellID.tolist(), [1])
        self.assertEqual([a.meta[k] for k in ("patient", "slideName", "sample", "timepoint",
                                              "section", "cohort", "source", "batch")],
                         ["001", "003", "0010", "01", "01", "A", "07", "0033"])
        self.assertNotIn("patient_id", a.df)
        study = self.ws.dispatch(dict(action="cohort_inspect", kind="cells"))
        self.assertEqual((study["patients"], study["slides"], study["sections"], study["cells"]),
                         (2, 2, 3, 4))
        self.assertEqual(study["gates"], [])

    @patch("cohort_pdf.render", side_effect=dummy)
    def test_user_mapping_tsv_retry_privacy_and_report_from_ungated_cells(self, render):
        mapping = dict(id_column="Object", patient="Record", sample="Block", slideName="Glass", section="F",
                       source="Centre", batch="Lot", cohort="Status", timepoint="Exam", x="Left", y="Top")
        self.begin()
        self.put("PrivateStudy.tsv", (
            b'Object\tRecord\tBlock\tGlass\tF\tCentre\tLot\tStatus\tExam\tLeft\tTop\tCD8\n'
            b'1\tPrivate01\tPrivateA\tPrivateSlide1\t01\tPrivateSite\tPrivateBatch\tPrivateArm\tPrivateDay\t2\t3\t4\n'
            b'1\tPrivate02\tPrivateB\tPrivateSlide2\t02\tPrivateSite\tPrivateBatch\tPrivateArm\tPrivateDay\t4\t3\t9\n'))
        preview = self.send("headers")
        self.assertIn("Object", preview["headers"])
        self.assertNotIn("Private", json.dumps(preview))
        with self.assertRaisesRegex(ValueError, "different column"):
            self.send("scan", mapping={**mapping, "x": "Top"})
        with self.assertRaisesRegex(ValueError, "missing"):
            self.send("scan", mapping={**mapping, "x": "Absent"})
        self.assertEqual(self.send("headers"), preview)
        self.send("scan", mapping={**mapping, "dataset": ""})
        self.send("load")
        a, b = self.ws.sections.values()
        self.assertEqual((a.meta["x"], a.meta["y"], b.meta["patient"]), ("Left", "Top", "Private02"))
        self.assertEqual(set(a.df), {"Object", "Left", "Top", "CD8", "CellID"})
        self.assertNotIn("Private", a.df.to_csv(index=False))
        self.assertTrue({"Record", "Object", "Block", "Exam"} <= a.identity_columns)
        study = self.ws.dispatch(dict(action="cohort_inspect", kind="cells"))
        result = self.ws.dispatch(dict(action="cohort_run", token=study["token"],
                                       settings=dict(mode="descriptive", markers=["CD8"])))
        with zipfile.ZipFile(self.ws.files[result["data"]["download"]]) as z:
            self.assertNotIn(b"Private", b" ".join(z.read(n) for n in z.namelist()))
            data = list(csv.DictReader(io.StringIO(z.read("measurements.csv").decode("utf-8-sig"))))
            self.assertEqual(len(data), 2)
        self.assertNotIn("Private", json.dumps(render.call_args.args[0]))

    def test_repeated_visits_without_slide_ids(self):
        plan = self.stage({"study.csv": (
            b'CellID,Subject ID,Timepoint,Section,CD8\n'
            b'1,0001,01,A,4\n1,0001,01,B,6\n1,0001,02,A,8\n1,0002,01,A,15\n1,0002,02,A,9\n')})
        rows = [r["meta"] for r in plan["rows"]]
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]["slideName"], rows[1]["slideName"])
        self.assertNotEqual(rows[0]["slideName"], rows[2]["slideName"])
        self.assertNotIn("0001", rows[0]["slideName"])
        self.send("load")
        study = self.ws.dispatch(dict(action="cohort_inspect", kind="cells"))
        self.assertEqual((study["patients"], study["slides"], study["sections"]), (2, 4, 5))
        self.assertEqual(len(study["labels"]["timepoint"]), 2)

    def test_conflicts_do_not_create_new_frames(self):
        keys = ["patient", "specimen", "group", "visit", "batch"]
        for i, field in enumerate(keys):
            with self.subTest(field=field):
                values = ["Private"] * len(keys)
                first = ",".join(values)
                values[i] = "Changed"
                body = f'CellID,slideName,section,{",".join(keys)},CD8\n1,S1,F1,{first},8\n2,S1,F1,{",".join(values)},9\n'
                with self.assertRaisesRegex(ValueError, "Conflicting") as exc:
                    self.stage({"cells.csv": body.encode()})
                self.assertNotIn("Private", str(exc.exception))
                self.assertFalse(self.ws.sections)

    def test_source_dataset_and_single_slide_files(self):
        data = (b'CellID,slide_id,patient_id,source,CD8\n1,S1,01,01,3\n1,S1,02,02,5\n')
        self.stage({"study.csv": data})
        self.send("load")
        self.assertEqual([s.meta["source"] for s in self.ws.sections.values()], ["01", "02"])
        self.stage({"study.csv": data.replace(b"source", b"dataset")})
        self.send("load")
        self.assertEqual([s.meta["dataset"] for s in self.ws.sections.values()], ["01", "02"])
        scan = self.stage({"01-cells.csv": b'ObjectID,case_id,CD8\n1,0001,5\n2,0001,6',
                           "02-cells.csv": b'Cell_ID,CaseID,CD8\n1,0002,8\n2,0002,7'})
        self.assertEqual([v["meta"]["slideName"] for v in scan["rows"]], ["01", "02"])
        self.send("load")
        self.assertEqual([s.meta["patient"] for s in self.ws.sections.values()], ["0001", "0002"])

    def test_reused_slide_codes_do_not_link_patients_across_sources(self):
        self.stage({"two-sites.csv": b'CellID,Slide,Site,CD8\n1,S1,A,8\n1,S1,B,2\n'})
        with self.assertRaisesRegex(ValueError, "patient codes explicitly"):
            self.send("load", slide_patient=True)
        self.assertFalse(self.ws.sections)

    def test_duplicate_within_one_section_or_bad_sidecar_is_atomic(self):
        self.stage({"control.csv": fixtures.RAW})
        self.send("load", slide_patient=True)
        before = self.ws.sections
        data = b'CellID,slide_id,patient,CD8\n1,A,01,5\n1,B,02,7\n'
        self.stage({"cohort.csv": data + b'1,B,02,8\n'})
        with self.assertRaisesRegex(ValueError, "Duplicate cell ID"):
            self.send("load")
        self.assertIs(before, self.ws.sections)
        plan = self.stage({"cohort.csv": data, "B-qc.csv": b"CellID,QC_Pass\n2,1\n"})
        self.assertEqual([r["qc"] for r in plan["rows"]], ["", "B-qc.csv"])
        with self.assertRaisesRegex(ValueError, "CellIDs"):
            self.send("load")
        self.assertIs(before, self.ws.sections)

    def test_replacing_a_simulation_requires_explicit_replace_when_appending(self):
        self.stage({"control.csv": fixtures.RAW})
        self.send("load", slide_patient=True)
        before = self.ws.sections
        next(iter(before.values())).simulation = True
        self.stage({"new.csv": fixtures.RAW})
        with self.assertRaisesRegex(ValueError, "Replace the simulated study"):
            self.send("load", replace=False, slide_patient=True)
        self.assertIs(before, self.ws.sections)
        self.send("load", replace=True, slide_patient=True)
        self.assertEqual([s.meta["slideName"] for s in self.ws.sections.values()], ["new"])

    def test_manifest_authorizes_section_specific_qc_without_cross_join(self):
        files = {"study.csv": b'CellID,slide_id,FOV,CD8\n1,S1,F1,5\n1,S1,F2,8\n',
                 "S1-qc.csv": b'CellID,QC_Pass\n1,1\n',
                 "study-qc.csv": b'CellID,QC_Pass\n1,0\n'}
        plan = self.stage(files)
        self.assertFalse(any(r["qc"] for r in plan["rows"]))
        with self.assertRaisesRegex(ValueError, "auxiliary"):
            self.send("load", slide_patient=True)
        files["manifest.csv"] = (b'path,slideName,section,patient_id,qc\n'
                                 b'study.csv,S1,F2,0009,study-qc.csv\nstudy.csv,S1,F1,0009,S1-qc.csv\n')
        self.stage(files)
        self.send("load")
        self.assertEqual([(s.meta["patient"], s.meta["section"], s.df.QC_Pass.iloc[0])
                          for s in self.ws.sections.values()], [("0009", "F1", 1), ("0009", "F2", 0)])

    def test_many_interleaved_sections_and_quoted_fields(self):
        lines = ['CellID,patient,Slide,CD8,Comment']
        for cell in (1, 2):
            for i in range(40):
                lines.append(f'{cell},P{i},S{i},{i},"a, b\nnext line"')
        self.stage({"multi.csv": "\n".join(lines).encode()})
        self.send("load")
        self.assertEqual(len(self.ws.sections), 40)
        for s in self.ws.sections.values():
            self.assertEqual(s.df.CellID.tolist(), [1, 2])
            self.assertEqual(s.df.Comment.tolist(), ["a, b\nnext line"] * 2)
