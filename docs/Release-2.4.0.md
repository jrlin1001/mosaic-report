# Mosaic Report 2.4.0

[Windows x64 ZIP](https://github.com/jrlin1001/mosaic-report/releases/download/v2.4.0/Mosaic-Report-2.4.0-Win64.zip) · [SHA-256](https://github.com/jrlin1001/mosaic-report/releases/download/v2.4.0/Mosaic-Report-2.4.0-Win64.zip.sha256) · [Illustrated tutorial](https://jrlin1001.github.io/mosaic-report/) · [Standard study](https://github.com/jrlin1001/mosaic-report/releases/download/v2.4.0/Mosaic-Standard.zip)

Extract the **entire** Windows ZIP to a writable folder. Start **MosaicReport.exe** and leave the console open. The unsigned launcher includes Python and opens the app locally in your browser. Mini is built in. For Standard, keep the dataset ZIP intact and select **Report → Open Standard ZIP**.

This version combines regional comparisons and incremental cohort updates. Both are optional steps in **Cohort**. **Single slide** and **Compare ROIs** still work independently.

## Compare regions across slides

- Match ROI masks and compartment labels to tumor center, invasive margin, epithelium, stroma, lymphoid aggregates or TLS, perivascular tissue and custom categories. Set exceptions for individual sections.
- Inspect paired dots, a patient-by-region heatmap, regional enrichment, gradients, within-patient variation and regional volcano plots for eligible contrasts. Link an estimate to its contributing sections. Download six regional CSVs.
- Each patient contributes once per comparison arm and measurement after repeat handling. Missing regions stay missing. The report flags overlaps.

## Extend a saved study

- Choose **Add a batch** on an existing cell-based cohort report. Review patient and specimen matches, duplicate sections, marker assignments, region labels, gates and model compatibility before applying.
- Retain fitted spatial LDA topics and IFM reference thresholds. Check original section measurements and unaffected patient values before making the update permanent in the workspace.
- Inspect two new PDF pages and download tables for eligibility, effect sizes, uncertainty, acquisition batches and model checks. The prior report and its files remain available. Added analysis pages remain snapshots until you regenerate them.
- Save the updated project with **Project → Save as…**. Version 2.2 project files remain readable.

## Try both workflows

Open **Report → Try Mini → Try an editable cohort**. Choose **Practice adding a batch** to start with two patients, save and reopen, then append the other two. For a larger study use **Download Standard** to generate the verified ZIP locally, open it and add eight patients to sixteen.

See the [batch exercise](https://jrlin1001.github.io/mosaic-report/#update) for expected results or download the [offline guide](https://github.com/jrlin1001/mosaic-report/releases/download/v2.4.0/Mosaic-Report-Tutorial.html). Project archives are unencrypted and can contain source identifiers. Review exports before sharing. Synthetic results and research prototypes have no clinical interpretation.
