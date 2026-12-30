# Mosaic Report 2.5.0 development notes

This branch adds a report design step for single slides, ROIs and cohorts. The [template exercise](TUTORIAL.md#choose-a-template-and-review-findings) uses an editable copy of the simulated Mini study.

## Build a first draft

- Select Single slide, ROI comparison, Cohort overview, Treatment response, Longitudinal study, Immune microenvironment or Custom. The list reflects your study design.
- Choose Executive summary (up to 2 automatic pages), Scientific report (up to 10) or Comprehensive report (all available pages). The app selects available figures by study question. Explicit inclusions and added analyses can extend the automatic page count.
- Review up to three draft findings. The app calculates statements locally from the coded tables. It does not use a language model, select the smallest p value or infer clinical benefit. Verify study design, measurement units, group order and denominators before sharing.

## Check the evidence and export

Use **Edit outline & findings** to inspect the source CSV, revise or hide statements, move figures and change captions. Select **Update report** to create a new version. A change of template regenerates the outline and findings using existing measurements. A batch update regenerates findings from the updated data.

The PDF includes a findings page with vector plots and evidence references. Author edits are labeled. Individual pages can be exported as PDF, PNG or JPG. Existing saved analysis snapshots retain their original resolution.

- **findings.csv** records the printed statements, original wording, source row and supporting section where included. Data row 1 follows the header.
- **report_sections.csv** lists available sections, page counts, selection reasons and exported page numbers.
- The full measurement tables stay available even when the report omits a figure. Check all filenames, captions and edits for identifiers. Keep project archives private.

Older report recipes without a template retain their existing layout until a template is chosen. This development version can be [run from source](../README.md#run-from-source) or [built locally on Windows](Windows-local.md).
