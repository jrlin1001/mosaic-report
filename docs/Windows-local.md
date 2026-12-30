# Build and check Mosaic Report 2.5 on Windows

Use this route to test the standalone app on your own PC while GitHub Actions is delayed. It works from a fresh source ZIP without Git, a GitHub login or a registered runner. Nothing is published. For a ready-made package, check [Windows releases](https://github.com/jrlin1001/mosaic-report/releases) for **v2.5.0**.

## Prepare the PC

1. Use 64-bit Windows on an x64 processor. Install **CPython 3.12.10 x64** from [Python.org](https://www.python.org/downloads/release/python-31210/), including the Python launcher. The packaging script checks this exact version.
2. Make sure Google Chrome, PowerShell and the .NET Framework 4.x x64 C# compiler are available. The script uses Chrome for the interface tests. Internet access is required to download the Python packages.
3. [Download the source ZIP](https://github.com/jrlin1001/mosaic-report/archive/refs/heads/feature/report-2.5.zip). Extract it into a short, writable path, for example `C:\Mosaic`. Use a clean copy with the supplied examples. Keep study data and project files outside this folder.

## Run the checks

Open a terminal in the extracted folder containing `app.py` and `requirements.txt`. Run this command.

```powershell
py -3.12 tools\local_windows.py
```

The [local build script](../tools/local_windows.py) creates a temporary Python environment. It runs the source suite with zero skips, regenerates the Standard study and tests Mini and Standard in all three reporting modes. It checks regional estimates, adding a batch, saved projects, IFM and spatial LDA.

Next it calls the same [packaging script](../tools/build.ps1) used in CI, checks the ZIP against the source, extracts it, runs the launcher's self-test and exercises the extracted app in Chrome. It verifies both ZIP checksums before making the output available.

## Use the result

Wait for **Local checks passed**. Open `dist\local-2.5.0\` in the extracted source folder.

| File | How to use it |
| --- | --- |
| `Mosaic-Report-2.5.0-Win64.zip` | Extract the entire ZIP to a writable folder and run **MosaicReport.exe**. The local launcher is unsigned. |
| `Mosaic-Standard.zip` | Keep the ZIP intact and choose **Report → Open Standard ZIP**. |
| Two matching `.sha256` files | Compare with `Get-FileHash -Algorithm SHA256` on each ZIP after copying it. |
| `Mosaic-Report-Tutorial.html` | Open directly in a browser, even offline. |

If a check fails, read the first error in the terminal. The script keeps existing output intact. Before rebuilding, move any earlier `dist\local-2.5.0` folder to a different location. If a managed computer blocks PowerShell scripts, follow your IT policy or use the [Python source instructions](../README.md#run-from-source).

This produces a local test build. The [official release workflow](../.github/workflows/windows.yml) separately verifies the live GitHub Pages tutorial and downloads all five published files for comparison.

[Open the tutorial](TUTORIAL.md) · [Compare regions](TUTORIAL.md#compare-regions-across-slides) · [Add a batch](TUTORIAL.md#add-a-batch-to-a-saved-cohort)
