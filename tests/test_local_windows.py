from contextlib import redirect_stdout
import hashlib
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools import local_windows as local


class LocalWindowsTests(unittest.TestCase):
    def setUp(self):
        # Keep the fixture checksums and simulated commands out of real build logs.
        self.enterContext(redirect_stdout(io.StringIO()))
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.dist = root / "src/dist"
        self.dist.mkdir(parents=True)
        self.guide = root / "src/docs/index.html"
        self.guide.parent.mkdir()
        self.guide.write_bytes(b"local guide")
        self.output = root / "output"
        self.names = [local.PACKAGE + ".zip", "Mosaic-Standard.zip"]
        for name in self.names:
            data = name.encode()
            (self.dist / name).write_bytes(data)
            digest = hashlib.sha256(data).hexdigest()
            (self.dist / (name + ".sha256")).write_bytes(f"{digest}  {name}\r\n".encode())

    def test_non_windows_refused_before_staging(self):
        with patch.object(local.sys, "platform", "linux"), patch.object(local, "build") as build:
            with self.assertRaisesRegex(SystemExit, "Windows"):
                local.main()
            build.assert_not_called()

    def test_exact_files_and_no_overwrite(self):
        (self.dist / "extra.txt").write_bytes(b"not for distribution")
        local.collect(self.dist, self.output)
        guide = self.output / "Mosaic-Report-Tutorial.html"
        self.assertEqual({p.name for p in self.output.iterdir()},
                         {guide.name, *self.names, *(n + ".sha256" for n in self.names)})
        self.assertEqual(guide.read_bytes(), self.guide.read_bytes())
        guide.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            local.collect(self.dist, self.output)
        self.assertEqual(guide.read_bytes(), b"keep")

    def test_corruption_and_wrong_filename_fail_closed(self):
        (self.dist / self.names[1]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Checksum mismatch"):
            local.collect(self.dist, self.output)
        self.assertFalse(self.output.exists())
        signature = self.dist / (self.names[0] + ".sha256")
        signature.write_text(signature.read_text().replace(self.names[0], "other.zip"))
        with self.assertRaisesRegex(ValueError, "Checksum mismatch"):
            local.collect(self.dist, self.output)
        self.assertFalse(self.output.exists())

    def test_failed_gate_stops_build_and_cannot_inherit_test_shortcuts(self):
        commands = []

        def stop_at_suite(cmd, **kwargs):
            commands.append(cmd)
            self.assertTrue(kwargs["check"])
            if "--suite" in cmd:
                env = kwargs["env"]
                self.assertNotIn("PYTHONOPTIMIZE", env)
                self.assertNotIn("MOSAIC_STUDIO_ONLY", env)
                self.assertNotIn("MOSAIC_TUTORIAL_ZIP", env)
                raise local.subprocess.CalledProcessError(1, cmd)

        with TemporaryDirectory() as tmp, patch.object(local.subprocess, "run", stop_at_suite), \
                patch.dict(os.environ, PYTHONOPTIMIZE="1", MOSAIC_STUDIO_ONLY="1", MOSAIC_TUTORIAL_ZIP="bad"):
            with self.assertRaises(local.subprocess.CalledProcessError):
                local.build(Path(tmp), "pwsh", "chrome")
        self.assertIn("--suite", commands[-1])
