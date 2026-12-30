"""Build and test a local copy from a fresh source ZIP. Never publish or upload."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory
import zipfile


ROOT = Path(__file__).resolve().parents[1]
VERSION = "2.5.0"
PACKAGE = f"Mosaic-Report-{VERSION}-Win64"


def prerequisites():
    if (sys.platform != "win32" or sys.implementation.name != "cpython"
            or sys.version_info[:3] != (3, 12, 10) or sysconfig.get_platform() != "win-amd64"):
        raise SystemExit("Run on Windows with CPython 3.12.10 x64 from python.org.")
    shell = shutil.which("pwsh.exe") or shutil.which("powershell.exe")
    if not shell:
        raise SystemExit("PowerShell is required to run tools/build.ps1.")
    if not (Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe").is_file():
        raise SystemExit("Install the .NET Framework 4.x x64 C# compiler.")
    for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if key in os.environ:
            chrome = Path(os.environ[key]) / "Google/Chrome/Application/chrome.exe"
            if chrome.is_file():
                return shell, chrome
    raise SystemExit("Install Google Chrome for the browser checks.")


def verify(path):
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if path.with_suffix(".zip.sha256").read_text("ascii").strip() != f"{digest}  {path.name}":
        raise ValueError(f"Checksum mismatch for {path.name}")
    print("PASS SHA256", path.name, digest, flush=True)


def build(work, shell, chrome):
    # Keep dependencies and intermediate files outside the application tree.
    src = work / "src"
    src.mkdir()
    for file in [*ROOT.glob("*.py"), ROOT / "requirements.txt", ROOT / "settings.json", ROOT / "README.md"]:
        shutil.copyfile(file, src / file.name)
    for folder in ("demo", "docs", "web", "tests", "tools"):
        shutil.copytree(ROOT / folder, src / folder, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    env = {k: v for k, v in os.environ.items() if not k.startswith(("MOSAIC_", "PYTHON"))
           and k not in {"PIP_TARGET", "PIP_USER", "PIP_ROOT", "PIP_PREFIX"}}
    env.update(PYTHONUTF8="1", PYTHONNOUSERSITE="1", MPLBACKEND="Agg",
               MOSAIC_CHECK_EMBEDDINGS="1", MOSAIC_CHROME=str(chrome))

    def run(*cmd, **extra):
        print("Running", *cmd, flush=True)
        subprocess.run(cmd, cwd=src, env={**env, **extra}, check=True)

    venv = work / "venv"
    run(sys.executable, "-I", "-m", "venv", venv)
    python = venv / "Scripts/python.exe"
    env["PATH"] = str(python.parent) + os.pathsep + env["PATH"]
    env["VIRTUAL_ENV"] = str(venv)
    run(python, "-m", "pip", "install", "--only-binary=:all:", "-r", "requirements.txt",
        "playwright", "anndata==0.12.6")
    run(python, "tools/release_checks.py", "--suite")
    run(python, "tools/build_standard.py")
    dist = src / "dist"
    standard = dist / "Mosaic-Standard.zip"
    verify(standard)
    run(python, "tools/project_ui_test.py", "--standard", standard)
    run(python, "tools/check_updates.py", "--standard", standard)
    run(python, "tools/regional_ui_test.py")
    run(python, "tools/ui_test.py", MOSAIC_STUDIO_ONLY="1")

    run(shell, "-NoProfile", "-NonInteractive", "-File", "tools/build.ps1", "-Version", VERSION)
    package = dist / (PACKAGE + ".zip")
    verify(package)
    run(python, "tools/release_checks.py", "--package", package)
    extracted = work / "Test extracted ZIP"
    with zipfile.ZipFile(package) as archive:
        archive.extractall(extracted)
    exe = extracted / PACKAGE / "MosaicReport.exe"
    run(exe, "--self-test")
    run(python, "tools/ui_test.py", "--exe", exe)
    run(python, "tools/project_ui_test.py", "--standard", standard, "--exe", exe)
    run(python, "tools/regional_ui_test.py", "--exe", exe)
    return dist


def collect(dist, destination):
    # Stage on the destination volume. Windows rename refuses an existing target.
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as staging:
        ready = Path(staging) / "ready"
        ready.mkdir()
        for name in (PACKAGE + ".zip", "Mosaic-Standard.zip"):
            for suffix in ("", ".sha256"):
                shutil.copyfile(dist / (name + suffix), ready / (name + suffix))
            verify(ready / name)
        shutil.copyfile(dist.parent / "docs/index.html", ready / "Mosaic-Report-Tutorial.html")
        if destination.exists():
            raise FileExistsError(destination)
        ready.rename(destination)


def main():
    shell, chrome = prerequisites()
    destination = ROOT / "dist" / f"local-{VERSION}"
    if destination.exists():
        raise SystemExit(f"Move the existing output before rebuilding: {destination}")
    with TemporaryDirectory(prefix="mr-") as folder:
        dist = build(Path(folder), shell, chrome)
        collect(dist, destination)
    print(f"Local checks passed. Files are in {destination}. Nothing was published.")


if __name__ == "__main__":
    main()
