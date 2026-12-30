"""Compare one-slide and overlapping ROI pages with direct source counts."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

import profile_report
from workspace import Section, Workspace


def sample():
    return Section(pd.DataFrame({
        'CellID': range(1, 7), 'CD8p': [1, 0, None, 1, 0, 1],
        'CD8': [120., 0., None, 80., 95., 55.], 'QC_Pass': [1, 1, 1, 1, 1, 0],
        'Region': [1, 1, 2, 2, 2, 0], 'Local_123': [1, 1, 1, 0, 0, 0],
        'Local_456': [0, 1, 0, 1, 0, 1],
        'Phenotype': ['PrivateClass', 'Other', 'Other', 'Other', None, 'PrivateClass'],
    }), dict(slideName='PrivateSlide', patient='PrivatePatient'))


def settings():
    return dict(mode="roi", qc=True, focus="CD8p", markers=["CD8p", "CD8"],
                rois=[dict(column="Local_123", value=None, label="ROI 1"),
                      dict(column="Local_456", value=None, label="ROI 2")])


class Profile(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir=Path(tmp.name)

    def read(self, name):
        with (self.dir / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    def run_profile(self, s, cfg):
        blocks, warnings = profile_report.build(s, cfg, self.dir)
        self.assertEqual(blocks[0]['key'], 'overview')
        self.assertEqual(blocks[-1]['key'], 'methods')
        for block in blocks:
            self.assertTrue(block["pages"])
            for page in block["pages"]:
                self.addCleanup(page.fig.clear)
        return blocks, warnings

    def test_exemplar_single_section(self):
        ws=Workspace(self.dir)
        ws.load(dict(copies=3))
        s=next(iter(ws.sections.values()))
        blocks, _ = self.run_profile(s, dict(mode="slide", markers=['CD45p', 'ECADp', 'CD45pECADp']))
        self.assertEqual(self.read('region_counts')[0]['cells'], '10991')
        self.assertEqual(len(self.read('region_counts')), 1)
        calls={r['marker']:r for r in self.read('measurements')}
        self.assertEqual(calls['CD45p']['positive'], '2198')
        self.assertEqual(calls['CD45pECADp']['positive'], '510')
        self.assertAlmostEqual(float(calls['CD45p']['value']), 219800 / 10991)
        self.assertNotIn('roi_contrasts.csv', [p.name for p in self.dir.iterdir()])
        self.assertTrue(blocks[0]['pages'][0].fig.axes)
        self.assertEqual(sum(int(r['cells']) for r in self.read('composition')), 10991)

    def test_exemplar_roi_comparison(self):
        ws=Workspace(self.dir)
        ws.load(dict(copies=1))
        s=next(iter(ws.sections.values()))
        names=[c for c in s.df if c.startswith('ROI_')]
        rois=[dict(column=n, label=f'ROI {i}') for i,n in enumerate(names, 1)]
        blocks, warnings=self.run_profile(s,dict(mode="roi", rois=rois,
                                         markers=['CD45p','ECADp','CD45pECADp','CD45']))
        self.assertEqual([int(r['eligible']) for r in self.read('region_counts')],
                         [406,221,451,513,1492,9499,10991])
        self.assertTrue(any('99 cells' in msg for msg in warnings))
        delta=self.read("roi_contrasts")[0]
        self.assertAlmostEqual(float(delta['difference']), 100*(306/406 - 7/221))
        self.assertEqual(delta['unit'], 'percentage points')
        self.assertFalse({'q','p','low','high'} & set(delta))
        self.assertEqual([b['key'] for b in blocks], ['overview','markers','composition','methods'])

    def test_missing_qc_and_privacy(self):
        s, cfg = sample(), settings()
        before=s.df.copy()
        blocks,warnings=self.run_profile(s, cfg)
        pd.testing.assert_frame_equal(s.df, before)
        self.assertTrue(any('missing' in msg for msg in warnings))
        self.assertTrue(any('overlap' in msg.lower() or 'multiple ROIs' in msg for msg in warnings))
        self.assertTrue(any('coordinates' in msg for msg in warnings))
        r={a['region']:a for a in self.read('measurements') if a['marker']=='CD8p'}
        self.assertEqual(r['ROI 1']['eligible'], '3')
        self.assertEqual(r['ROI 1']['measured'], '2')
        self.assertEqual(r['ROI 1']['positive'], '1')
        self.assertEqual(r['ROI union']['eligible'], '4')
        self.assertEqual(r['Whole slide']['eligible'], '5')
        self.assertEqual(r['Whole slide']['measured'], '4')
        self.assertEqual(self.read('roi_contrasts')[1]['unit'],'raw')
        csv_text=' '.join(p.read_text(encoding='utf-8-sig') for p in self.dir.glob('*.csv'))
        page_text=' '.join(t.get_text() for b in blocks for p in b['pages'] for t in p.fig.texts)
        for private in ('PrivateSlide','PrivatePatient','Local_123','Local_456','PrivateClass'):
            self.assertNotIn(private,csv_text+page_text)

    def test_category_mapping(self):
        cfg=settings()
        cfg['rois']=[dict(column="Region",value=str(i),label=f'ROI {i}') for i in (2,1)]
        self.run_profile(sample(), cfg)
        result=self.read('roi_contrasts')[0]
        self.assertEqual((result['region_a'],result['region_b']),('ROI 2','ROI 1'))
        self.assertEqual([r['eligible'] for r in self.read('region_counts')],['3','2','5','0','5'])

    def test_empty_roi_and_raw_units(self):
        cfg, s=settings(),sample()
        s.df["Local_123"]=0
        cfg['continuous']=['CD8p']
        self.run_profile(s,cfg)
        a=self.read("measurements")[0]
        self.assertEqual(a['value'],'')
        self.assertEqual(a['metric'],'mean')
        self.assertEqual(self.read("roi_contrasts")[0]['difference'],'')

    def test_invalid_roi_assignment(self):
        for field,v in [('label','Clinic 11'), ('label','ROI 2'),('column','Local_456')]:
            cfg=settings()
            cfg['rois'][0][field]=v
            with self.assertRaises(ValueError):
                profile_report.build(sample(),cfg,self.dir)
        with self.assertRaises(ValueError):
            profile_report.build(sample(),dict(settings(),markers=['CellID']),self.dir)
        for qc in (None,0,2):
            s=sample()
            s.df['QC_Pass']=qc
            with self.assertRaises(ValueError):
                profile_report.build(s,settings(),self.dir)

    def test_wide_panel_pagination(self):
        cfg, s=settings(),sample()
        for i in range(18):
            s.df[f'M{i}']=i
            cfg['markers'].append(f'M{i}')
        for i in range(3,10):
            s.df[f'R{i}']=s.df.CellID.eq(i % 5)
            cfg['rois'].append(dict(column=f'R{i}',label=f'ROI {i}'))
        blocks,_=self.run_profile(s,cfg)
        self.assertEqual(len(self.read('measurements')),12*20)
        self.assertGreaterEqual(len(blocks[1]['pages']),4)
