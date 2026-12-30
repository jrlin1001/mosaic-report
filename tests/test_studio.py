"""Integration checks between the editor, analysis workspaces and printable reports."""
import csv
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from workspace import Workspace


class StudioTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws=Workspace(tmp.name)
        self.ws.load(dict(copies=3,replace=True))
        self.sid=next(iter(self.ws.sections))
        self.inspect=self.call("profile_inspect",id=self.sid)

    def call(self,action,**kwargs):
        return self.ws.dispatch(dict(action=action,**kwargs))

    def profile(self,mode="slide",**kwargs):
        args=dict(mode=mode,markers=["CD45p","ECADp","CD45pECADp"],focus="CD45p",phenotype="Cluster",
                  regions=[i["index"] for i in self.inspect["choices"] if i["selected"]])
        return self.call("profile_run",id=self.sid,settings=args,fingerprint=self.inspect["fingerprint"],**kwargs)

    def archive(self,result):
        self.assertTrue(self.ws.files[result['report']['download']].read_bytes().startswith(b"%PDF"))
        with zipfile.ZipFile(self.ws.files[result['data']['download']]) as z:
            self.assertIsNone(z.testzip())
            files={name:z.read(name) for name in z.namelist()}
        for item in result["tables"]:
            name=item["name"]
            self.assertIn(self.ws.files[item["download"]].read_bytes(),
                          [buf for path,buf in files.items() if path.split("/")[-1]==name])
        return files

    def test_slide_and_roi_outlines(self):
        self.assertEqual([r["n"] for r in self.inspect['choices'] if r["selected"]],[406,221,451,513])
        a=self.call("report_add",spec=dict(type="populations",id=self.sid))
        key="analysis_"+a["id"]
        layout=[dict(key=key,caption="A saved gate panel"),dict(key="markers",visible=False)]
        e=self.profile(added=[a["id"]],layout=layout)
        self.assertEqual(e["outline"][0]["key"],key)
        self.assertEqual(e["outline"][1]["pages"],0)
        bundle=self.archive(e)
        self.assertTrue(any(p.startswith(key+"/") for p in bundle))
        self.assertEqual(json.loads(bundle['recipe.json'])["layout"][0]["caption"],"A saved gate panel")
        e2=self.profile("roi",added=[a["id"]],layout=[dict(key=key,visible=False)])
        bundle=self.archive(e2)
        self.assertFalse(any(p.startswith(key+"/") for p in bundle))
        self.assertNotIn(b"CD45-rich field",b"".join(bundle.values()))
        self.assertIn(b"ROI union,1492",bundle["region_counts.csv"])
        self.assertEqual(len(e2['local']['regions']),4)
        self.assertIn("overview",str(e["outline"]))

    def test_analysis_provenance(self):
        a=self.call("report_add",spec=dict(type="populations",id=self.sid))
        s=self.ws.sections[self.sid]
        s.df["Supplementary"]=1
        self.assertTrue(self.call("report_status",ids=[a["id"]])[a["id"]])
        s.df.loc[0,"CD45p"]=1-int(s.df.loc[0,"CD45p"])
        self.assertFalse(self.call("report_status",ids=[a["id"]])[a["id"]])
        with self.assertRaisesRegex(ValueError,"changed"):
            self.profile()
        self.inspect=self.call("profile_inspect",id=self.sid)
        with self.assertRaisesRegex(ValueError,"out of date"):
            self.profile(added=[a["id"]])
        with self.assertRaisesRegex(ValueError,"different input"):
            self.profile(added=[self.call("report_add",spec=dict(type="populations",id=list(self.ws.sections)[1]))["id"]])

    def test_technical_cohort_and_revision(self):
        info=self.call('cohort_inspect',kind='cells')
        r=self.call('cohort_run',token=info['token'],settings=dict(mode="descriptive",markers=["CD45p","ECADp"],scopes=["Whole"]))
        self.assertEqual(r['counts'][0]['cells'],32973)
        self.assertEqual(r['counts'][0]['patients'],1)
        added=self.call("report_add",spec=dict(type="figure",panels=[dict(id=self.sid,spec=dict(kind="map",marker="CD45p",mode=2))]))
        updated=self.call("report_revise",run=r["id"],layout=[dict(key='gate',caption="One source field")],added=[added["id"]])
        self.assertEqual(updated["outline"][0]["key"],"gate")
        self.assertEqual(updated["recipe"]["saved_analyses"],1)
        original=self.archive(r)
        changed=self.archive(updated)
        for key in ("results.csv","patients.csv","measurements.csv"):
            self.assertEqual(original[key],changed[key])
        for row in csv.DictReader(io.StringIO(original["results.csv"].decode("utf-8-sig"))):
            self.assertFalse(row["p"] or row["q"])
        self.assertNotIn("saved_analyses",r["recipe"])


if __name__ == "__main__":
    unittest.main()
