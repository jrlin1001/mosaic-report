"""End-to-end section checks using the Mosaic Data v1.7 export schemas."""
import json
from pathlib import Path
import unittest

import numpy as np
import pandas as pd

from mosaic_regions import apply_regions
import tables
from workspace import Section


DEMO = Path(__file__).resolve().parents[1] / "demo"
MEMBER = ('Mosaic-Data-ROI-membership.csv',
          b'CellID,"ROI_Tumor, core","ROI_Fold"\r\n12,1,1\r\n15,0,0\r\n9,1,0')
QC = ('Mosaic-Data-QC.csv',
      b'CellID,QC_Area,QC_DNA,QC_Cycle,QC_ROI,QC_Pass,QC_Status,QC_Reason\r\n'
      b'15,1,,,1,1,Pass,""\r\n9,0,,,1,0,Review,"Area missing"\r\n'
      b'12,1,,,0,0,Fail,"Excluded ROI: Fold, ""artifact"""')
GEO = ('Mosaic-Data-ROIs.csv',
       b'roi_id,waypoint,shape,name,category,color,ring,vertex,x,y,qc_role\n'
       b'1,1,Rectangle,"Tumor, core",A,#fff,0,0,0,0,include\n'
       b'1,1,Rectangle,"Tumor, core",A,#fff,0,1,1.75,2,include\n'
       b'2,1,Oval,Fold,B,#fff,0,0,1,0,exclude\n'
       b'2,1,Oval,Fold,B,#fff,0,1,1.9,1,exclude\n')


def section(**columns):
    return Section(pd.DataFrame(dict(CellID=[9, 12, 15], Xt=[0, 1, 1.5], Yt=[0, 0, 0],
                                     CD3ep=[0, 1, 1], **columns)), {"slideName":"Slide"})


