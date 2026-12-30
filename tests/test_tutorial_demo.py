"""The example is sandboxed from the normal work and validates exported data."""
import base64
import csv
import io
from pathlib import Path
import tempfile
import unittest
from zipfile import ZIP_STORED, ZipFile

from demo_truth import validate
from tutorial_demo import check_batch
from workspace import BASE, Workspace


class TutorialDemo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ws = Workspace(self.root)
        self.mini = BASE / "demo" / "Mosaic-Mini.zip"

    def send(self, action, **fields):
        return self.ws.dispatch(dict(action=action, **fields))

    def test_does_not_validate_an_unrelated_input(self):
        study = self.send("demo_open", size="Mini")
        token = self.send("mosaic_begin")["token"]
        self.send("mosaic_chunk", token=token, name="Mosaic-Standard.zip", offset=0,
                  data=base64.b64encode(self.mini.read_bytes()).decode())
        with self.assertRaisesRegex(ValueError, "Standard"):
            self.send("demo_open", size="Standard", token=token)
        self.assertIsNone(self.ws.mosaic_batch)
        self.assertEqual(self.ws.tutorial.token, study["token"])
        with self.assertRaises(ValueError):
            self.send("demo_validate", token=study["token"], run="unrelated")
        with self.assertRaises(ValueError):
            self.send("demo_run", token="invalid", mode="roi")
        with self.assertRaises(ValueError):
            self.send("demo_run", token=study["token"], mode="cohort", contrast="unexpected")

    def test_digest_checks_members_and_ignores_zip_compression(self):
        for change in (False, True):
            path = self.root / "test.zip"
            with ZipFile(self.mini) as src, ZipFile(path, "w", ZIP_STORED) as dest:
                for name in reversed(src.namelist()):
                    contents = src.read(name)
                    if change and name == "manifest.csv":
                        contents = contents.replace(b"MS001", b"MS099")
                    dest.writestr(name, contents)
            if change:
                with self.assertRaises(ValueError):
                    check_batch("Mini", path)
            else:
                check_batch("Mini", path)

    def test_exports_and_workspace_isolation(self):
        self.send("load", copies=1, replace=True)
        original = self.ws.sections.copy()
        previous = self.ws.download(self.mini)
        start = self.send("demo_open", size="Mini")
        self.assertEqual([start[k] for k in ("patients", "sections", "cells", "eligible")],
                         [4, 8, 7500, 7125])
        token = start["token"]
        def run():
            return self.send("demo_run", token=token, mode="cohort", contrast="paired")
        entry = run()
        self.assertEqual(run()["id"], entry["id"])
        result = self.send("demo_validate", token=token, run=entry["id"])
        self.assertTrue(result["passed"], result)
        path = self.ws.files[result["download"]["download"]]
        with path.open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), len(result["checks"]))
        self.assertTrue(all(r["Run"] == entry["id"] and r["Result"] == "PASS" for r in rows))
        archive = self.ws.files[entry["data"]["download"]]
        self.assertFalse(validate("Standard", "paired", archive)["passed"])
        # Alter a value in a well-formed copy to prove the exported numbers are read.
        changed = self.root / "changed.zip"
        with ZipFile(archive) as src, ZipFile(changed, "w") as dest:
            for name in src.namelist():
                data = src.read(name)
                if name == "results.csv":
                    table = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
                    table[1][table[0].index("effect")] = "49.0"
                    buf = io.StringIO()
                    csv.writer(buf).writerows(table)
                    data = buf.getvalue().encode()
                dest.writestr(name, data)
        bad = validate("Mini", "paired", changed)
        self.assertFalse(bad["passed"])
        self.assertTrue(any(c["label"] == "Group means and differences" and not c["passed"]
                            for c in bad["checks"]))
        self.send("demo_close", token=token)
        self.assertFalse(archive.exists())
        self.assertEqual(original, self.ws.sections)
        self.assertEqual(self.ws.files, {previous["download"]: self.mini})
        with self.assertRaises(ValueError):
            run()
