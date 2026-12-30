Mosaic Report 2.2 adds a **Project** menu for saving and reopening single-slide, ROI and cohort reports. A portable `.mosaic-report` file keeps your loaded data, settings, draft, added analyses, report history, CSVs and available model files together.

Saved PDFs and CSVs reopen unchanged. When you revise a report, previously added analysis pages use a 200 dpi snapshot. You can still change captions and page order.

**Keep projects private.** The file is an unencrypted archive. It can contain original identifiers and data from the main workspace even when you save during a tutorial. Open only projects you trust. Check a PDF or coded table for sensitive details before sharing it.

### Try saving and reopening Mini

1. Download [Mosaic-Report-2.2.0-Win64.zip](https://github.com/jrlin1001/mosaic-report/releases/download/v2.2.0/Mosaic-Report-2.2.0-Win64.zip) and extract the entire folder. Run **MosaicReport.exe** and keep the console open. The unsigned Windows x64 build includes the runtime, Mini and an offline guide.
2. Choose **Report → Cohort → Try Mini**. Select **Baseline · center**, then **Generate report → Check ground truth**. Look for a CD8a difference of +7.96 percentage points.
3. Open **Project**, name the project `Mini-center` and choose **Save**. Check your browser downloads for `Mini-center.mosaic-report` before selecting **? → Stop local session**.
4. Relaunch the app, choose **Project → Open…** and select the file. Review the saved preview and checks. Use **Save as…** to keep a second version.

Save before using **Open…** or **New**. Both replace the workspace. Each save starts a download. A project captures the data at save time. If **Inputs changed** appears, review your edits, rerun affected analyses and rebuild the report. To use a revised external CSV, import it again.

### Try a larger cohort

[Download Mosaic-Standard.zip](https://github.com/jrlin1001/mosaic-report/releases/download/v2.2.0/Mosaic-Standard.zip) and keep it intact. Exit Mini and choose **Report → Open Standard ZIP**. Try **Single slide**, **Compare ROIs** and **Cohort** with 24 simulated patients. Both studies include IFM1, IFM2 and spatial LDA.

[Follow the illustrated tutorial](https://jrlin1001.github.io/mosaic-report/#projects) or select **Tutorial** in the app. For research use only.
