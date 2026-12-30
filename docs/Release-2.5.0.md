# Mosaic Report 2.5.0

[Windows x64 ZIP](https://github.com/jrlin1001/mosaic-report/releases/download/v2.5.0/Mosaic-Report-2.5.0-Win64.zip) · [SHA-256](https://github.com/jrlin1001/mosaic-report/releases/download/v2.5.0/Mosaic-Report-2.5.0-Win64.zip.sha256) · [Illustrated tutorial](https://jrlin1001.github.io/mosaic-report/) · [Offline guide](https://github.com/jrlin1001/mosaic-report/releases/download/v2.5.0/Mosaic-Report-Tutorial.html)

Mosaic Report 2.5 selects figures for your study, drafts findings from the coded results and assembles the PDF. Review the source row for each finding before sharing it.

Extract the entire Windows ZIP to a writable folder. Start **MosaicReport.exe** and keep the console open. The unsigned launcher includes Python and opens the app locally in your browser. Mini is built in. For the 24-patient simulated study, download [Mosaic-Standard.zip](https://github.com/jrlin1001/mosaic-report/releases/download/v2.5.0/Mosaic-Standard.zip) ([SHA-256](https://github.com/jrlin1001/mosaic-report/releases/download/v2.5.0/Mosaic-Standard.zip.sha256)) and select **Report → Open Standard ZIP** without extracting it.

## Try the new workflow

Save your current project. Open **Report → Try Mini → Try an editable cohort → Compare regions across slides**. This exercise replaces the loaded cells. Choose **Cohort overview** and **Scientific report**, then generate the report. [Follow the template exercise](https://jrlin1001.github.io/mosaic-report/#templates).

## Build a first draft

- Select Single slide, ROI comparison, Cohort overview, Treatment response, Longitudinal study, Immune microenvironment or Custom. The list reflects your study design.
- Choose Executive summary (up to 2 automatic pages), Scientific report (up to 10) or Comprehensive report (all available pages). The app selects available figures by study question. Explicit inclusions and added analyses can extend the automatic page count.
- Review up to three draft findings. The app calculates statements locally from the coded tables. Selection follows the study design and measurement coverage. The statements are descriptive and make no claim of clinical benefit. Verify study design, measurement units, group order and denominators before sharing.

## Check the evidence and export

Use **Edit outline & findings** to inspect the source CSV, revise or hide statements, move figures and change captions. Select **Update report** to create a new version. A change of template regenerates the outline and findings using existing measurements. A batch update regenerates findings from the updated data.

The PDF includes a findings page with vector plots and evidence references. Author edits are labeled. Enable separate figures for PDF plates and 300 dpi PNG and JPG exports. Existing saved analysis snapshots retain their original resolution.

- **findings.csv** records the printed statements, original wording, source row and supporting section where included. Data row 1 follows the header.
- **report_sections.csv** lists available sections, page counts, selection reasons and exported page numbers.
- The full measurement tables stay available even when the report omits a figure. Check all filenames, captions and edits for identifiers. Keep project archives private.

## Upgrading a project

Older report recipes without a template retain their existing layout until you choose a template. Short reports retain the simulation warning when you reopen a v2.4 demo cohort. Use **Project → Save as…** to keep a separate copy.

The app now treats single-marker gates such as `Trop2p` and `EpCAMp` as single markers. Older reports could label them as co-expression and group their tests with joint gates for multiple-testing correction. Saved results stay unchanged. Rerun affected analyses from the original data and review adjusted values before sharing.

[Build and test from source](https://github.com/jrlin1001/mosaic-report/blob/v2.5.0/docs/Windows-local.md)
