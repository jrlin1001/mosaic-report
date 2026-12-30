"""Exercise the user-facing session protocol on small, independent cell tables."""
import base64
from contextlib import ExitStack
import csv
from http.client import HTTPConnection
import io
import json
from pathlib import Path
import re
import tempfile
import threading
from types import SimpleNamespace
import unittest
import zipfile

from app import Handler, ReportServer
from workspace import Workspace


def upload(name, content, **meta):
    if isinstance(content, str):
        content = content.encode("utf-8")
    return {"name": name, "data": base64.b64encode(content).decode("ascii"), "meta": meta}


# IDs are intentionally out of order, reused across sections, and distinct from row numbers.
CELLS = ("CellID,Xt,Yt,CD45,ECAD,Area\n"
         "51,10,20,4,4,50\n"
         "25,30,40,2,5,90\n"
         "73,50,60,1,1,100\n"
         "10,70,80,3,1,2\n"
         "42,90,90,,0,\n")


def gates(cutoff=2):
    return {"version": 1, "gates": [
        {"marker": "CD45", "threshold": cutoff},
        {"marker": "ECAD", "threshold": 2},
        {"pair": ["CD45", "ECAD"]},
    ]}


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.workspace = Workspace(Path(tmp.name))
        self.inputs = [
            upload("cells.csv", CELLS, dataset="A", slideName="001", section="F1",
                   patient="P01", units="px", um_per_unit=0.65),
            upload("cells.tsv", CELLS.replace(",", "\t"), dataset="B", slideName="002",
                   section="F1", patient="P02", units="um", role="apply"),
        ]
        state = self.call("load", files=self.inputs, replace=True)
        self.first, self.second = [s["id"] for s in state["sections"]]

    def call(self, action, **payload):
        return self.workspace.dispatch(dict(action=action, **payload))

    def data(self, section):
        response = json.loads(self.call("data", id=section))
        return dict(zip(response["columns"], zip(*response["data"])))

    def exported(self, **options):
        response = self.call("export", **options)
        path = self.workspace.files[response["download"]]
        self.assertEqual(path.name, response["name"])
        return path.read_bytes()

    def test_batch_roundtrip_and_selection(self):
        sheet = upload("wide.csv", "slideName,CD45\n002,4\n001,2\n")
        self.call("gates", file=sheet, units="raw")
        self.assertEqual(self.data(self.first)["CD45p"], (1, 1, 0, 1, None))
        self.assertEqual(self.data(self.second)["CD45p"], (1, 0, 0, 0, None))
        selected = self.exported(mode="cells", ids_sections=[self.first], ids=[73, 51])
        self.assertEqual({r["CellID"] for r in csv.DictReader(io.StringIO(selected.decode()))},
                         {"51", "73"})
        with zipfile.ZipFile(io.BytesIO(self.exported(mode="all"))) as z:
            manifest = self.call("manifest", file=upload("manifest.csv", z.read("manifest.csv")))["rows"]
            self.assertEqual([r["slideName"] for r in manifest], ["001", "002"])
            self.assertEqual([r["dataset"] for r in manifest], ["A", "B"])
            self.assertEqual([r["patient"] for r in manifest], ["P01", "P02"])
            self.assertEqual([float(r["um_per_unit"]) for r in manifest], [0.65, 1])
            restored = []
            for row, cutoff in zip(manifest, [2, 4]):
                name = row.pop("path")
                stem = Path(name).stem
                spec = json.loads(z.read(stem + ".gates.json"))
                self.assertEqual(spec["gates"][0]["threshold"], cutoff)
                record = json.loads(z.read(stem + ".analysis.json"))
                self.assertEqual(record["metadata"]["slideName"], row["slideName"])
                restored.append(upload(name, z.read(name), **row))
        state = self.call("load", files=restored, replace=True)
        for info, calls in zip(state["sections"], [(1, 1, 0, 1, None), (1, 0, 0, 0, None)]):
            frame = self.data(info["id"])
            self.assertEqual(frame["CellID"], (51, 25, 73, 10, 42))
            self.assertEqual(frame["CD45p"], calls)

    def test_live_gates_and_fixed_snapshot(self):
        self.call("gates", spec=gates())
        for op in ("AND", "OR", "EXCEPT"):
            self.call("pop", definition={"name": op, "a": {"column": "CD45p", "value": 1},
                                         "op": op, "b": {"column":"ECADp", "value": 1}})
        self.call("pop", ids_sections=[self.first],
                  definition={"name":"Snapshot", "a":{"ids":[51, 25]}})
        initial = self.data(self.first)
        self.assertEqual(initial["AND"][:4], (1, 1, 0, 0))
        self.assertEqual(initial["OR"][:4], (1, 1, 0, 1))
        self.assertEqual(initial["EXCEPT"][:4], (0, 0, 0, 1))
        self.call("gates", ids_sections=[self.first], spec=gates(3))
        revised = self.data(self.first)
        self.assertEqual(revised["CD45pECADp"], (1, 0, 0, 0, None))
        self.assertEqual(revised["AND"][:4], (1, 0, 0, 0))
        self.assertEqual(revised["Snapshot"], (1, 1, 0, 0, 0))
        self.assertEqual(revised["CD45"], initial["CD45"])
        self.assertNotIn("Snapshot", self.data(self.second))
        self.assertEqual(self.data(self.second)["AND"], initial["AND"])

    def test_qc_and_phenotypes(self):
        self.call("gates", spec=gates())
        self.call("qc", options={"area":{"column":"Area", "lo":50, "hi":100}})
        self.call("phenotype", name="Phenotype", rules=[
            {"label":"Immune", "positive":["CD45p"], "negative":[]},
            {"label":"Epithelial", "positive":["ECADp"], "negative":[]},
            {"label":"Neither", "positive":[], "negative":["ECADp","CD45p"]},
        ])
        for key in [self.first, self.second]:
            d = self.data(key)
            self.assertEqual(d["QC_Status"], ("Pass", "Pass", "Pass", "Fail", "Review"))
            self.assertEqual(d["QC_Pass"], (1, 1, 1, 0, 0))
            self.assertEqual(d["Phenotype"], ("Ambiguous", "Ambiguous", "Neither", "Immune", "Unknown"))

    def test_lock_blocks_partial_batch_update(self):
        self.call("gates", spec=gates(), ids_sections=[self.first])
        protected = dict(gates(), locks=["CD45p"], approved=["ECADp"])
        self.call("gates", file=upload("rules.json", json.dumps(protected)), ids_sections=[self.second])
        before = self.call("state")
        with self.assertRaisesRegex(ValueError, "locked"):
            self.call("gates", spec=gates(4), overwrite=True)
        self.assertEqual(self.call("state"), before)
        for section in [self.first, self.second]:
            self.assertEqual(self.data(section)["CD45p"], (1, 1, 0, 1, None))
        exported = json.loads(self.exported(mode="gates", ids_sections=[self.second]))
        self.assertEqual(exported, protected)

    def test_missing_cutoff_row_rolls_back_batch(self):
        with self.assertRaises(ValueError):
            self.call("gates", file=upload("gates.csv", "slideName,CD45\n001,4\n"), units="raw")
        for key in [self.first, self.second]:
            self.assertNotIn("CD45p", self.data(key))

    def test_duplicate_import_and_conflicting_metadata_preserve_session(self):
        before = self.call("state")
        with self.assertRaises(ValueError):
            self.call("load", files=[self.inputs[0], self.inputs[0]], replace=True)
        self.assertEqual(self.call("state"), before)
        with self.assertRaises(ValueError):
            self.call("edit", id=self.second, meta={"dataset":"A","slideName":"001"})
        self.assertEqual(self.call("state"), before)
        self.call("edit", id=self.second, meta={"dataset":"A","slideName":"001","section":"F2"})
        self.assertEqual(self.data(self.first)["CellID"], self.data(self.second)["CellID"])

    def test_marker_aliases_preserve_raw_values(self):
        f=upload("alias.csv", CELLS,aliases='{"ECAD":"Ecadherin"}')
        state=self.call("load",files=[f],replace=True)
        df=self.workspace.sections[state["active"]].df
        self.assertTrue(df.ECAD.equals(df.Ecadherin))
        f["meta"]["aliases"]='{"ECAD":"CD45"}'
        with self.assertRaisesRegex(ValueError,"mapping"):
            self.call("load",files=[f],replace=True)

    def test_attachment_checks_slide_and_matches_ids(self):
        raw = "slideName,CellID,UMAP1\n001,73,-2\n001,51,9\n001,99,1\n"
        file = upload("coordinates.csv", raw)
        with self.assertRaises(ValueError):
            self.call("join", file=file, columns=["UMAP1"])
        self.assertNotIn("UMAP1", self.data(self.first))
        self.call("join", file=file, columns=["UMAP1"], ids_sections=[self.first])
        self.assertEqual(self.data(self.first)["UMAP1"], (9, None, -2, None, None))
        self.assertNotIn("UMAP1", self.data(self.second))


