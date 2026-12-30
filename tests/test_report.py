"""Synthetic end-to-end report contracts, including identity and scope checks."""
import base64
from io import BytesIO
import tempfile
from pathlib import Path
import unittest
import zipfile
from unittest.mock import patch

import numpy as np
from scipy.io import savemat

from workspace import Workspace,jsonbytes
from cohort_import import read_summaries,summary_archive


def file(name,content):
    return dict(name=name,data=base64.b64encode(content).decode())


def study(n=100,delta=0):
    header="slideName,patient_id,Response,GroupCount,mean_CD3p,mean_CD3pCD8p,description,source\n"
    rows=[f"Specimen{i},Private{j},{'R' if j<=2 else 'NR'},{n},{fraction+delta:.3f},.04,PrivateText,LocationName"
          for i,(j,fraction) in enumerate([(1,.4),(1,.2),(2,.5),(3,.1),(4,.1)])]
    return (header+"\n".join(rows)).encode()


def dummy(report,folder,figures):
    (folder/"report.pdf").write_bytes(b"test")
    return []


class Reports(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.w=Workspace(Path(temp.name))

    def test_single_gates_and_joint_calls_in_csv_and_mat(self):
        gates = ["Trop2p", "EpCAMp", "pERKp", "pS6p", "Trop2pEpCAMp", "CD3epCD8ap", "Ap_Bp"]
        csv = ("slideName,patient_id,GroupCount," + ",".join("mean_" + k for k in gates)
               + "\nSlide1,P1,20," + ",".join(["0.25"] * len(gates)) + "\n").encode()
        buf = BytesIO()
        savemat(buf, dict(slideName="Slide1", patient_id="P1", region="Whole",
                          GroupCount=20, feature=np.array(gates, dtype=object),
                          fraction=np.full(len(gates), .25)))
        for name, data in [("Whole.csv", csv), ("Cohort.mat", buf.getvalue())]:
            with self.subTest(name=name):
                values = read_summaries([(name, data, "")])["rows"][0]["values"]
                self.assertEqual(set(values), {"gate:" + k for k in gates[:4]} |
                                 {"double:" + k for k in gates[4:]})

    def test_partition(self):
        files=[("Whole.csv",study(),""),("OtherRegion.csv",study(60),""),("TumorRegion.csv",study(40),"")]
        self.assertEqual(len(read_summaries(files)["rows"]),15)
        for content in [study(41),study(40,.01),study(40).replace(b'Private2',b'Bad')]:
            with self.assertRaises(ValueError):
                read_summaries(files[:2]+[("InsideROI.csv",content,"")])
        with self.assertRaises(ValueError):
            read_summaries(files+files)

    def test_summary_zip_and_mat(self):
        stream=BytesIO()
        names=np.array(["Specimen"+str(i) for i in range(5)],dtype=object)
        scores=np.arange(20).reshape((2,2,5))
        savemat(stream,dict(slideName=names,labelp=np.array(["CD3","CD8"],dtype=object),arrayClusterScore=scores))
        out=BytesIO()
        with zipfile.ZipFile(out,"w") as z:
            z.writestr("Whole.csv",study())
            z.writestr("Cohort.mat",stream.getvalue())
            z.writestr("ignore.m","No scripts are executed")
        rows=read_summaries(summary_archive(out.getvalue()))["rows"]
        self.assertEqual(rows[1]["values"]["pair:CD3|CD8"],scores[0,1,1])
        self.assertEqual(rows[1]["values"]["pair:CD8|CD3"],scores[1,0,1])
        self.assertEqual(len(rows[1]["values"]),6)
        with self.assertRaises(ValueError):
            read_summaries([("Whole.csv",study().replace(b'Specimen3',b'Specimen6'),""),("Cohort.mat",stream.getvalue(),"")])

    @patch('cohort_pdf.render',side_effect=dummy)
    def test_privacy_history_and_weights(self, render):
        s=self.w.dispatch(dict(action='cohort_inspect',kind='summary',files=[file('Private.csv',study())|dict(scope='Whole')]))
        self.assertEqual(s['patients'],4)
        payload=dict(action='cohort_run',token=s['token'],settings=dict(mode='groups',a='R',b='NR'))
        out=self.w.dispatch(payload)
        self.assertEqual(out['counts'][0]['slides'],3)
        self.assertEqual(out['counts'][0]['patients'],2)
        self.assertEqual(out['tests'],2)
        encoded=jsonbytes(render.call_args.args[0])
        archive=self.w.files[out['data']['download']]
        before=archive.read_bytes()
        with zipfile.ZipFile(archive) as z:
            for item in z.namelist():
                encoded+=z.read(item)
        for private in (b'Private',b'Specimen1',b'LocationName'):
            self.assertNotIn(private,encoded)
        self.assertAlmostEqual(self.w.cohort.history[out['id']]['results'][0]['effect'],30)
        again=self.w.dispatch({**payload,'previous':out['id']})
        self.assertIn("No numerical changes",again['changes'][0])
        self.assertEqual(before,archive.read_bytes())
        self.assertNotEqual(again['id'],out['id'])

    @patch('cohort_pdf.render',side_effect=dummy)
    def test_append_batch_preserves_prior_codes_and_results(self, render):
        table = study().replace(b"source\n",b"source,batch\n").replace(b"LocationName",b"LocationName,Old")
        extra = (b"\nExtra1,Test5,R,100,.1,.01,,Added,New"
                 b"\nExtra2,Test6,NR,100,.3,.02,,Added,New")
        def compare(content, previous=None):
            s=self.w.dispatch(dict(action="cohort_inspect",kind="summary",files=[file("Whole.csv",content)]))
            return self.w.dispatch(dict(action="cohort_run",token=s["token"],previous=previous,
                                        settings=dict(a="R",b="NR",sensitivity=True)))
        before=compare(table)
        original=self.w.files[before["data"]["download"]]
        snapshot=original.read_bytes()
        after=compare(table+extra,before["id"])
        self.assertEqual([c["patients"] for c in after["counts"]],[3,3])
        self.assertEqual(self.w.cohort.history[after["id"]]["labels"]["source"],
                         {"LocationName":"Source 1","Added":"Source 2"})
        self.assertEqual(self.w.cohort.history[after["id"]]["labels"]["batch"]["Old"],"Batch 1")
        self.assertEqual(snapshot,original.read_bytes())
        self.assertEqual(self.w.cohort.history[before["id"]]["labels"]["source"],{"LocationName":"Source 1"})
        with zipfile.ZipFile(self.w.files[after["data"]["download"]]) as z:
            self.assertIn(b"old_effect",z.read("changes.csv"))
            self.assertNotIn(b"LocationName",z.read("changes.csv"))
        with self.assertRaisesRegex(ValueError,"missing or recoded"):
            compare(table,after["id"])

    @patch('cohort_pdf.render',side_effect=dummy)
    def test_compare_checks_ifm_cutoffs_and_graph_settings(self, render):
        s=self.w.dispatch(dict(action="cohort_inspect",kind="demo"))
        def run(method, distance, previous=None):
            settings=dict(a="A",b="B",ifm=True,ifm_config=dict(model="both",method=method,
                          column="Region",regions="column",ct="1",im="2"),graph=True,
                          phenotype="Phenotype",distance=distance,permutations=2)
            return self.w.dispatch(dict(action="cohort_run",token=s["token"],settings=settings,previous=previous))
        first=run("median",30)
        with self.assertRaisesRegex(ValueError,"IFM markers or cutoffs"):
            run("orion",30,first["id"])
        with self.assertRaisesRegex(ValueError,"Graph phenotype"):
            run("median",25,first["id"])

    @patch('cohort_pdf.render',side_effect=dummy)
    def test_demo_and_model_identity(self, render):
        s=self.w.dispatch(dict(action="cohort_inspect",kind="demo"))
        cfg=dict(a="A",b="B",ifm=True,lda=True,topics=3,roi="ROI")
        req=dict(action="cohort_run",token=s["token"],settings=cfg)
        out=self.w.dispatch(req)
        with zipfile.ZipFile(self.w.files[out["data"]["download"]]) as z:
            for key in ("model/reference.json","model/fitted.npz","model/topic_weights.csv","ifm_components.csv"):
                self.assertIn(key,z.namelist())
            model=file("fitted.npz",z.read("model/fitted.npz"))
        same=self.w.dispatch(dict(req,previous=out["id"],lda_model=model["data"]))
        self.assertIn("No numerical changes",same["changes"][0])
        with self.assertRaisesRegex(ValueError,"Topic model"):
            self.w.dispatch(dict(req,previous=out["id"],settings=dict(cfg,topics=4)))

    def test_stale_cells(self):
        self.w.load(dict(copies=1,replace=True))
        s=self.w.dispatch(dict(action="cohort_inspect",kind="cells"))
        next(iter(self.w.sections.values())).df['Extra']=1
        with self.assertRaisesRegex(ValueError,"workspace changed"):
            self.w.dispatch(dict(action="cohort_run",token=s["token"],settings=dict(mode="descriptive",markers=["CD45p"])))
