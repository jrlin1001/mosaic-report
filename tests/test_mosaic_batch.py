"""Exercise the session upload, scan, matching and atomic import of synthetic exports."""
import base64
import copy
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from mosaic_batch import Batch, dispatch
from workspace import Workspace


RAW = b'CellID,CD3,CD8,X_centroid,Y_centroid\n42,2,1,0,0\n7,1,4,1,0\n101,5,5,2,0\n'
CELLS = (b'"CellID","CD3","CD8","X_centroid","Y_centroid","CD3p"\r\n'
         b'"42","2","1","0","0","1"\r\n"7","1","4","1","0","0"\r\n'
         b'"101","5","5","2","0","1"')
RULES = json.dumps(dict(version=1, gates=[dict(marker="CD3", threshold=2),
                                        dict(marker="CD8", threshold=3),
                                        dict(pair=["CD3", "CD8"])],
                        locks=["CD3"], approved=["CD8"])).encode()
QC = (b'CellID,QC_Area,QC_DNA,QC_Cycle,QC_ROI,QC_Pass,QC_Status,QC_Reason\r\n'
      b'7,0,,,,0,Review,"Area missing"\r\n101,0,,,,0,Fail,"Area high"\r\n42,1,,,,1,Pass,""')
MEMBER = b'CellID,"ROI_Core","ROI_Margin"\r\n101,0,1\r\n42,1,0\r\n7,1,1'
GEO = (b'roi_id,shape,name,ring,vertex,x,y,qc_role\n'
       b'1,Rectangle,Core,0,0,0,0,include\n1,Rectangle,Core,0,1,2,1,include\n'
       b'2,Rectangle,Margin,0,0,1,0,annotation\n2,Rectangle,Margin,0,1,3,1,annotation\n')
NATIVE = {"Mosaic-Data-cells.csv":CELLS, "gates.json":RULES, "Mosaic-Data-QC.csv":QC,
          "Mosaic-Data-ROI-membership.csv":MEMBER, "Mosaic-Data-ROIs.csv":GEO}


