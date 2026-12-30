"""Pre-publication checks on the source, the tested ZIP, and the tutorial."""
import argparse
from html.parser import HTMLParser
from pathlib import Path
import sys
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def run_suite():
    suite = unittest.defaultTestLoader.discover(str(ROOT))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful() or not result.testsRun or result.skipped:
        raise SystemExit("All release tests must run and pass. See errors and skips above.")


class Tutorial(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.links = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            ident = attrs["id"]
            if ident in self.ids:
                raise ValueError(f"Duplicate tutorial anchor {ident}")
            self.ids.add(ident)
        if tag == "a" and "href" in attrs:
            self.links.add(attrs["href"])


def check_guide():
    html = (ROOT / "docs/index.html").read_text(encoding="utf-8")
    guide = Tutorial()
    guide.feed(html)
    guide.close()
    sections = {"mini", "standard", "projects", "regions", "update", "modes", "templates", "export"}
    anchors = {link[1:] for link in guide.links if link.startswith("#")}
    if not sections <= anchors <= guide.ids:
        raise ValueError(f"Check missing navigation {sections - anchors} and targets {anchors - guide.ids}")
    base = "https://github.com/jrlin1001/mosaic-report/releases/download/v2.5.0/"
    for name in ("Mosaic-Report-2.5.0-Win64.zip", "Mosaic-Standard.zip", "Mosaic-Report-Tutorial.html"):
        if base + name not in guide.links or (name.endswith(".zip") and base + name + ".sha256" not in guide.links):
            raise ValueError(f"Missing download or checksum for {name}")
    for label in ("Mosaic Report 2.5", "Mosaic-Report-2.5.0-Win64.zip", "Mosaic-Standard.zip",
                  "Check ground truth", "Add to report", "Practice adding a batch", "update_results.csv",
                  "Review findings", "findings.csv", "report_sections.csv"):
        if label not in html:
            raise ValueError(f"Missing tutorial text {label!r}")
    print("PASS tutorial sections, release filenames and internal links")


def check_package(path):
    # Compare with the source on the release runner, independent of the build OS.
    source = [p for p in ROOT.glob("*.py") if not p.name.startswith("test")]
    source.extend(ROOT / name for name in (
        "tools/synthetic/generate.py", "tools/synthetic/design.json", "docs/index.html",
        "demo/Mosaic-Mini.zip", "demo/tutorial_truth.json", "demo/Mini/fitted.npz",
        "demo/Standard/fitted.npz", "settings.json", "requirements.txt"))
    source.extend(p for p in (ROOT / "web").rglob("*") if p.is_file())
    prefix = path.stem + "/"
    with zipfile.ZipFile(path) as archive:
        if len(archive.namelist()) != len(set(archive.namelist())) or archive.testzip() is not None:
            raise ValueError("Duplicate or unreadable ZIP member")
        for exe in ("MosaicReport.exe", "runtime/python.exe"):
            with archive.open(prefix + exe) as file:
                if file.read(2) != b"MZ":
                    raise ValueError(f"Invalid Windows executable {exe}")
        for file in source:
            name = file.relative_to(ROOT).as_posix()
            bundled = archive.read(prefix + name)
            original = file.read_bytes()
            if file.suffix in {".py", ".json", ".js", ".css", ".html", ".txt"}:
                bundled = bundled.replace(b"\r\n", b"\n")
                original = original.replace(b"\r\n", b"\n")
            if bundled != original:
                raise ValueError(f"Package differs from release source at {name}")
    print(f"PASS archived launcher, runtime, ZIP integrity and {len(source)} source files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", action="store_true", help="Run unittest discovery with zero skips")
    parser.add_argument("--package", type=Path, help="Inspect the tested Windows release ZIP")
    args = parser.parse_args()
    check_guide()
    if args.package:
        check_package(args.package)
    if args.suite:
        run_suite()
