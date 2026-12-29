"""Run the real batch through measurement, patient and direct download code."""
import csv
import json
import zipfile
from unittest.mock import patch
from tests import test_mosaic_batch as fixtures
from tests.test_mosaic_batch import NATIVE, QC, CELLS
from tests.test_report import dummy
import unittest


class BatchReport(unittest.TestCase):
    setUp=fixtures.MosaicBatch.setUp
    stage=fixtures.MosaicBatch.stage
    send=fixtures.MosaicBatch.send
    begin=fixtures.MosaicBatch.begin
    put=fixtures.MosaicBatch.put

    def test_unrelated_named_qc_and_selected_rows(self):
        for name in ['B-qc.csv','different/Mosaic-Data-QC.csv']:
            s=self.stage({'A-cells.csv':CELLS,name:QC})
            self.assertFalse(s['rows'][0]['qc'])
            with self.assertRaisesRegex(ValueError,'auxiliary'):self.send('load',slide_patient=True)
        with self.assertRaises(ValueError):
            self.stage({'Mosaic-Data-selection.csv':CELLS,'manifest.csv':b'path,patient\nMosaic-Data-selection.csv,P1'})
        with self.assertRaisesRegex(ValueError,'ZIP'):
            self.stage({'input.zip':b'not a zip file'})

    @patch('cohort_pdf.render',side_effect=dummy)
    def test_roi_coding_downloads_and_mismatched_gates(self,render):
        self.stage({**NATIVE,'manifest.csv':b'path,patient,slideName,batch\nMosaic-Data-cells.csv,PrivateName,PrivateSlide,PrivateBatch'})
        self.send("load")
        s=self.ws.dispatch(dict(action="cohort_inspect",kind="cells"))
        self.assertEqual(s["mosaic"]["passed"],1)
        self.assertEqual(s["mosaic"]["areas"],2)
        opts=dict(mode='descriptive',markers=s['gates'],roi='Mosaic ROI union',qc=False)
        def run(**kw):
            return self.ws.dispatch(dict(action='cohort_run',token=s['token'],settings={**opts,**kw}))
        first=run()
        def table(r,name):
            item=next(t for t in r['tables'] if t['name']==name)
            with self.ws.files[item["download"]].open(encoding='utf-8-sig') as f:
                return list(csv.DictReader(f))
        self.assertEqual([row['members'] for row in table(first,'roi_summary.csv')],['2','2','3'])
        self.assertEqual([row['eligible_members'] for row in table(first,'roi_summary.csv')],['2','2','3'])
        filtered=run(qc=True,roi=s["mosaic"]["rois"][1]["value"])
        self.assertEqual([row['eligible_members'] for row in table(filtered,'roi_summary.csv')],['1','0','1'])
        self.assertEqual(table(filtered,'batch_qc.csv')[0]['eligible'],'1')
        self.assertEqual(table(first,'batch_qc.csv')[0]['eligible'],'3')
        self.assertEqual(table(filtered,'gate_summary.csv')[0]['locked'],'1')
        with zipfile.ZipFile(self.ws.files[filtered['data']['download']]) as z:
            for item in filtered['tables']:
                self.assertEqual(z.read(item['name']),self.ws.files[item['download']].read_bytes())
            combined=b' '.join(z.read(n) for n in z.namelist())+json.dumps(render.call_args.args[0]).encode()
            for label in [b'Private',b'ROI_Core',b'ROI_Margin',b'Area high',b'QC_Reason']:
                self.assertNotIn(label,combined)
        self.assertEqual(len(filtered["tables"]),10)
        self.assertTrue(table(filtered,"exclusions.csv"))

    @patch('cohort_pdf.render',side_effect=dummy)
    def test_missing_calls_do_not_drop_entire_sections(self,render):
        self.stage({'Mosaic-Data-cells.csv':b'CellID,CD8p\n1,1\n2,0\n3,\n'})
        self.send('load',slide_patient=True)
        s=self.ws.dispatch(dict(action='cohort_inspect',kind='cells'))
        self.assertIn('CD8p',s['gates'])
        r=self.ws.dispatch(dict(action='cohort_run',token=s['token'],settings=dict(mode='descriptive',markers=['CD8p'])))
        self.assertEqual(render.call_args.args[0]['results'][0]['a'],50)
        data=next(x for x in r['tables'] if x['name']=='measurements.csv')
        with self.ws.files[data["download"]].open(encoding='utf-8-sig') as f:
            self.assertEqual(next(csv.DictReader(f))["denominator"],'2')
