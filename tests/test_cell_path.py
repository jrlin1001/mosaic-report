"""Cross-check the guided raw-cell path against the synthetic CSV, independent of the UI."""
import csv
import io
import json
import math
import re
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

import pandas as pd

from cell_prepare import prepare, validate
from workspace import BASE, Workspace


class CellPath(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.ws = Workspace(Path(folder.name))
        self.ws.dispatch(dict(action="cell_example"))
        self.study = self.ws.dispatch(dict(action="cohort_inspect", kind="cells"))
        self.panel = [item["name"] for item in self.study["review"]["markers"]]
        self.settings = dict(mode="groups", a="A", b="B", qc=True, roi="Mosaic ROI union",
            markers=["CD8a"]+[m+"p" for m in self.panel],
            preparation=dict(gates=[dict(marker=m,threshold=500) for m in self.panel]))

    def run_report(self, **settings):
        return self.ws.dispatch(dict(action="cohort_run", token=self.study["token"],
                                     settings={**self.settings, **settings}))

    def test_table_to_report(self):
        s = self.study
        self.assertTrue(s["simulation"])
        self.assertEqual([s[k] for k in ["cells","slides","samples","patients"]], [2372,9,8,8])
        self.assertEqual([s["review"][k] for k in ["repeats","passed","calibrated"]],[1,2257,9])
        self.assertEqual(set(self.panel),{"CD3e","CD8a","CD4","PD_L1","SMA","CD45"})
        entry = self.run_report()
        self.assertIn("Simulated",entry["warnings"][0])
        self.assertEqual([g["patients"] for g in entry["counts"]],[4,4])
        self.assertEqual(entry["tests"],21)
        self.assertTrue(self.ws.files[entry["report"]["download"]].read_bytes().startswith(b"%PDF"))
        table = self.ws.dispatch(dict(action="cell_example_csv"))
        self.assertEqual(self.ws.files[table["download"]], BASE/"demo"/"Single-cell-study.csv")
        with zipfile.ZipFile(self.ws.files[entry["data"]["download"]]) as z:
            def read(name):
                return list(csv.DictReader(io.StringIO(z.read(name+".csv").decode("utf-8-sig"))))
            self.assertEqual(sum(int(r["eligible"]) for r in read("batch_qc")),2257)
            self.assertEqual(sum(int(r["eligible_positive"]) for r in read("gate_summary") if r["gate"]=="CD8ap"),518)
            self.assertEqual(sum(int(r["eligible_members"]) for r in read("roi_summary") if r["role"]=="union"),1082)
            self.assertEqual(len(read("patients")),8*21)
            self.assertEqual(len(read("measurements")),9*21)
            self.assertEqual(json.loads(z.read("recipe.json"))["preparation"]["gates"][0]["op"],">=")
            # A valid random code can start with P01 or S01. Check the entire
            # token and every input patient, slide and specimen in all exports.
            for row in read("measurements"):
                for field,prefix in (("patient","P"),("slide","S"),("sample","M"),("section","F")):
                    self.assertRegex(row[field], "^"+prefix+"[0-9a-f]{12}$")
            with (BASE/"demo"/"Single-cell-study.csv").open() as demo:
                source_ids={row[k].encode() for row in csv.DictReader(demo)
                            for k in ("slideName","patient_id","sample")}
            for name in z.namelist():
                content=re.sub(rb"\b[PSMF][0-9a-f]{12}\b",b"",z.read(name))
                self.assertFalse(any(original in content for original in source_ids),name)
        t = self.ws.dispatch(dict(action="cohort_trace",run=entry["id"]))
        self.assertEqual(t["result"]["feature"],"gate:CD8ap")
        self.assertEqual(t["result"]["scope"],"Whole")
        self.assertAlmostEqual(t["result"]["effect"], -9.2077422239269)
        p = next(r for r in t["patients"] if r["sections"]==2)
        self.assertEqual([(a["numerator"],a["denominator"]) for a in p["parts"]],[(32,244),(91,308)])
        self.assertAlmostEqual(p["value"],(32/244+91/308)*50)
        again = self.run_report(**{**entry["recipe"],"repeat":"weighted","scopes":["Whole"]})
        weighted = self.ws.dispatch(dict(action="cohort_trace",run=again["id"]))
        self.assertAlmostEqual(next(r["value"] for r in weighted["patients"] if r["sections"]==2),12300/552)
        for sec in self.ws.sections.values():
            self.assertNotIn("CD8ap",sec.df)
            self.assertFalse(sec.mosaic["gates"])

    def test_raw_calls_feed_optional_modules(self):
        entry=self.run_report(lda=True,topics=4,window=80,lda_markers=[m+"p" for m in self.panel],
            scopes=["Whole"],ifm=True,ifm_config=dict(model="both",regions="column",column="Region",
                                                    ct="1",im="2",method="median"))
        with zipfile.ZipFile(self.ws.files[entry["data"]["download"]]) as z:
            for value in (b"ifm:IFM1",b"ifm:IFM2",b"topic:Topic 4",b"mean:CD8a"):
                self.assertIn(value,z.read("results.csv"))
            self.assertIn("model/reference.json",z.namelist())

    def test_missing_cutoffs_and_overwrites(self):
        study=self.ws.cohort.study
        rule=dict(marker="CD8a",threshold=500)
        for gates in [[dict(rule,marker="CellID")],[rule,rule],[dict(rule,op="!=")],
                      [dict(rule,threshold=float("inf"))],[dict(rule,threshold=None)]]:
            with self.assertRaises(ValueError):
                validate(dict(gates=gates),study)
        with self.assertRaises(ValueError):
            validate(dict(gates=[rule]),dict(study,columns=["CD8ap"]))
        s=next(iter(self.ws.sections.values()))
        s.df=pd.DataFrame(dict(CD8a=[499,500,None,501]))
        for op,call in [(">=",1),(">",0)]:
            settings=validate(dict(gates=[dict(rule,op=op)]),study)
            values=prepare([s],dict(preparation=settings))[0].df.CD8ap
            self.assertTrue(math.isnan(values[2]))
            self.assertEqual(values.dropna().tolist(),[0,call,1])
            self.assertNotIn("CD8ap",s.df)
