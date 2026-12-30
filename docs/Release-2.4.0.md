# Mosaic Report 2.4.0

This version includes the regional analysis planned for 2.3 and the cohort updates planned for 2.4. Both are optional steps in **Cohort**. **Single slide** and **Compare ROIs** still work independently.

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

Read the [tutorial](TUTORIAL.md) for expected results. Project archives are unencrypted and can contain source identifiers. Review exports before sharing. Synthetic results and research prototypes have no clinical interpretation.
