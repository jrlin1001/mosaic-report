"""Synthetic Mosaic Data v1.7 exports plus a public Exemplar-001 check."""
import io
import json
import math
from pathlib import Path
import unittest

import numpy as np
from openpyxl import Workbook

from mosaic_gates import apply_gates, read_thresholds, threshold_slides
from tables import read_table
from workspace import Section


def make_section(raw=b"CellID,A,B\n4,2,1\n8,1,3\n10,0,0\n19,,0\n"):
    return Section(read_table(raw, 'cells.csv'), dict(slideName='001'))


def rules(gates, **meta):
    return 'gates.json', json.dumps(dict(version=1, gates=gates, **meta)).encode()


class MosaicGates(unittest.TestCase):
    def test_applied_json_and_review_keys(self):
        s = make_section()
        items = [dict(pair=['A', 'B']), dict(marker='A', threshold=1, scale='ln'),
                 dict(marker='B', threshold=0, scale='cycif', op='>')]
        g = apply_gates(s, rules(items, approved=['B', 'ApBp'], locks=['A']))
        self.assertEqual(g['gates'], ['ApBp', 'Ap', 'Bp'])
        self.assertTrue(g['warnings'])
        self.assertEqual(s.rules['locks'], ['Ap'])
        self.assertEqual(s.rules['approved'], ['Bp', 'ApBp'])
        self.assertEqual(s.rules['gates'], items)
        np.testing.assert_equal(s.df.ApBp.values, [0, 1, 0, np.nan])
        with self.assertRaisesRegex(ValueError, 'locked'):
            s.gates(dict(gates=[dict(marker='A', threshold=2)]), True)

    def test_no_rules_required_for_supplied_calls(self):
        s = make_section(b'CellID,CD3p,CD8p,CD3pCD8p,ROI_Keep,Group,QC_Pass,UMAP\n'
                         b'7,true,1,1,1,0,1,0\n44,false,0,0,1,1,0,1\n88,NA,1,,0,1,1,1\n')
        g = apply_gates(s)
        self.assertEqual(g['gates'], ['CD3p','CD8p','CD3pCD8p'])
        self.assertEqual(s.rules['gates'], [])
        np.testing.assert_equal(s.df.CD3p.values, [1, 0, np.nan])
        np.testing.assert_equal(s.df.CD3pCD8p.values, [1, 0, np.nan])

    def test_preserve_matching_calls_reject_any_conflict(self):
        s = make_section(b'CellID,A,B,Ap,Bp\n1,1,4,1,1\n2,0,3,0,1\n')
        before = s.df.copy()
        bad = rules([dict(pair=['A','B']), dict(marker='A', threshold=2, replace=True)])
        with self.assertRaisesRegex(ValueError,'disagree'):
            apply_gates(s,bad)
        self.assertTrue(s.df.equals(before))
        self.assertEqual(s.rules['gates'], [])
        ok = rules([dict(marker='A', threshold=1), dict(pair=['A','B'])], locks=['Ap'])
        apply_gates(s,ok)
        self.assertEqual(s.rules['locks'],['Ap'])
        self.assertEqual(s.df.ApBp.tolist(), [1,0])
        self.assertTrue(s.df[list(before)].equals(before))

    def test_csv_exact_match_and_scale(self):
        table = ('gateTable.csv', b'"slideName","A","B"\r\n"001","0",""\r\n"1","NaN","0"\r\n')
        self.assertEqual(threshold_slides(table), ['001','1'])
        s = make_section()
        out = apply_gates(s, thresholds=table)
        self.assertTrue(out['warnings'])
        np.testing.assert_equal(s.df.Ap.values, [1,0,0,np.nan])
        self.assertNotIn('Bp',s.df)
        s = make_section()
        apply_gates(s,thresholds=read_thresholds(table,'ln'),slide='1')
        self.assertEqual(s.df.Bp.tolist(),[1,1,0,0])
        self.assertNotIn('Ap',s.df)
        with self.assertRaisesRegex(ValueError,'exact'):
            apply_gates(make_section(),thresholds=table,slide='other')

    def test_xlsx_cutoff_and_no_formulas(self):
        book = Workbook()
        sheet = book.create_sheet('gating')
        sheet.append(['slideName','A','B'])
        sheet.append(['001', 0, -1])
        sheet.append(['002', 1, None])
        raw = io.BytesIO()
        book.save(raw)
        s = make_section()
        file = ('gateTable.xlsx',raw.getvalue())
        self.assertEqual(threshold_slides(file),['001','002'])
        apply_gates(s,thresholds=file,scale='raw')
        np.testing.assert_equal(s.df.Ap.values,[1,1,1,np.nan])
        self.assertEqual(s.df.Bp.tolist(),[1,1,1,1])
        sheet['B2'] = '=1+2'
        raw = io.BytesIO()
        book.save(raw)
        with self.assertRaises(ValueError):
            apply_gates(make_section(),thresholds=('g.xlsx',raw.getvalue()),scale='raw')

    def test_scan_precedes_scale_selection(self):
        t = ("gateTable.csv",b"slideName,A\nSlide-A,1500\nSlide-B,0\n")
        self.assertEqual(threshold_slides(t),["Slide-A","Slide-B"])
        s = make_section()
        apply_gates(s,thresholds=t,slide="Slide-A",scale="raw")
        np.testing.assert_equal(s.df.Ap.values,[0,0,0,np.nan])

    def test_mixed_sources_and_rounded_log_thresholds(self):
        s = make_section()
        shared = ('gateTable.csv',f'slideName,A,B\n001,{math.log(2)},0'.encode())
        spec = rules([dict(pair=['A','B']),dict(marker='A',threshold=2)])
        with self.assertRaisesRegex(ValueError,'disagree'):
            apply_gates(s,spec,shared)
        apply_gates(s,spec,shared,scale='ln')
        np.testing.assert_equal(s.df.ApBp.values,[1,0,0,np.nan])
        self.assertEqual(len(s.rules['gates']),3)

    def test_unusable_sidecars(self):
        for malformed in [b'slideName,A\n001,1\n001,2', b'slideName,A\n001,x',
                          b'slideName,B,B\n001,1,2', b'slideName,B\n001,inf']:
            with self.assertRaises(ValueError):
                apply_gates(make_section(),thresholds=('x.csv',malformed))
        for doc in [dict(version=2,gates=[]),dict(gates=[],approved=['NoSuchGate']),
                    dict(gates=[dict(pair=[[],[]])]),dict(gates=[dict(marker='B',threshold=3)],locks='B')]:
            with self.assertRaises(ValueError):
                apply_gates(make_section(),rules=('gates.json',json.dumps(doc).encode()))

    def test_public_exemplar_export(self):
        demo = Path(__file__).resolve().parents[1] / 'demo'
        data = read_table((demo/'Exemplar-001.csv').read_bytes(),'Mosaic-Data-cells.csv')
        s = Section(data,dict(slideName='Exemplar-001'))
        gates = apply_gates(s, ('gates.json',(demo/'Exemplar-001.gates.json').read_bytes()))
        self.assertEqual(gates['gates'],['CD45p','ECADp','CD45pECADp'])
        self.assertEqual(s.df[gates['gates']].sum().tolist(),[2198,5907,510])
        self.assertEqual(len(s.df),10991)
