"""Rendering tests use entirely synthetic aggregates and no input files."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

import cohort_pdf as pdf


def row(feature='gate:CD8p', scope='Whole', **updates):
    r = dict(set='All', scope=scope, feature=feature, na=2, nb=2, a=2, b=3,
             effect=-1, low=-2, high=0, ratio=2/3, p=.04, q=.08,
             values_a=[1, 3], values_b=[2, 4])
    r.update(updates)
    return r


def report(**options):
    cfg = dict(mode='groups', primary='All', a='Group A', b='Group B',
               counts=[dict(group=group, patients=2, samples=3, slides=3, cells=400)
                       for group in ['Group A','Group B']],
               regions=[dict(scope='Whole', slides=6, cells=800)],
               results=[row()], patients=[dict(patient='PRIVATE_CODE')],
               filenames=['PRIVATE_FILE.csv'])
    cfg.update(options)
    return cfg


def strings(page):
    return [artist.get_text() for artist in page.fig.texts]


class CohortPdfTests(unittest.TestCase):
    def test_pdf_previews_and_print_exports(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp)/'charts'
            pages = pdf.render(report(), dest, figures=True)
            self.assertEqual(pages, [dest/f'preview-{i}.png' for i in range(1,4)])
            for path in pages:
                with Image.open(path) as im:
                    self.assertEqual(im.format, 'PNG')
                    im.verify()
            base = dest/'figures'/'plate-03'
            for path in [base.with_suffix('.pdf'), dest/'report.pdf']:
                content = path.read_bytes()
                self.assertTrue(content.startswith(b'%PDF-'))
                self.assertIn(b'/FontFile2',content)
            for ext in ['png','jpg']:
                with Image.open(base.with_suffix('.'+ext)) as im:
                    self.assertEqual(im.size, (2550,3300))
                    self.assertAlmostEqual(im.info['dpi'][0], 300, delta=.2)
                    im.verify()

    def test_full_template_and_no_identifiers(self):
        data = report(
            results=[row(key) for key in ['gate:X','double:XpYp','mean:CD8','ifm:IFM1',
                                          'topic:Topic 1','pair:X|Y','graph:Y|X']]
                    +[row('gate:X',set='Source A',effect=1)],
            weights=dict(markers=['Xp','Yp'],matrix=[[.8],[.2]]),
            batches=[dict(batch='Batch A',group='Group A',slides=4,cells=100)],
            changes=['One new feature.'], methods=['Synthetic data.'], volcano=True)
        labels = []
        for page in pdf._pages(data):
            labels.extend(strings(page))
            page.fig.clear()
        for name in [*pdf._TITLES.values(),'Topic weights','Source comparison',
                     'Batch balance','Analysis methods','Eligible patients and mean scores',
                     'Smallest adjusted p values','* X']:
            self.assertIn(name,labels)
        self.assertNotIn('PRIVATE', ' '.join(labels))

    def test_descriptive_missing_values(self):
        data = report(mode='descriptive', a='All', b='', volcano=True,
                      results=[row('pair:A|B',q=None,effect=None),
                               row('gate:X',q=None,a=None,effect=None,values_a=[],values_b=[])])
        pages = list(pdf._pages(data))
        self.assertEqual(len(pages),4)
        self.assertIn('Mean patient score',strings(pages[3]))
        self.assertIn('Mean',strings(pages[2]))
        self.assertNotIn('Effect',strings(pages[2]))

    def test_pagination_and_validation(self):
        rows = [row('gate:Gate'+str(i),s) for i in range(18)
                for s in ('Whole','InsideROI','OutsideROI','CT')]
        self.assertEqual(sum(1 for _ in pdf._forests(report(),rows,'gate')),4)
        self.assertEqual(sum(1 for _ in pdf._qc(report(warnings=['Repeated test.']*60))),3)
        with self.assertRaisesRegex(ValueError,'weights'):
            list(pdf._weights(dict(markers=['A','B'],matrix=[[1]])))


if __name__ == '__main__':
    unittest.main()
