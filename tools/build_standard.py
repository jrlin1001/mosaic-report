"""Make the Standard release asset from the reproducible simulation, locally or in CI."""
import argparse
import hashlib
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from synthetic.generate import generate
from tutorial_demo import check_batch


def build(destination):
    destination.mkdir(parents=True, exist_ok=True)
    output = destination / "Mosaic-Standard.zip"
    with TemporaryDirectory() as folder:
        root = Path(folder)
        generate(root, "Standard")
        check_batch("Standard", root / "native.zip")
        shutil.copyfile(root / "native.zip", output)
    with output.open("rb") as f:
        signature = hashlib.file_digest(f, "sha256").hexdigest()
    text = f"{signature}  {output.name}\n"
    output.with_suffix(".zip.sha256").write_text(text, encoding="ascii", newline="\n")
    print("Verified the simulated Standard data against the ground-truth input digest.")
    print(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    build(parser.parse_args().out)
