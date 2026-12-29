"""Checks for publication export. Run via unittest discovery from the project root."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

from figures import export_figure


class Figures(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)
        self.df = pd.DataFrame(dict(CellID=['001','002','003','004'], x=[1,2,3,4], y=[4,2,1,3],
                                    intensity=[100, 200, 300, 800], gate=[0,1,1,0], region=[1,2,3,4],
                                    patient=['A','A','A','B'], group=['G','G','G','G']))
        self.meta = dict(x='x', y='y', um_per_unit=.65, section='Example')
        self.cfg = dict(cols=2, width_mm=101.6, height_mm=76.2, dpi=300, transparent=True)

    def export(self, specs, **opts):
        return export_figure([(self.df, self.meta, spec) for spec in specs],
                             {**self.cfg, **opts}, self.out)

    def test_publication_files(self):
        original = self.df.copy()
        spec = dict(kind='scatter', x='intensity', y='x', gate_x=150, color='group', log='asinh')
        files = self.export([spec, spec])
        self.assertTrue(all(p.is_file() for p in files))
        pdf = (self.out / 'figure.pdf').read_bytes()
        self.assertIn(b'/FontFile2', pdf)
        self.assertNotIn(b'/Subtype /Type3', pdf)
        for fmt in ['jpg','png']:
            with Image.open(self.out / ('figure.'+fmt)) as im:
                self.assertEqual(im.size, (1200,900))
                self.assertEqual(im.getpixel((0,0))[-1], 0 if fmt == 'png' else 255)
                self.assertAlmostEqual(im.info['dpi'][0], 300, delta=.1)
        src = pd.read_csv(self.out / 'figure-A.csv', dtype=str)
        self.assertListEqual(src.CellID.tolist(), self.df.CellID.tolist())
        data = json.loads((self.out / 'figure.json').read_text())
        self.assertEqual(data['panels'][0]['spec']['gate_x'], 150)
        self.assertEqual(data['panels'][0]['xlim'], data['panels'][1]['xlim'])
        pd.testing.assert_frame_equal(original, self.df)

    def test_maps(self):
        specs = []
        for i in range(1,15):
            marker = 'intensity' if i in (1,7) else 'region' if i in (4,5,6,9,12) else 'gate'
            specs.append(dict(kind='map', mode=i, marker=marker, roi='gate'))
        self.export(specs, width_mm=270, height_mm=245, cols=4, dpi=96, formats=['png'])
        recipe = json.loads((self.out / 'figure.json').read_text())
        self.assertEqual(len(recipe['panels']), 14)
        for p in recipe['panels']:
            self.assertGreater(p['bar_um'], 0)
            self.assertGreater(p['ylim'][0], p['ylim'][1])
        with self.assertRaises(ValueError):
            self.export([dict(kind='map', mode=8, marker='intensity')])

    def test_patient_aggregation(self):
        self.export([dict(kind=kind, marker='intensity', group='group', patient='patient')
                     for kind in ('bar','box')], formats=['png'], dpi=600, width_mm=76.2, height_mm=50.8)
        for name in 'AB':
            means = pd.read_csv(self.out / f'figure-{name}-summary.csv')
            self.assertEqual(means.value.tolist(), [200.,800.])
        with Image.open(self.out/'figure.png') as im:
            self.assertEqual(im.size, (1800,1200))

    def test_analytic_panels(self):
        path = self.out / 'topic_weights.csv'
        pd.DataFrame({'feature':['a','b'], 'topic_1':[.25,.75]}).to_csv(path, index=False)
        plots = [dict(kind='topics', topic_weights=path), dict(kind='words', topic_weights=path),
                 dict(kind='hist', marker='intensity', group='patient'),
                 dict(kind='density', x='intensity', y='y'),
                 dict(kind='heatmap', group='patient', markers=['intensity','gate']),
                 dict(kind='embedding', x='x', y='y', color='group')]
        self.export(plots, cols=3, width_mm=220, height_mm=150, dpi=100, formats=['pdf'])
        hist = pd.read_csv(self.out / 'figure-C-summary.csv')
        self.assertEqual(hist.n_A.sum(), 3)
        self.assertEqual(hist.n_B.sum(), 1)
        matrix = pd.read_csv(self.out / 'figure-E-summary.csv')
        np.testing.assert_allclose(matrix.intensity, [200.,800.])

    def test_invalid_requests(self):
        with self.assertRaises(ValueError):
            self.export([dict(kind='hist', marker='missing')])
        with self.assertRaises(ValueError):
            self.export([dict(kind='scatter', x='x', y='x')], formats=['exe'])
        with self.assertRaises(ValueError):
            export_figure([(self.df,self.meta,dict(kind='map'))], self.cfg, self.out, '../target')


if __name__ == '__main__':
    unittest.main()
