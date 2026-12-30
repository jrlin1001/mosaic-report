# Build a self-contained, unsigned Windows x64 folder with CPython 3.12.10 x64.
# Run with PowerShell on Windows. The package does not use the user's Python.
[CmdletBinding()]
param([string]$Version = '2.5.0')

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw 'Expected a numeric version, e.g. 2.5.0.' }
$root = Split-Path -Parent $PSScriptRoot
$base = "Mosaic-Report-$Version-Win64"
$dist = Join-Path $root 'dist'
$package = Join-Path $dist $base
$runtime = Join-Path $package 'runtime'
$zip = "$package.zip"
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (!(Test-Path -LiteralPath $compiler)) { throw 'Install .NET Framework 4.x with the x64 C# compiler.' }
foreach ($path in @($package, $zip, "$zip.sha256")) {
    if (Test-Path -LiteralPath $path) { throw "Output already exists. Move it before rebuilding: $path" }
}
New-Item -ItemType Directory -Force -Path $package | Out-Null
Push-Location $root
try {
    # Take only the clean standard library, DLLs and runtime from the runner.
    # Keep the Python license and the license files in installed distributions.
    @'
from pathlib import Path
import shutil, struct, sys
if sys.version_info[:3] != (3, 12, 10) or struct.calcsize("P") != 8:
    raise SystemExit("Build with CPython 3.12.10 x64.")
source = Path(sys.base_prefix)
dest = Path(sys.argv[1])
dest.mkdir()
for name in ("python.exe", "python3.dll", "python312.dll", "LICENSE.txt"):
    shutil.copy2(source / name, dest / name)
for dll in source.glob("vcruntime*.dll"):
    shutil.copy2(dll, dest)
for part in ("Lib", "DLLs"):
    shutil.copytree(source / part, dest / part, ignore=shutil.ignore_patterns(
        "site-packages", "__pycache__", "*.pyc", "*.pdb", "idlelib", "tkinter", "turtledemo"))
(dest / "python312._pth").write_text(
    ".\nDLLs\nLib\nLib/site-packages\n..\nimport site\n", encoding="ascii")
'@ | python -I - "$runtime"
    if ($LASTEXITCODE -ne 0) { throw 'Could not prepare the isolated runtime.' }

    python -m pip install --disable-pip-version-check --only-binary=:all: --ignore-installed --no-compile `
        --target "$runtime\Lib\site-packages" -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Could not install the Windows dependency wheels.' }

    Get-ChildItem -File -Filter '*.py' | Where-Object { $_.Name -notlike 'test*' } |
        Copy-Item -Destination $package
    Get-ChildItem -File | Where-Object {
        $_.Name -match '^(README|CHANGELOG|LICENSE|NOTICE|CITATION|THIRD.PARTY)' -or $_.Extension -eq '.md'
    } | Copy-Item -Destination $package
    Copy-Item -LiteralPath 'settings.json','requirements.txt' -Destination $package
    foreach ($folder in @('web', 'demo', 'docs')) {
        if (Test-Path -LiteralPath $folder -PathType Container) {
            Copy-Item -LiteralPath $folder -Recurse -Destination $package
        }
    }
    $generator = Join-Path $package 'tools/synthetic'
    New-Item -ItemType Directory -Force -Path $generator | Out-Null
    Copy-Item -LiteralPath 'tools/synthetic/generate.py','tools/synthetic/design.json' -Destination $generator
    foreach ($item in @('web/projects.js', 'projects.py', 'web/regional.js', 'web/update.js', 'regional.py', 'regional_pdf.py', 'incremental.py', 'update_report.py', 'docs/index.html', 'demo/Mosaic-Mini.zip', 'demo/tutorial_truth.json', 'demo/Mini/fitted.npz', 'demo/Standard/fitted.npz', 'app.py')) {
        if (!(Test-Path -LiteralPath (Join-Path $package $item))) { throw "Missing application asset: $item" }
    }

    # Use a console launcher so --self-test, server messages and Ctrl+C work.
    # Quote every argument according to the Windows C runtime argv rules.
    $source = Join-Path $dist 'Launcher.cs'
    @'
using System;
using System.Diagnostics;
using System.IO;
using System.Text;

class Launcher {
    static string Quote(string arg) {
        var b = new StringBuilder();
        b.Append('"');
        int slashes = 0;
        foreach (char c in arg) {
            if (c == '\\') { slashes++; continue; }
            b.Append('\\', c == '"' ? 2 * slashes + 1 : slashes);
            b.Append(c);
            slashes = 0;
        }
        b.Append('\\', 2 * slashes);
        return b.Append('"').ToString();
    }

    static int Main(string[] args) {
        try {
            string root = AppDomain.CurrentDomain.BaseDirectory;
            string python = Path.Combine(root, "runtime", "python.exe");
            var command = new StringBuilder("-I -B -u -X utf8 ");
            command.Append(Quote(Path.Combine(root, "app.py")));
            foreach (string arg in args) command.Append(" ").Append(Quote(arg));
            var start = new ProcessStartInfo(python, command.ToString());
            start.UseShellExecute = false;
            using (Process child = Process.Start(start)) {
                // Both processes share the console. Let Python handle Ctrl+C.
                Console.CancelKeyPress += delegate(object sender, ConsoleCancelEventArgs e) { e.Cancel = true; };
                child.WaitForExit();
                return child.ExitCode;
            }
        } catch (Exception error) {
            Console.Error.WriteLine("Mosaic Report: " + error.Message);
            return 1;
        }
    }
}
'@ | Set-Content -LiteralPath $source -Encoding ascii
    & $compiler /nologo /target:exe /platform:x64 /optimize+ "/out:$package\MosaicReport.exe" $source
    if ($LASTEXITCODE -ne 0) { throw 'Could not compile MosaicReport.exe.' }

    # Check actual module origins before packaging. Test the extracted ZIP in CI.
    @'
from pathlib import Path
import sys
import numpy, scipy, pandas, matplotlib, openpyxl, sklearn, spatial, workspace
root = Path(sys.executable).resolve().parent.parent
for module in (numpy, scipy, pandas, matplotlib, openpyxl, sklearn, spatial, workspace):
    if not Path(module.__file__).resolve().is_relative_to(root):
        raise RuntimeError("Module came from outside this package: " + module.__file__)
'@ | & "$runtime\python.exe" -I -B -
    if ($LASTEXITCODE -ne 0) { throw 'Isolated import check failed.' }

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::CreateFromDirectory(
        $package, $zip, [IO.Compression.CompressionLevel]::Optimal, $true)
    $digest = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
    "$digest  $base.zip" | Set-Content -LiteralPath "$zip.sha256" -Encoding ascii
    Write-Host "Packaged $zip"
    Write-Host "SHA256 $digest"
}
finally {
    Pop-Location
}