def archived(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name,data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


class MosaicBatch(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.ws = Workspace(Path(folder.name))

    def send(self, action, **args):
        return dispatch(self.ws, dict(action="mosaic_"+action, token=getattr(self, "token", ""), **args))

    def begin(self):
        self.token = self.send("begin")["token"]
        self.assertIsInstance(self.ws.mosaic_batch, Batch)

    def put(self, name, data, offset=0):
        self.send("chunk", name=name, data=base64.b64encode(data).decode(), offset=offset)

    def stage(self, files):
        self.begin()
        for name,data in files.items():
            cut = min(len(data)-1, 17)
            self.put(name, data[:cut])
            self.put(name, data[cut:], cut)
        return self.send("scan")

    def test_zipped_native_exports_with_manifest_and_unchanged_measurements(self):
        files = {"Study/S01/"+name:raw for name,raw in NATIVE.items()}
        files["Study/manifest.csv"] = (
            b'path,slide_id,patient_id,sample_id,visit,group,section,um_per_unit\n'
            b'S01/Mosaic-Data-cells.csv,001,P001,M01,Baseline,A,core1,0.65\n')
        files["Study/S01/preview.jpg"] = b"not a table"
        scan = self.stage({"study.zip":archived(files)})
        self.assertEqual(len(scan["rows"]),1)
        row = scan["rows"][0]
        for key in ("rules","geometry","membership","qc"):
            self.assertTrue(row[key].startswith("study/Study/S01/"))
        staging = self.ws.mosaic_batch.root
        response = self.send("load",rows=scan["rows"])
        self.assertFalse(staging.exists())
        self.assertIsNone(self.ws.mosaic_batch)
        s = self.ws.sections[response["active"]]
        self.assertEqual([s.meta[k] for k in ("slideName","patient","sample","timepoint","section","response")],
                         ["001","P001","M01","Baseline","core1","A"])
        self.assertAlmostEqual(s.meta["um_per_unit"],.65)
        self.assertEqual(s.df.CellID.tolist(),[42,7,101])
        self.assertEqual(s.df.CD3.tolist(),[2,1,5])
        self.assertEqual(s.df.CD3p.tolist(),[1,0,1])
        self.assertEqual(s.df.CD8p.tolist(),[0,1,1])
        self.assertEqual(s.df.CD3pCD8p.tolist(),[0,0,1])
        self.assertEqual(set(s.mosaic["gates"]),{"CD3p","CD8p","CD3pCD8p"})
        self.assertEqual(s.rules["locks"],["CD3p"])
        self.assertEqual(s.rules["approved"],["CD8p"])
        self.assertEqual(s.df.ROI_Core.tolist(),[1,1,0])
        self.assertEqual(s.df.ROI_Margin.tolist(),[0,1,1])
        self.assertEqual({r["column"]:r["role"] for r in s.mosaic["roi"]},
                         {"ROI_Core":"include","ROI_Margin":"annotation"})
        self.assertTrue(s.mosaic["qc"])
        self.assertEqual(s.df.QC_Status.tolist(),["Pass","Review","Fail"])
        self.assertEqual(s.df.QC_Pass.tolist(),[1,0,0])
        self.assertEqual(s.df.QC_Reason.tolist(),["","Area missing","Area high"])

    def test_folder_batch_reused_cell_ids_and_shared_gate_table(self):
        scan = self.stage({
            "Set/002/Mosaic-Data-joined.csv":RAW, "Set/001/Mosaic-Data-cells.csv":RAW,
            "Set/002/Mosaic-Data-QC.csv":QC.replace(b"Area high",b"Area low"),
            "Set/001/Mosaic-Data-QC.csv":QC,
            "Set/002/Mosaic-Data-ROI-membership.csv":MEMBER,
            "Set/gateTable.csv":b'slideName,CD3\n002,1\n001,0\n',
            "Set/study.csv":b'slideName,patient_id,Response\n002,P2,NR\n001,P1,R\n'})
        self.assertEqual(len(scan["rows"]),2)
        self.assertEqual([r["thresholds"] for r in scan["rows"]],["Set/gateTable.csv"]*2)
        self.send("load",scale="cycif")
        by_name = {s.meta["slideName"]:s for s in self.ws.sections.values()}
        a,b = by_name["001"],by_name["002"]
        self.assertEqual((a.meta["patient"],b.meta["patient"]),("P1","P2"))
        self.assertEqual((a.meta["response"],b.meta["response"]),("R","NR"))
        self.assertEqual(a.df.CD3p.tolist(),[1,0,1])
        self.assertEqual(b.df.CD3p.tolist(),[0,0,1])
        self.assertEqual(a.df.QC_Reason.iloc[-1],"Area high")
        self.assertEqual(b.df.QC_Reason.iloc[-1],"Area low")
        self.assertNotIn("ROI_Core",a.df)
        self.assertIn("ROI_Core",b.df)

    def test_loose_exports_require_linkage(self):
        self.stage(NATIVE)
        with self.assertRaisesRegex(ValueError,"patient"):
            self.send("load")
        self.send("load",slide_patient=True)
        s = next(iter(self.ws.sections.values()))
        self.assertEqual(s.meta["slideName"],s.meta["patient"])
        self.assertEqual(s.df.QC_Pass.sum(),1)
        self.assertIn("CD3pCD8p",s.df)

    def test_ambiguous_sidecar_never_joins_by_position_or_cell_ids(self):
        rows = self.stage({"a-cells.csv":RAW, "b-cells.csv":RAW, "Mosaic-Data-QC.csv":QC})["rows"]
        self.assertFalse(any(row["qc"] for row in rows))
        with self.assertRaises(ValueError):
            self.send("load",slide_patient=True)
        picked = copy.deepcopy(rows)
        for row in picked:
            row["qc"] = "Mosaic-Data-QC.csv"
        with self.assertRaises(ValueError):
            self.send("load",slide_patient=True,rows=picked)
        self.assertFalse(self.ws.sections)
        picked[0]["qc"] = ""
        self.send("load",slide_patient=True,rows=picked)
        self.assertEqual([s.mosaic["qc"] for s in self.ws.sections.values()],[False,True])

    def test_bad_second_section_never_replaces_existing_study(self):
        self.stage({"original.csv":RAW})
        self.send("load",slide_patient=True)
        before = self.ws.sections
        self.ws.reports["prior"] = True
        for broken in ({"b-qc.csv":QC.replace(b"101,",b"102,")},
                       {"b-qc.csv":QC.replace(b"101,",b"42,")},
                       {"b-cells.csv":RAW.replace(b"101,",b"7,")},
                       {"b-gates.json":RULES.replace(b'"threshold": 2',b'"threshold": 3')}):
            with self.subTest(broken=list(broken)):
                self.stage({"a-cells.csv":RAW, "b-cells.csv":CELLS, **broken})
                with self.assertRaises(ValueError):
                    self.send("load",slide_patient=True,replace=True)
                self.assertIs(self.ws.sections,before)
                self.assertEqual(self.ws.reports,{"prior":True})

    def test_duplicates_invalid_paths_and_invalid_offsets(self):
        self.begin()
        self.put("a/cells.csv", RAW)
        for name,offset in [("a\\cells.csv",0),("a/cells.csv",len(RAW)+1),("../cells.csv",0)]:
            with self.assertRaises(ValueError):
                self.put(name,RAW,offset)
        for files in [{"A.csv":RAW,"a.csv":RAW},{"../cells.csv":RAW}]:
            with self.assertRaises(ValueError):
                self.stage({"batch.zip":archived(files)})
        with self.assertRaises(ValueError):
            self.stage({"cells.csv":RAW,"manifest.csv":b"path,patient\ncells.csv,A\ncells.csv,B"})

    def test_unsupported_or_incomplete_exports(self):
        for name,content in [("Mosaic-Data-QC.csv",QC),("gates.json",RULES),
                             ("Mosaic-Data-selection.csv",CELLS),("story.html",b"html"),
                             ("gateTable.csv",b"slideName,CD3\n001,1")]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.stage({name:content})

    def test_workspace_dispatch_stale_token_and_cleanup(self):
        begin = self.ws.dispatch(dict(action="mosaic_begin"))
        staging = self.ws.mosaic_batch.root
        self.begin()
        self.assertFalse(staging.exists())
        with self.assertRaises(ValueError):
            self.ws.dispatch(dict(action="mosaic_scan",token=begin["token"]))
        current = self.ws.mosaic_batch.root
        self.ws.dispatch(dict(action="mosaic_cancel",token=self.token))
        self.assertFalse(current.exists())
        self.assertIsNone(self.ws.mosaic_batch)
