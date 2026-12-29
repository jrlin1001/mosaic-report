"""Checks for scientific result panels, axis semantics and source conservation."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from figures import _Panel, _decorate, _DEFAULTS, export_figure


class ResultFigures(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)
        self.data = pd.DataFrame({
            'CellID':['001','002','003','004','005'], 'name':['A','B','C','D','E'],
            'estimate':[-2.,1.,.3,.9,np.nan], 'q':[0., .05, .001, .9, np.nan],
            'lo':[-2.5,.6,0.,.7,np.nan], 'hi':[-1.,1.4,.5,1.2,np.nan],
            'type':['CD8','CD8','CD4','CD4','CD4'], 'marker':['PD1','Ki67','PD1','Ki67','CD45'],
            'fraction':[.0,.25,.5,1.,np.nan], 'unrelated':['private']*5})
        self.volcano = dict(kind='volcano', label='name', p='q', effect='estimate', threshold=.5)
        self.forest = dict(kind='forest', label='name', effect='estimate', low='lo', high='hi')
        self.bubble = dict(kind='bubble', x='marker', y='type', size='fraction', color='estimate')

    def export(self, *specs, data=None, **opts):
        frame = self.data if data is None else data
        style = dict(width_mm=180, height_mm=157, dpi=110, formats=['png'])
        export_figure([(frame, {}, s) for s in specs], {**style, **opts}, self.out)
        return json.loads((self.out / 'figure.json').read_text(encoding='utf8'))['panels']

    def test_signed_volcano_and_input_preservation(self):
        original = self.data.copy()
        a, b, c = self.export(self.volcano, self.forest, self.bubble, formats=['png','jpg','pdf'])
        self.assertEqual((a['higher'], a['lower'], a['zero_p'],a['omitted_rows']), (1,1,1,1))
        self.assertEqual(a['ylabel'], '−log10(q)')
        self.assertEqual(a['labels'], ['A','B'])
        self.assertEqual(a['zero_display_y'], 4.)
        raw = pd.read_csv(self.out / a['source_file'], dtype={'CellID':str})
        self.assertEqual(raw.loc[0,'q'], 0)
        self.assertListEqual(raw.CellID.tolist(), original.CellID.tolist())
        self.assertNotIn('unrelated', raw)
        plot = pd.read_csv(self.out / a['summary_file'])
        self.assertTrue(np.isfinite(plot.display_neg_log10).all())
        self.assertEqual(plot.direction.tolist(), ['lower','higher','below cutoff','below cutoff'])
        self.assertEqual(b['null'], 0)
        self.assertTrue(c['categorical_x'] and c['categorical_y'])
        self.assertEqual(c['zero_size'],1)
        self.assertEqual(c['color_range'],[-2.,1.])
        self.assertIn(b'/FontFile2',(self.out/'figure.pdf').read_bytes())
        pd.testing.assert_frame_equal(original,self.data)

    def test_censored_volcano_and_cutoff(self):
        frame = self.data.assign(q=0.)
        panel, = self.export({**self.volcano,'top_n':1}, data=frame)
        self.assertEqual(panel['labels'],['A'])
        self.assertAlmostEqual(panel['zero_display_y'],1-np.log10(.05))
        frame.loc[1,'q'] = 1e-310
        panel, = self.export({**self.volcano,'top_n':0}, data=frame)
        self.assertEqual(panel['labels'],[])
        self.assertAlmostEqual(panel['zero_display_y'],311)

    def test_ratio_reference_and_axes(self):
        data=self.data.iloc[[1,3]]
        spec=dict(self.forest, log_ratio=True, null=1., xlabel='Hazard ratio')
        panel, = self.export(spec, data=data)
        self.assertEqual(panel['null'], 1)
        self.assertTrue(panel['log_ratio'])
        self.assertEqual(panel['xlabel'], 'Hazard ratio')
        self.assertTrue(0 < panel['xlim'][0] < .6 < 1.4 < panel['xlim'][1])

    def test_percentile_interval_can_exclude_the_estimate(self):
        data=self.data.iloc[:2].copy()
        data['lo']=[-1.8,.4]
        data['hi']=[-1.1,.9]
        panel, = self.export(self.forest, data=data)
        self.assertEqual(panel['outside_interval'],2)
        self.assertTrue(panel['xlim'][0] < -2 < 1 < panel['xlim'][1])
        saved = pd.read_csv(self.out / panel['source_file'])
        pd.testing.assert_frame_equal(saved[['estimate','lo','hi']],data[['estimate','lo','hi']])

    def test_bubble_summary_source_includes_counts(self):
        frame=self.data.assign(n=[10,8,4,1,0],positive=[0,2,2,1,0])
        spec=dict(self.bubble,source_kind='matrix')
        panel, = self.export(spec,data=frame)
        saved = pd.read_csv(self.out / panel['source_file'])
        self.assertTrue({'marker','type','n','positive','fraction','estimate'} <= set(saved))
        self.assertNotIn('unrelated',saved)
        self.assertEqual(saved.n.tolist(),frame.n.tolist())

    def test_bubble_area_and_shared_scale(self):
        fig=Figure(figsize=(7.5,4),layout='constrained')
        FigureCanvasAgg(fig)
        panels=[]
        spec=dict(self.bubble, x='estimate',y='marker',dot_size=12)
        for i, df in enumerate([self.data.iloc[:3],self.data.iloc[3:]]):
            panel=_Panel(fig.add_subplot(1,2,i+1),df,{},spec)
            panel.draw()
            panels.append(panel)
        _decorate(fig,panels,_DEFAULTS,2)
        self.assertFalse(panels[0].info['categorical_x'])
        self.assertTrue(panels[0].info['categorical_y'])
        np.testing.assert_allclose(panels[0].bubbles.get_sizes(),[0,36,72])
        np.testing.assert_allclose(panels[1].bubbles.get_sizes(),[144])
        self.assertEqual(panels[0].info['color_range'],panels[1].info['color_range'])
        fig.clear()

    def test_invalid_measurements(self):
        for spec, changes in [
            (self.volcano,dict(q=-.001)), (self.volcano,dict(q=1.001)),
            ({**self.volcano,'alpha':0},{}), ({**self.volcano,'threshold':-1},{}),
            (self.forest,dict(lo=2)), (self.forest,dict(hi=-5)),
            ({**self.forest,'log_ratio':True},{}), (self.bubble,dict(fraction=-1)),
            (self.bubble,dict(fraction=0)), (self.bubble,dict(estimate='word')),
            ({**self.bubble,'y_type':'numeric'},{}),
        ]:
            with self.subTest(spec=spec,changes=changes),self.assertRaises(ValueError):
                self.export(spec,data=self.data.assign(**changes))


if __name__=='__main__':
    unittest.main()