class LocalSessionTests(unittest.TestCase):
    def test_startup_asset_burst(self):
        web = Path(__file__).resolve().parents[1] / "web"
        assets = re.findall(r'(?:src|href)="([\w.-]+\.(?:js|css))"', (web / "index.html").read_text(encoding="utf8"))
        self.assertIn("app.js", assets)
        self.assertIn("style.css", assets)
        with ReportServer(("127.0.0.1", 0), Handler) as server, ExitStack() as stack:
            server.host = f"127.0.0.1:{server.server_port}"
            server.prefix = "/startup/"
            # Queue the initial page's requests before accepting any of them.
            requests = []
            for name in assets:
                client = HTTPConnection(*server.server_address, timeout=5)
                stack.callback(client.close)
                client.request("GET", server.prefix + name)
                requests.append((name, client))
            worker = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
            worker.start()
            stack.callback(worker.join)
            stack.callback(server.shutdown)
            for name, client in requests:
                with self.subTest(asset=name), client.getresponse() as response:
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.read(), (web / name).read_bytes())

    def test_local_request_policy(self):
        # Unit-test the request policy directly, without opening any sockets.
        server = SimpleNamespace(host="127.0.0.1:12345", prefix="/session-example/")
        headers = {"Host":server.host, "Origin":"http://" + server.host}
        path = server.prefix + "api"
        for url, head, expected in [
            (path, headers, True),
            (path, dict(headers, Origin="https://example.invalid"), False),
            (path, dict(headers, Host="example.invalid"), False),
            ("/another-session/api", headers, False),
        ]:
            with self.subTest(path=url, headers=head):
                request = SimpleNamespace(path=url, headers=head, server=server)
                self.assertEqual(Handler.allowed(request), expected)


if __name__ == "__main__":
    unittest.main()
