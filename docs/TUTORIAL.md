# Mosaic Report 2.5 · From single cells to a report

[Mini](#run-the-built-in-mini-tutorial) · [Save and reopen](#save-and-reopen-the-mini-report) · [Standard](#explore-the-downloadable-standard-cohort) · [Compare regions](#compare-regions-across-slides) · [Add a batch](#add-a-batch-to-a-saved-cohort) · [Templates](#choose-a-template-and-review-findings) · [Export](#edit-and-export)

Start with four simulated patients in Mini. Next, use Standard to investigate why two groups with equal whole-slide averages have different regional patterns. Finally, add a second batch and check that the original measurements are preserved.

**Open the app.** Download the [Windows x64 ZIP](https://github.com/jrlin1001/mosaic-report/releases/download/v2.5.0/Mosaic-Report-2.5.0-Win64.zip) and [verify its checksum](../README.md#get-started-with-25). Extract the entire Windows ZIP to a writable folder. Start **MosaicReport.exe** and keep the console open. The unsigned launcher includes Python and opens the app locally in your browser. You can also [run from source](../README.md#run-from-source).

**Read offline.** Save the [standalone HTML guide](https://github.com/jrlin1001/mosaic-report/releases/download/v2.5.0/Mosaic-Report-Tutorial.html) and open it in a browser, or use **Tutorial** in the app.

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

Exit Mini. Choose **Report → Download Standard** to generate `Mosaic-Standard.zip` locally and keep the ZIP intact. Select **Open Standard ZIP**. The study contains 24 simulated patients, 44 specimens and 52 sections. Of 384,000 cells, 364,800 pass QC.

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
- **If a check fails**, confirm the study and selected comparison, then repeat with a fresh ZIP from **Download Standard**. Save the validation CSV with your report to identify any differing rows. The checks demonstrate software behavior on simulated data and have no clinical interpretation.

## Compare regions across slides

Use **Compare ROIs** to study one section. To compare corresponding anatomy across patients, use **Cohort** with cell-level inputs. Summary tables alone cannot establish cell membership.

![The editable cohort menu in Mini offers Compare regions across slides and Practice adding a batch.](figures/editable-cohort.png)

1. Save your project. Open **Report → Try Mini** or **Open Standard ZIP**, expand **Try an editable cohort**, then select **Compare regions across slides**. Confirm that the simulated sections can replace the current cell workspace. The guided ground-truth checks stay in the separate tutorial.
2. Under **Compare patients**, review **Compare regions across slides**. The exercise selects baseline, QC, CD8ap, tumor center and invasive margin. With your own cells, enable the same option and select two or more categories. You can also choose epithelium, stroma, TLS or lymphoid aggregates, perivascular tissue or a custom category.
3. Review the suggested matches for **All sections**. Choose an individual section to override or exclude an assignment. For example, assign two center masks to **Tumor center** and leave a tissue artifact unassigned. Local custom names stay in the private project. Exports use codes such as **Custom 1**.
4. Select **Generate report**. In Standard, both groups average 6.80% CD8a positivity across whole tissue. The center comparison favors group A by 7.97 percentage points, while the margin comparison favors B by the same amount. Follow a regional estimate back to the contributing patients and sections in the report preview.

![Standard at baseline. Paired CD8a percentages decline from center to margin in group A and rise in group B.](figures/standard-paired.svg)

Each line joins two measurements from one simulated patient. The short horizontal bars mark group means. Look for the reversal between groups before checking `regional_results.csv`.

Masks in one category form a union within a section. Different categories can overlap. A shared cell may contribute to each, so avoid summing regional counts. Whole tissue includes eligible unassigned cells. Missing or empty regions do not contribute zeroes. Check the QC selection, minimum measured cells, visit and repeat rules before comparing denominators. Each patient contributes once per arm for a given estimate.

| File | What to check |
| --- | --- |
| `regional_mapping.csv` | Which section masks contributed, where regions were missing or empty, and how many cells overlapped |
| `regional_measurements.csv` | Section measurements and denominators after QC |
| `regional_patients.csv` | Heatmap row, patient value, region minus whole-tissue value, and fold enrichment when defined |
| `regional_pairs.csv` | Within-patient gradients for all available region pairs, calculated as the first region minus the second |
| `regional_heterogeneity.csv` | Range and sample standard deviation across measured regions, excluding whole tissue |
| `regional_results.csv` | Patient counts, group estimates, effects and uncertainty behind regional comparisons |

Paired plots highlight center and margin when available. The paired differences describe anatomical contrasts, without measuring distance. Volcano plots require an estimable comparison. Regional measurements can include marker means, single and joint gate fractions, and spatial topics. IFM uses its own specimen-level compartments and cutoffs.

## Add a batch to a saved cohort

1. Save your current work. In Mini or Standard, open **Try an editable cohort → Practice adding a batch**. Confirm the replacement. Keep the downloaded held-out ZIP intact. **Held-out ZIP** downloads another copy.
2. Choose **Generate report** and **Project → Save**. Reopen the saved project with **Project → Open…**. From the starting report, choose **Add a batch → Choose files or ZIP**. Select the held-out ZIP. With your own data, choose the incoming Mosaic Data exports or cell tables and check the section assignments.
3. Choose **Review update**. Verify patient and specimen links, marker names, new regional labels and model availability. Match only equivalent markers with compatible units and preprocessing. Choose **Review mappings** after a change. Confirm any returning patients or specimens. Correct conflicting assignments using **Back to files**.
4. Select **Append and update report**. Compare the new report with the original under **Session runs**. Use **Project → Save as…** to keep both runs and their downloads in a new project file.

![Mini batch review showing two new patients, three specimens, zero duplicates, 16 gates and the saved IFM and spatial LDA models.](figures/mini-batch-review.png)

**Why do three sections add only two patients?** In Mini, MS002 has two visits and MS004 has one. The saved baseline comparison excludes the follow-up visit from its estimate. All three sections stay in the project.

| Exercise | Patients | Sections | Previously measured values checked |
| --- | --- | --- | ---: |
| Mini | 2 + 2 = 4 | 5 + 3 = 8 | 184 |
| Standard | 16 + 8 = 24 | 32 + 20 = 52 | 1,232 |

These counts use the supplied center and margin exercise. In Standard, filter `update_results.csv` to `gate:CD8ap` and `Tumor center`. The baseline A minus B difference changes from +7.88 to +7.97 percentage points, and the number of patients per group increases from 8 to 12. The update reuses 16 gates, IFM1 and IFM2 reference cutoffs and the fitted spatial LDA topics. It skips identical sections and blocks conflicting ones. Inconsistent section-specific gate thresholds need review. Repeat sections may change an existing specimen’s pooled IFM or a returning patient’s estimate. The update checks original measurements and unaffected patients before replacing the active study. A failed review or calculation preserves the earlier report.

**Read the change summary.** Compare eligible counts, effect estimates, confidence intervals and adjusted p-values in `update_results.csv`. Check `update_summary.csv` for counts and `update_patients.csv` for patient-level changes. `update_models.csv` records fitted model checks where applicable. `update_batches.csv` describes patient means within acquisition batches before visit pairing. Patients may occur in multiple batches. These summaries provide no batch correction or causal estimate.

**Before sharing**, regenerate added analysis snapshots that should cover the new cells. Earlier PDFs and CSVs remain fixed. Keep the unencrypted project private and inspect coded outputs for linkable labels or small groups.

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

## Choose a template and review findings

Use an editable study to try different designs. The guided ground-truth exercises have fixed settings.

1. Save your work. Open **Report → Try Mini → Try an editable cohort → Compare regions across slides**. Confirm replacement of your loaded cells.
2. Choose **Cohort overview** under **Report template**. Keep **Scientific report** under **PDF format** and generate the report.
3. Open **Edit outline & findings**. Under **Review findings**, select **Download source CSV** for the first statement. Count row 1 from the first record below the header. Match the feature, tissue region, arm order, eligible patient counts and values. Use **View section** to inspect an included figure.
4. Try editing one statement and hiding another. Choose **Update report**. The PDF marks author edits. Compare the original and revised text in `findings.csv`. Use **Reset** to restore the calculated text.
5. Save the project and try **Executive summary**. Check `report_sections.csv` for included pages and why other figures were omitted. A template change or **Reselect automatically** resets the automatic selection and finding edits. Recheck the new version. Earlier generated reports stay in the history.

| Study | Available templates |
| --- | --- |
| Single section | Single slide |
| Several regions within one section | ROI comparison |
| Any cohort | Cohort overview, Immune microenvironment |
| Two independent groups | Treatment response |
| Paired visits | Longitudinal study |
| Any mode | Custom |

**Executive summary** selects up to two pages, **Scientific report** up to ten and **Comprehensive report** all available pages. Added analyses and manual inclusions can extend the automatic limits. Use the outline to include more pages of a section, move a section or change its caption.

The app drafts up to three statements from coded measurements in a fixed order. It uses the study design and available features without ranking results by significance. For immune reports, enable IFM and spatial LDA during analysis. Choosing a template changes the presentation of available results. It does not fit a model. A new batch regenerates the findings, so review them again.

Use simulated Standard data to check the sign of the regional difference. At baseline, the CD8a-positive fraction in A minus B differs by about +7.97 percentage points in the tumor center and −7.97 at the margin. Both whole-slide means round to 6.80%. Describe the locations and groups explicitly. To verify this result, find the tumor center in `findings.csv`, then open the indicated record of `regional_results.csv`. Check that `feature` is `gate:CD8ap`, `na` and `nb` are both 12, and `effect` rounds to +7.97. Calculate differences from unrounded means. These simulated measurements do not establish a treatment effect.

## Edit and export

1. Open **Edit outline & findings** (or **Edit outline** for a report without findings). Use the arrows to reorder sections, uncheck sections to hide them and add short captions. Choose **Update report**.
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

For a project that fails to open, check for a completed `.mosaic-report` download. Leave the file intact. Version 2.5 accepts project format v1, up to 2 GiB compressed and 8 GiB unpacked. Use **Open Standard ZIP** for the original demo ZIP and **Load recipe** for saved settings from versions 2.0 and 2.1.

## Use your own data

Choose **Import cells** for CSVs, TSVs, a folder or ZIP. Check column mapping and section assignments. Use unique positive cell IDs within each physical section. Supply calibrated coordinates for spatial methods.

Choose **Import Mosaic Data** for a batch with gating, region membership or geometry and QC files. Keep each section’s files together. Check assignments in **Section details**, confirm gate scales and verify the eligible counts. Use a consistent patient code across repeated slides and visits.

See the [input guide and analysis methods](../README.md) for the file formats, aggregation rules and research prototypes.
