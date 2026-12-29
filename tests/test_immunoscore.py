import base64
import csv
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import numpy as np
import pandas as pd

from immunoscore import analyze, score, PRESETS, ORION, SCRIPT, _compartments
from workspace import Workspace, Section, bubble_matrix, BASE


def upload(path,meta):
    return dict(name=path.name, data=base64.b64encode(path.read_bytes()).decode(), meta=meta)


def example():
    tmp=tempfile.TemporaryDirectory()
    ws=Workspace(tmp.name)
    root=BASE/'demo'/'immune'
    with (root/'manifest.csv').open() as f:
        ws.load(dict(files=[upload(root/m['path'],m) for m in csv.DictReader(f)]))
    return tmp,ws


def settings():
    return dict(model="both",regions="column",column="Region",ct="1",im="2",method="median",
                markers=dict(CD3='CD3ep', CD8='CD8ap', SMA='SMAp', CD45='CD45p', CD4='CD4p',
                             **{'PD-L1':'PD_L1p'}))


class ImmuneTests(unittest.TestCase):
    def setUp(self):
        tmp,self.ws=example()
        self.addCleanup(tmp.cleanup)
        self.sections=list(self.ws.sections.values())

    def test_votes_and_threshold_equality(self):
        for i in range(5):
            a=[.2]*i+[.1]*(4-i)
            self.assertEqual(score(a,[.1]*4)[1:],(i,"Low" if i<=2 else "High"))
        self.assertEqual(score(SCRIPT,SCRIPT)[1],0)
        with self.assertRaises(ValueError):score([0,0,np.nan,0],SCRIPT)
        self.assertEqual(PRESETS["IFM2"],[("SMA","CT"),("CD45","IM"),("PD-L1","IM"),("CD4","IM")])

    def test_published_and_script_cutoffs(self):
        r,_=analyze(self.sections,dict(settings(),method="orion"))
        for name,m in r["reference"]["models"].items():
            self.assertEqual(m['cutoffs'],ORION[name])
            self.assertEqual(m['n_reference'],40)
        r,_=analyze(self.sections,dict(settings(),model='IFM1',method="script"))
        self.assertEqual(r["reference"]["models"]["IFM1"]["cutoffs"],[.03,.025,.20,.07])
        self.assertEqual(r["scores"][0]["score"],3)

    def test_exclusive_regions(self):
        s=self.sections[0]
        s.df["ct"]=(s.df.Region==1).astype(int)
        s.df["im"]=(s.df.Region==2).astype(int)
        r,_=analyze([s],dict(settings(),method='orion',regions='masks',ct='ct',im='im'))
        self.assertEqual(r["scores"][0]["CT"],10)
        s.df.loc[0,'im']=1
        with self.assertRaisesRegex(ValueError,'overlap'):
            analyze([s],dict(settings(),method='orion',regions='masks',ct='ct',im='im'))

    def test_two_sided_band_and_units(self):
        df=pd.DataFrame(dict(Xt=[0,100,200,300,400,500],Yt=0,CKp=[1,1,1,0,0,0]))
        opts=dict(regions="knn",k=1,width=100,tumor="CKp")
        labels=_compartments(df,dict(x="Xt",y="Yt",um_per_unit=1),opts)
        np.testing.assert_array_equal(labels,[1,1,2,2,0,0])
        with self.assertRaisesRegex(ValueError,"calibration"):
            _compartments(df,dict(x="Xt",y="Yt"),opts)

    def test_weighted_pool_and_blank_compartment(self):
        sec=self.sections[0]
        other=Section(sec.df.iloc[:1].copy(),{**sec.meta,'section':'2'})
        self.sections[1].df['Region']=1
        r,_=analyze([*self.sections,other],settings())
        self.assertEqual(len(r['scores']),12)
        self.assertEqual(r['scores'][0]['n_sections'],2)
        self.assertAlmostEqual(r['components'][0]['fraction'],2/11)
        self.assertEqual(r['scores'][1]['group'],'Incomplete')
        self.assertIsNone(r['scores'][1]['score'])
        self.assertEqual(r['reference']['models']['IFM1']['n_reference'],5)

    def test_custom(self):
        opts=dict(settings(),model='custom',
                  terms=[dict(marker=c,region=z) for c,z in
                         [('CD3ep','CT'),('CD8ap','CT'),('PD_L1p','IM'),('CD4p','IM')]])
        r,_=analyze(self.sections,opts)
        self.assertEqual(len(r['components']),24)
        opts['terms'][3]=opts['terms'][2]
        with self.assertRaisesRegex(ValueError,'distinct'):
            analyze(self.sections,opts)

    def test_frozen_reference_batch_and_export(self):
        r=self.ws.dispatch(dict(action="ifm",settings=settings()))['ifm']
        self.assertEqual(len(r['components']),48)
        self.assertEqual([x['score'] for x in r['scores']],[0,1,2,2,3,4]*2)
        self.assertEqual(self.sections[0].df.IFM_Region.sum(),30)
        dl=self.ws.dispatch(dict(action='export', mode='ifm',run=1))['download']
        with zipfile.ZipFile(self.ws.files[dl]) as z:
            self.assertEqual(len(pd.read_csv(io.BytesIO(z.read('scores.csv')))),12)
            ref=json.loads(z.read('reference.json'))
        one=self.ws.dispatch(dict(action='ifm',ids_sections=[self.sections[0].meta['id']],
                       settings=dict(settings(),method='frozen',reference=ref)))['ifm']
        self.assertEqual(one['scores'][0]['score'],0)
        self.assertIn('IFM_Region_2',self.sections[0].df)
        with self.assertRaisesRegex(ValueError,'mismatch'):
            bad=json.loads(json.dumps(ref))
            bad['models']['IFM1']['terms'].reverse()
            analyze(self.sections,dict(settings(),method='frozen',reference=bad))
        dl=self.ws.dispatch(dict(action="export",mode="all"))['download']
        with zipfile.ZipFile(self.ws.files[dl]) as z:
            self.assertIn("immunoscore/2/reference.json",z.namelist())

    def test_missing_and_unavailable_gates(self):
        with self.assertRaisesRegex(ValueError,'at least two'):
            analyze(self.sections[:1],settings())
        self.sections[0].df.loc[1,'CD3ep']=np.nan
        with self.assertRaisesRegex(ValueError,"missing"):
            self.ws.dispatch(dict(action="ifm",settings=settings()))
        self.assertFalse(self.ws.ifm)
        self.assertNotIn("IFM_Region",self.sections[-1].df)

    def test_matrix(self):
        df=pd.DataFrame(dict(cell=['A','A','B','A'],X=[1,2,0,np.nan]))
        d=bubble_matrix(df,dict(group='cell',markers=['X'],positive_cutoff=1))
        self.assertEqual(d.n.tolist(),[2,1])
        self.assertEqual(d.fraction.tolist(),[.5,0])
        self.assertEqual(d['mean'].tolist(),[1.5,0])

    def test_summary_and_export(self):
        raw=b"label,effect,q,low,high,other\nA,-.1,.02,-.3,.2,not-for-plot\nB,.15,.4,.02,.2,n\n"
        obj=self.ws.dispatch(dict(action="summary",file=dict(name='summary.csv',data=base64.b64encode(raw).decode())))
        plans=[dict(id=self.sections[0].meta['id'],spec=dict(kind=kind,effect='effect', label='label',
                     p='q',low='low',high='high',source_kind='summary',summary_rows=obj['rows']))
               for kind in ('volcano','forest')]
        dl=self.ws.dispatch(dict(action='figure',panels=plans,style=dict(formats=['pdf'],source_data=False)))['download']
        with zipfile.ZipFile(self.ws.files[dl]) as z:
            self.assertIn("figure.pdf",z.namelist())
            for file in ('recipe.json','figure.json'):
                self.assertNotIn(b"not-for-plot",z.read(file))