class MosaicRegions(unittest.TestCase):
    def test_wide_membership_qc_and_geometry(self):
        s = section()
        info = apply_regions(s, MEMBER, GEO, QC)
        self.assertTrue(info["qc"])
        self.assertEqual(info["roi"], [
            dict(column="ROI_Tumor, core", name="Tumor, core", role="include"),
            dict(column="ROI_Fold", name="Fold", role="exclude")])
        self.assertEqual(s.df["ROI_Tumor, core"].tolist(), [1, 1, 0])
        self.assertEqual(s.df.ROI_Fold.tolist(), [0, 1, 0])
        self.assertEqual(s.df.QC_Pass.tolist(), [0, 0, 1])  # Exported QC beats implicit ROI checks.
        self.assertEqual(s.df.QC_Status.tolist(), ["Review", "Fail", "Pass"])
        self.assertEqual(s.df.QC_Area.tolist(), [0, 1, 1])
        self.assertEqual(s.df.QC_ROI.tolist(), [1, 0, 1])
        self.assertTrue(s.df.QC_DNA.isna().all())
        self.assertTrue(s.df.QC_Cycle.isna().all())
        self.assertEqual(s.df.QC_Reason.tolist(), ["Area missing", 'Excluded ROI: Fold, "artifact"', ""])
        self.assertEqual(s.df.CD3ep.tolist(), [0, 1, 1])
        self.assertTrue("QC_Reason" in s.source and "ROI_Fold" in s.source)
        self.assertEqual(info, apply_regions(s, MEMBER, GEO, QC))  # Matching merged columns are accepted.

    def test_roles_only_include_exclude_and_review(self):
        s = section()
        info = apply_regions(s, geometry=GEO)
        self.assertEqual(s.df.QC_Status.tolist(), ["Pass", "Fail", "Fail"])
        self.assertEqual(s.df.QC_Pass.tolist(), [1, 0, 0])
        self.assertTrue(info["warnings"])
        s = section()
        s.df.loc[2, "Xt"] = np.nan
        info = apply_regions(s, geometry=GEO)
        self.assertEqual(s.df.QC_Status.tolist(), ["Pass", "Fail", "Review"])
        self.assertNotIn("Fold", str(info["warnings"]))
        self.assertTrue(s.df.QC_Cycle.isna().all())

    def test_annotations_do_not_imply_qc(self):
        s = section()
        info = apply_regions(s, membership=MEMBER)
        self.assertFalse(info["qc"])
        self.assertNotIn("QC_Pass", s.df)
        self.assertEqual(len(info["roi"]), 2)
        self.assertTrue(all(r["role"] == "annotation" for r in info["roi"]))
        # No centroids are needed to import ID membership or QC roles.
        s = Section(pd.DataFrame({"CellID": [12, 9, 15]}), {"slideName": "Slide"})
        apply_regions(s, MEMBER, GEO)
        self.assertEqual(s.df.QC_Pass.tolist(), [0, 1, 0])
        with self.assertRaises(ValueError):
            apply_regions(Section(pd.DataFrame({"CellID": [12, 9, 15]}), {"slideName":"Other"}), geometry=GEO)

    def test_qupath_holes_and_annotation_only(self):
        item = {"type":"Feature","properties":{"objectType":"annotation","name":"Exclude"},
                "geometry":{"type":"Polygon","coordinates":[
                    [[0,0],[3,0],[3,3],[0,3],[0,0]],
                    [[1,0.2],[1.75,0.2],[1.75,2],[1,2],[1,0.2]]]}}
        point = {"type":"Feature", "properties":{"name":"Point","qcRole":"exclude"},
                 "geometry":{"type":"Point","coordinates":[1,1]}}
        s = section()
        info = apply_regions(s, geometry=("Mosaic-Data-ROIs.qupath.geojson",
                                         json.dumps([item, point]).encode()))
        self.assertEqual(s.df.ROI_Exclude.tolist(), [1,0,1])
        self.assertEqual(len(info["roi"]), 1)
        self.assertFalse(info["qc"])

    def test_inline_membership_and_qc(self):
        s = section(ROI_Core=[1,1,0], QC_Pass=[1,0,0], QC_Status=["Pass","Review","Fail"])
        info = apply_regions(s)
        self.assertTrue(info["qc"])
        self.assertEqual(info["roi"], [dict(column="ROI_Core", role="annotation", name="Core")])
        self.assertEqual(s.df.QC_Pass.tolist(), [1,0,0])
        no = section()
        self.assertEqual(apply_regions(no), dict(roi=[], qc=False, warnings=[]))

    def test_no_wrong_section_or_conflicting_calls(self):
        for key, changed in [
                ("membership", MEMBER[1].replace(b'15,0,0', b'99,0,0')),
                ("membership", MEMBER[1].replace(b'15,0,0', b'12,0,0')),
                ("membership", MEMBER[1].replace(b'9,1,0', b'9,1,2')),
                ("membership", MEMBER[1].replace(b'ROI_Fold', b'CD3ep')),
                ("qc", QC[1].replace(b'12,1', b'1,1')),
                ("qc", QC[1].replace(b'12,1', b'9,1')),
                ("qc", QC[1].replace(b'0,Review', b'1,Review')),
                ("qc", QC[1].replace(b'1,Pass', b'2,Pass')),
                ("qc", QC[1].replace(b'9,0', b'9,')),
                ("qc", QC[1].replace(b'15,1', b'15,0'))]:
            with self.subTest(key=key,changed=changed), self.assertRaises(ValueError):
                apply_regions(section(), **{key:("x.csv", changed)})
        for s in [section(ROI_Fold=[0,0,0]), section(roi_Fold=[0,1,0]), section(QC_Pass=[1,1,1])]:
            old = s.df.copy()
            with self.assertRaises(ValueError):
                apply_regions(s, membership=MEMBER, qc=QC)
            pd.testing.assert_frame_equal(old, s.df)
        with self.assertRaises(ValueError):
            apply_regions(section(), MEMBER, (GEO[0], GEO[1].replace(b'1.75', b'1.25')))

    def test_exemplar(self):
        path = DEMO / "Exemplar-001.csv"
        d = tables.read_table(path.read_bytes(), path.name)
        for ext in ("csv", "geojson"):
            f = DEMO / ("Exemplar-001-rois." + ext)
            s = Section(d, {"slideName":"Test"})
            info = apply_regions(s, geometry=(f.name, f.read_bytes()))
            values = s.df[[r["column"] for r in info["roi"]]]
            self.assertEqual(values.sum().tolist(), [406, 221, 451, 513])
            self.assertEqual(int(values.any(axis=1).sum()), 1492)
            self.assertEqual(int((values.iloc[:,0] & values.iloc[:,2]).sum()), 99)
            self.assertFalse(info["qc"])
