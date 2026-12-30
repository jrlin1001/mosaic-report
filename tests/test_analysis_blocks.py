"""Genuine analysis attachments, from a local selection through PDF-safe output."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import tempfile
import unittest

import pandas as pd

from analysis_blocks import build
from tests.test_immunoscore import example, settings
from workspace import Workspace, Section


class ReportBlocks(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws=Workspace(tmp.name)
        self.out=Path(tmp.name)/"coded"
        self.s=Section(pd.DataFrame(dict(CellID=range(1,9), X=range(8), Y=[1,2,3,4,0,1,2,3],
              CD45=[3,1,2,9,4,0,1,9], ECAD=[7,4,3,2,1,1,9,0], CD45p=[1,0,1,1,1,0,0,1],
              Phenotype=["PrivateLabel"]*4+["Stroma"]*4, ROI_Private=[0,0,1,1,0,1,0,1],
              QC_Pass=[1,1,1,1,1,1,0,1])),dict(patient="PrivatePatient",slideName="PrivateSlide",
              cohort="PrivateGroup",units="um",role="train"))
        self.sid=self.s.meta["id"]
        self.ws.sections[self.sid]=self.s

    def block(self, kind, **extra):
        result=build(self.ws,dict(type=kind,**extra),self.out,"analysis_"+kind)
        self.assertEqual(result["key"],"analysis_"+kind)
        self.assertTrue(result["pages"])
        self.assertTrue(list(self.out.glob("analysis_"+kind+"_*.csv")))
        for file in self.out.glob("*"):
            self.assertNotIn("Private",file.read_text(encoding="utf-8"))
        for page in result["pages"]:
            self.assertNotIn("Private"," ".join(t.get_text() for t in page.fig.texts))
            copy=deepcopy(page)
            copy.fig.canvas.draw()
            copy.fig.clear()
        return result

    def test_exemplar_scope_population_and_figure(self):
        self.ws.load(dict(copies=2,replace=True))
        sid,s=next(iter(self.ws.sections.items()))
        self.block("populations",id=sid)
        calls=pd.read_csv(self.out/"analysis_populations_populations.csv").set_index("feature")
        self.assertEqual(calls.loc["CD45pECADp","positive"],510)
        plans=[dict(id=sid,spec=dict(kind="map",mode=8,marker="CD45p",title="PrivateName")),
               dict(id=sid,spec=dict(kind="embedding",x="UMAP1",y="UMAP2",color="Cluster"),
                    ids=s.df.CellID.tolist()[:250])]
        r=self.block("figure",panels=plans)
        self.assertEqual(r["sections"],[sid])
        self.assertEqual(pd.read_csv(self.out/"analysis_figure_scope.csv").input_rows.tolist(),[10991,250])
        stream=BytesIO()
        deepcopy(r["pages"][0]).fig.savefig(stream,format="pdf")
        self.assertTrue(stream.getvalue().startswith(b"%PDF"))
        with self.assertRaisesRegex(ValueError,"IDs changed"):
            self.block("figure",panels=[dict(id=sid,spec=dict(kind="hist",marker="CD45"),ids=[999999])])

    def test_groups_population_labels_and_qc(self):
        for kind in ("qc","populations","labels"):
            self.block(kind,id=self.sid,column="Phenotype")
        self.block("compare",id=self.sid,a=[1,2],b=[3,4],markers=["CD45","ECAD"],marker="CD45")
        data=pd.read_csv(self.out/"analysis_compare_comparison.csv").set_index("marker")
        self.assertEqual(data.loc["CD45","median_A"],2)
        self.assertEqual(data.loc["CD45","KS_D"],.5)
        self.block("groups",id=self.sid,groups=[[1,2],[2,3]],markers=["CD45","ECAD"],metric="median")
        self.block("across",marker="CD45",group="cohort")
        self.assertEqual(pd.read_csv(self.out/"analysis_across_groups.csv").cell_mean[0],self.s.df.CD45.mean())

    def test_spatial_and_topics(self):
        cfg=dict(methods=["area","clusters","neighbors","lda"], k=2, area_gate="CD45p", cluster_gate="CD45p",
                 size_cutoff=0, source="CD45p", target="CD45p", phenotype="Phenotype", n_topics=2,
                 features=["CD45","ECAD"],window_um=3,neighbors_k=2)
        self.ws.dispatch(dict(action="run",settings=cfg))
        self.block("spatial",id=self.sid)
        for name in ("spatial","topic_counts","topic_weights","clusters","composition"):
            self.assertTrue((self.out/f"analysis_spatial_{name}.csv").exists(),name)
        self.block("figure",panels=[dict(id=self.sid,spec=dict(kind=kind,topic=1,topic_weights="PrivatePath"))
                                   for kind in ("topics","words")])
        self.s.df.loc[0,"CD45"]=0
        with self.assertRaisesRegex(ValueError,"changed"):
            self.block("spatial")

    def test_advanced_projection_and_graph(self):
        self.ws.dispatch(dict(action="advanced",settings=dict(methods=["pca","interaction"],features=["CD45","ECAD"],
                                                             phenotype="Phenotype",permutations=5)))
        self.block("advanced")
        for name in ("pca","projections","graph","interactions"):
            self.assertTrue((self.out/f"analysis_advanced_{name}.csv").exists(),name)
        self.s.df["extra"]=1
        self.block("advanced",id=self.sid)
        self.s.df.loc[0,"CD45"]=0
        with self.assertRaisesRegex(ValueError,"changed"):
            self.block("advanced")

    def test_immune_scores_and_components(self):
        folder,self.ws=example()
        self.addCleanup(folder.cleanup)
        self.ws.dispatch(dict(action="ifm",settings=settings()))
        block=self.block("ifm",run=1)
        self.assertEqual(len(block["sections"]),6)
        self.assertEqual(len(pd.read_csv(self.out/"analysis_ifm_components.csv")),48)
        with self.assertRaises(ValueError):
            self.block("ifm",run=2)

    def test_multiplot_external_and_patient_series(self):
        data=[dict(effect=.12,marker="CD45",low=.1,high=.2,q=.008,group_a="PrivateGroup",measure="fraction"),
              dict(effect=-.02,marker="ECAD",low=-.1,high=.1,q=.2,group_a="PrivateGroup",measure="fraction")]
        self.block("figure",panels=[dict(id=self.sid,spec=dict(kind=k,source_kind="patient",summary_rows=data,
             label="marker",p="q",effect="effect",low="low",high="high",title="PrivateGroup"))
             for k in ("forest","volcano")])
        self.assertEqual(pd.read_csv(self.out/"analysis_figure_panel_01_results.csv").marker.tolist(),["CD45","ECAD"])
        self.block("figure",panels=[dict(id=self.sid,spec=dict(kind="bubble",source_kind="summary",
             summary_rows=[dict(x="Private",y=1,n=3)],x="x",y="y",size="n",x_type="categorical"))])
        plans = [dict(kind="bubble",source_kind="matrix",group="Phenotype",markers=["CD45","ECAD"],x="marker",y="group",size="fraction",color="mean"),
              dict(kind="heatmap",group="Phenotype",markers=["CD45","ECAD"]),
              dict(kind="scatter",x="CD45",y="ECAD",color="Phenotype",gate_x=3),
              dict(kind="density",x="CD45",y="ECAD"),
              dict(kind="map",marker="CD45p",mode=13,roi="ROI_Private"),
              dict(kind="hist",marker="CD45",group="Phenotype"),
              dict(kind="bar",cohort_view=True,marker="CD45",group="cohort",patient="patient"),
              dict(kind="box",marker="CD45",group="Phenotype")]
        fig=self.block("figure",panels=[dict(id=self.sid,spec=s) for s in plans])
        self.assertEqual(len(fig["pages"]),2)
        with self.assertRaises(ValueError):
            build(self.ws,dict(type="labels"),self.out,"../ignore")
