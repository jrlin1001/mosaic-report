# Mosaic Report 2.2 · From single cells to a report

[Windows x64 ZIP](https://github.com/jrlin1001/mosaic-report/releases/download/v2.2.0/Mosaic-Report-2.2.0-Win64.zip) · [Release and checksum](https://github.com/jrlin1001/mosaic-report/releases/tag/v2.2.0) · [Offline illustrated tutorial](https://github.com/jrlin1001/mosaic-report/releases/download/v2.2.0/Mosaic-Report-Tutorial.html)

Extract the entire ZIP to a writable folder and launch **MosaicReport.exe**. Keep the console open. The app opens in your browser and processes data locally. Select **Tutorial** in Report for the illustrated guide.

## Run the built-in Mini tutorial

Open **Report → Single slide → Try Mini**. Mini runs offline and keeps its data separate from your loaded cells. It includes 7,500 simulated cells from four patients, seven specimens and eight sections. Of these cells, 7,125 pass quality control (QC).

1. Select **Generate report**. In the first section, 65 of the 950 eligible cells are CD8a-positive (6.84%). Look for **CD8ap** in the marker profile.
2. Click **Check ground truth**. Compare expected values with the observed report values and save the **Validation CSV**. Repeat this step after generating each report.
3. Choose **Compare ROIs** and generate again. The tumor center has 47 CD8a-positive cells out of 380. The margin has 14 out of 380. The difference is +8.68 percentage points. The four regions overlap. Their union contains 801 distinct cells after QC.
4. Choose **Cohort → Baseline · center**. Generate the report and check ground truth. The group A minus B difference in the center is +7.96 percentage points. Mini has only two patients per group. Use these estimates to check the calculations and ignore the p-values and intervals.

## Save and reopen the Mini report

1. Leave the checked **Mini · Cohort** report open. Choose **Next** in the preview and note the page number.
2. In the header, open **Project**. Enter `Mini-center` as the **Project name**, then choose **Save**. Find `Mini-center.mosaic-report` in your browser downloads and wait for the download to finish.
3. Choose **? → Stop local session**. Launch **MosaicReport.exe** again. Select **Project → Open…**, choose the saved file and confirm.
4. Look for **Baseline · center**, the same preview page and the saved check results. Select **Check ground truth** again. The CD8a difference should still be +7.96 percentage points. Try **Validation CSV** or **Save PDF** without generating a new report.
5. Change the comparison to **Baseline · margin** and generate the report. Use **Project → Save as…** and enter `Mini-margin` to keep both versions.

Always save before using **Open…** or **New**. Both replace the current workspace. Each save downloads a file, so check which copy is newest. A browser may add a number to a repeated filename.

**Keep the project private.** It is an unencrypted archive that can contain original identifiers, labels and cells from your own workspace even while a demo is active. Open projects only from trusted sources.

To try your own analysis settings on the synthetic cells, save the **Input ZIP** and choose **Exit tutorial**. Use **Import Mosaic Data** in a fresh session. The fixed ground-truth checks apply to the guided reports only.

## Explore the downloadable Standard cohort

[Download Standard](https://github.com/jrlin1001/mosaic-report/releases/download/v2.2.0/Mosaic-Standard.zip) and keep the ZIP intact. Exit Mini, then select **Report → Open Standard ZIP**. The study contains 24 simulated patients, 44 specimens and 52 sections. Of 384,000 cells, 364,800 pass QC.

Repeat the three exercises using **Generate report** and **Check ground truth**. The first section has 506 CD8a-positive cells among 7,600 eligible cells. The four ROIs contain 6,319 distinct eligible cells. In **Cohort**, select **Baseline · center**, then **Baseline · margin**. In **results.csv**, find **gate:CD8ap** and compare **Whole** with **InsideROI**.

| Baseline region | Group A, 12 patients | Group B, 12 patients | A minus B in percentage points |
| --- | ---: | ---: | ---: |
| Whole slide | 6.80% | 6.80% | 0.00 |
| Center | 12.00% | 4.02% | +7.97 |
| Margin | 4.01% | 11.98% | −7.97 |

The app averages repeated sections within each patient, then averages patients. The differences use unrounded values. Select **Paired visits · center** for follow-up minus baseline. Only 20 patients have both visits. Their mean center positivity rises from 8.04% to 10.03%, a +1.99 percentage point change.

To practice reopening a larger project, save this checked report as `Standard-paired`. In a fresh session, use **Project → Open…** with the `.mosaic-report` file. Verify the 20 complete pairs and their +1.99 percentage point change. You can resume without loading the original Standard ZIP.

### How to interpret validation

- **IFM1 and IFM2** use fixed cutoffs derived from the baseline development specimens in each study. IFM1 uses CD3e and CD8a in both the center and margin. IFM2 uses SMA in the center and CD45, PD-L1 and CD4 at the margin. In the cohort, the app pools eligible cells across a specimen’s sections. Check fractions, cutoffs and votes in **ifm_components.csv**.
- **Spatial LDA** applies four frozen topics using 150 µm windows. The report checks verify selected outputs from that model. A separate evaluation measured agreement with planted tissue niches on patients excluded from training. Standard recovered 85.4% of niche labels across eight held-out patients, compared with 38.6% expected after shuffling within each section and compartment. Mini recovered 55.6% across two held-out patients and only 10.3% of cells in vascular niches. Use Standard for spatial demonstrations.
- **If a check fails**, confirm the study and selected comparison, then repeat with the original release ZIP. Save the validation CSV with your report to identify any differing rows. The checks demonstrate software behavior on simulated data and have no clinical interpretation.

## Try the three modes with MCMICRO Exemplar-001

Choose **Exit tutorial** if you are still in the guided study. The remaining examples use the main workspace.

Each exercise uses the included [MCMICRO Exemplar-001 cells](https://github.com/jrlin1001/mosaic-data/tree/v1.7.0/demo). Use the original section and two technical copies. Keep QC off for this exercise. The example CD45 and ECAD gates use a raw intensity cutoff of 1,500. Verify cutoffs and spatial calibration for your own assay.

### Single slide

1. Choose **Report → Single slide → Use loaded cells**. Select the original Exemplar-001 section.
2. Select **CD45p**, **ECADp** and **CD45pECADp**. Set the lead measurement to **CD45p**.
3. Select **Generate report**. Open **measurements.csv** and match the measured counts with the PDF.

| Call | Positive | Measured | Positive fraction |
| --- | ---: | ---: | ---: |
| CD45 | 2,198 | 10,991 | 20.0% |
| ECAD | 5,907 | 10,991 | 53.7% |
| Both | 510 | 10,991 | 4.6% |

### Compare ROIs

1. Start a new report and select **Compare ROIs → Use loaded cells**. Use the same section, calls and lead measurement.
2. Select the four named ROIs. Leave the combined ROI unchecked. Put the CD45-rich field first and the ECAD-rich field second.
3. Generate the report. The first two regions define the signed difference. CD45 is positive in 306 of 406 cells and 7 of 221 cells, a difference of **+72.2 percentage points**.
4. Check **region_counts.csv**. The ROI sizes are 406, 221, 451 and 513. There are 99 shared cells, leaving 1,492 distinct cells inside the union. Check **roi_contrasts.csv** for the other differences. Regions from one slide support within-slide descriptions.

### Cohort

1. Start a new report and select **Cohort → Use loaded cells**. Keep all three sections assigned to one patient.
2. Choose **Compare patients**. Use descriptive reporting, whole tissue, CD45p and the mean of eligible sections.
3. Generate and open **Trace a result from sections to patients**. Follow **patients.csv** into **results.csv**. The 32,973 input rows produce one patient estimate. Patient-level p-values and adjusted q-values stay blank.
4. For an example with independent patients, use **Try prepared IFM and LDA**. This simulated cohort supplies inputs missing from the Exemplar immune panel.

## Add results from the workspaces

In a preview, choose **+ Add analysis**. Start with **Explore**, select the original section, show a CD45p map and check the active population filter. Click **Add to report** beside the plot, then return to **Report**. You can also add results before generating the first preview.

| Workspace | What to add |
| --- | --- |
| Explore | Cell maps, embeddings, histograms and density plots |
| Analyze | PCA, embeddings, clustering, Delaunay and interactions |
| Populations | Gate previews, population counts, QC and cell labels |
| Compare | Distributions, heatmaps, cross-section measurements and patient tests |
| Spatial | kNN areas, connected clusters, neighborhoods, LDA topics and maps |
| Immune scores | IFM1, IFM2 and custom scores with component fractions |
| Figures | Composed figures including forest, volcano and bubble plots |

Use the matching section for slide and ROI reports. Select **Current section** for a multi-section analysis when available. Use a compatible cohort for full-batch results. Added results retain their original filters. If the underlying cells, gates or regions change, rerun the analysis and replace the older result.

## Edit and export

1. Open **Edit outline**. Use the arrows to reorder sections, uncheck sections to hide them and add short captions. Choose **Update report**.
2. Review the preview and confirm denominators, region order, comparison direction and caveats. Select **Save PDF** and download individual CSVs or the **Coded tables** ZIP. For separate PDF, PNG and JPG figures, enable figure export before generating the report.
3. Review captions and labels before sharing. Captions appear as entered. Hiding a core section can leave its tables in the ZIP.
4. Choose **Project → Save** to keep the current draft and run history. Wait for the file to download before choosing **? → Stop local session**.

### Which file should I keep?

| Goal | Save | How to use it |
| --- | --- | --- |
| Continue editing | `.mosaic-report` | **Project → Open…** restores the loaded data, gates, ROIs, QC, report settings, draft, added analyses, previous reports, CSVs and available model files. |
| Repeat settings on a new batch | **Recipe** | Load inputs and use **Load recipe**. Keep the original data and models separately. Recheck labels and add analyses again as needed. |
| Review or share results | **Save PDF**, **Download CSVs** or **Coded tables** | Review the files for sensitive information. A hidden PDF section can still have tables in the ZIP. |

Saved PDFs and CSVs reopen unchanged. When you revise a report, previously added analysis pages use a 200 dpi snapshot. You can still change captions and page order.

**If the preview says “Inputs changed”**, the report still shows results from the earlier inputs. Check your settings, rerun affected analyses, replace the old results in the outline and rebuild the report. Save the updated project. Mosaic Report does not watch source files on disk. Import a revised CSV again to use its new values.

For a project that fails to open, check for a completed `.mosaic-report` download. Leave the file intact. Version 2.2 accepts project format v1, up to 2 GiB compressed and 8 GiB unpacked. Use **Open Standard ZIP** for the original demo ZIP and **Load recipe** for saved settings from versions 2.0 and 2.1.

## Use your own data

Choose **Import cells** for CSVs, TSVs, a folder or ZIP. Check column mapping and section assignments. Use unique positive cell IDs within each physical section. Supply calibrated coordinates for spatial methods.

Choose **Import Mosaic Data** for a batch with gating, region membership or geometry and QC files. Keep each section’s files together. Check assignments in **Section details**, confirm gate scales and verify the eligible counts. Use a consistent patient code across repeated slides and visits.

See the [input guide and analysis methods](../README.md) for the file formats, aggregation rules and research prototypes.
