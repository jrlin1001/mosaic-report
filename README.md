# Mosaic Report 2.5

[Windows x64 ZIP](https://github.com/jrlin1001/mosaic-report/releases/download/v2.5.0/Mosaic-Report-2.5.0-Win64.zip) · [SHA-256](https://github.com/jrlin1001/mosaic-report/releases/download/v2.5.0/Mosaic-Report-2.5.0-Win64.zip.sha256) · [Illustrated tutorial](https://jrlin1001.github.io/mosaic-report/) · [Offline guide](https://github.com/jrlin1001/mosaic-report/releases/download/v2.5.0/Mosaic-Report-Tutorial.html)

Mosaic Report turns single-cell tables from multiplexed tissue imaging into illustrated PDFs and downloadable CSVs. Run it locally with a CSV, a collection of sections, or [Mosaic Data](https://github.com/jrlin1001/mosaic-data) exports containing gates, ROIs and QC. Maps use cell centroids. Use Mosaic Data for image review and annotation.

## Get started with 2.5

Choose a template to select figures automatically and draft up to three findings from your measurements. [See what changed](docs/Release-2.5.0.md).

1. Download the [Windows package](https://github.com/jrlin1001/mosaic-report/releases/download/v2.5.0/Mosaic-Report-2.5.0-Win64.zip) and [checksum](https://github.com/jrlin1001/mosaic-report/releases/download/v2.5.0/Mosaic-Report-2.5.0-Win64.zip.sha256). In PowerShell, run `Get-FileHash .\Mosaic-Report-2.5.0-Win64.zip -Algorithm SHA256` and match the result to the checksum.
2. Extract the entire Windows ZIP to a writable folder. Start **MosaicReport.exe** and keep the console open. The unsigned launcher includes Python and opens the app locally in your browser.
3. Select **Report → Try Mini** to use the built-in study, or download the [Standard cohort](https://github.com/jrlin1001/mosaic-report/releases/download/v2.5.0/Mosaic-Standard.zip) and choose **Open Standard ZIP**. Leave the study ZIP intact.

For other systems, [run from source](#run-from-source). To reproduce the Windows package, follow the [build and test instructions](docs/Windows-local.md).

### Assemble a report

1. Save any open project. Select **Report → Try Mini → Try an editable cohort → Compare regions across slides**. This replaces the current cell workspace.
2. Choose **Cohort overview** and **Scientific report**, then generate a report. Choose **Executive summary** for up to two automatic pages, **Scientific report** for up to ten, or **Comprehensive report** for all pages. Your manual selections and added analyses can extend a short report.
3. Open **Edit outline & findings**. Verify the source CSV and row for each statement. Change the text, restore the original or hide a finding. Use the arrows and checkboxes to arrange figures. Select **Update report**.
4. Download the PDF and **Coded tables**. Inspect `findings.csv` for evidence and edits, and `report_sections.csv` for page ranges and selection decisions. Check all wording and identifiers before sharing.

[Try the template exercise](docs/TUTORIAL.md#choose-a-template-and-review-findings). The guided Mini and Standard exercises keep their predefined designs for comparison with ground truth.

## Compare regions and grow a cohort

In the simulated Standard cohort, both groups average **6.80% CD8a-positive cells** across whole slides. Looking separately at tumor center and invasive margin reveals differences in opposite directions.

[![Baseline CD8a positivity in Standard. Group A has 12.00% in the tumor center and 4.01% at the margin. Group B has 4.02% in the center and 11.98% at the margin.](docs/figures/standard-cd8.svg)](docs/TUTORIAL.md#compare-regions-across-slides)

- **[Compare regions across slides](docs/TUTORIAL.md#compare-regions-across-slides)** in **Cohort → Compare patients**. Match different ROI names to the same anatomy. Review paired dots, patient heatmaps, regional volcano plots, enrichment, gradients and heterogeneity. Download the underlying section and patient tables.
- **[Add a batch](docs/TUTORIAL.md#add-a-batch-to-a-saved-cohort)** from a saved cell-based cohort report. Check duplicates, patient links, marker names and region labels. Reuse compatible gates and frozen IFM and spatial LDA models. Compare batches, eligibility, effect sizes and uncertainty while keeping the previous PDF and tables.
- **Practice locally** with **Try Mini → Try an editable cohort → Practice adding a batch**. Generate a report with two patients, save, reopen and add the other two. Save your current project first because the editable exercise replaces the loaded cells.

## Save a project and reopen it later

1. Choose **Project** in the header, enter a **Project name** and click **Save**. Your browser downloads a `.mosaic-report` file. Check that the download finished before closing the app.
2. To try a different gate or comparison, use **Save as…** to name a separate copy. Each save starts a download. Keep track of the latest file if your browser adds a number to its name.
3. Launch **MosaicReport.exe** again and choose **Project → Open…**. Select the saved file and confirm. Save any current work before using **Open…** or **New**, since either replaces the workspace.

The project includes the loaded cells, gates, ROIs, QC, report settings, draft, added analyses, saved reports and their output files, including CSVs and fitted models when present. A guided Mini or Standard project also restores the active exercise, preview page and checks. [Try saving and reopening Mini](docs/TUTORIAL.md#save-and-reopen-the-mini-report).

Saved PDFs and CSVs reopen unchanged. When you revise a report, previously added analysis pages use a 200 dpi snapshot. You can still change captions and page order.

**Keep projects private.** A project is an unencrypted archive. It can contain original identifiers, labels and data from your main workspace even when a demo is on screen. Open only trusted projects. Review the PDF and coded tables separately before sharing them.

A project captures the workspace at save time. Editing an external CSV does not update it. To use revised files, import them again. If **Inputs changed** appears, the preview still shows the saved results. Review the inputs, rerun affected analyses and rebuild the report before sharing it.

Project format v1 supports up to 2 GiB compressed and 8 GiB unpacked. You can still load v2.0 and v2.1 recipes with their source data to repeat a run.

## Check a report against ground truth

Select **Single slide**, **Compare ROIs** or **Cohort**, then choose **Generate report → Check ground truth**. Inspect expected and observed values. Use **Validation CSV** to keep the checks and **Save PDF** or **Coded tables** for the report and supporting data.

| Guided study | Patients | Sections | Cells passing QC | How to open |
| --- | ---: | ---: | ---: | --- |
| Mini | 4 | 8 | 7,125 of 7,500 | **Try Mini** works offline. |
| Standard | 24 | 52 | 364,800 of 384,000 | **Download Standard** generates `Mosaic-Standard.zip` locally, then **Open Standard ZIP**. Keep the file intact. |

**Try this in Standard.** In Cohort, compare **Baseline · center** and **Baseline · margin**. CD8a positivity averages 6.80% across the whole section in both groups. The difference between groups A and B is +7.97 percentage points in the center and −7.97 at the margin. For **Paired visits · center**, the 20 patients with both visits average a +1.99 point change.

Both studies use simulated cells with gates, QC, overlapping regions, IFM1, IFM2 and frozen spatial LDA topics. A pass checks defined calculations for the selected example. The [tutorial](docs/TUTORIAL.md) explains how to interpret spatial recovery and why Mini is suitable for practice only.

To change the analysis settings, choose **Input ZIP** and **Exit tutorial**. Use **Import Mosaic Data** in a fresh session to open the ZIP as a normal batch.

## Practice on MCMICRO Exemplar-001

The main workspace includes MCMICRO Exemplar-001 cells. In a new session, choose a mode under **Report** and select **Use loaded cells**.

| Report | Question | Check with Exemplar-001 |
| --- | --- | --- |
| **Single slide** | Which markers and cell classes are present in this section? | With QC off, 2,198 of 10,991 cells pass the example CD45 gate. |
| **Compare ROIs** | How do regions differ within the same section? | Four overlapping ROIs contain 1,492 distinct cells. The first two differ by 72.2 percentage points for CD45. |
| **Cohort** | How do sections contribute to a patient, group or paired visit? | The original and two copies produce three sections and one patient. Use descriptive reporting. |

## Include an analysis

Choose **Add to report** beside a plot or result in Explore, Populations, Compare, Spatial, Analyze, Immune scores or Figures. To start from a preview, click **+ Add analysis**. A saved result retains its original section, filters and settings. Use a matching section for slide and ROI reports. Return to **Report**, choose **Edit outline & findings** and reorder, caption or hide sections. Choose **Update report** to refresh the preview and downloads. You can also collect analyses before generating the first preview.

Download the PDF, individual CSVs or the **Coded tables** ZIP. Optional figure exports include PDF, PNG and JPG. Check captions, marker names and every file before sharing. Captions are included as entered. Hiding a core PDF section can leave its source tables in the ZIP.

Choose **Project → Save** to keep editing the draft later. To reuse just the settings, save a recipe. Keep source data and any fitted models with the recipe and recreate the added analyses when repeating the run. The [illustrated tutorial](docs/index.html) is bundled in the app and opens from **Tutorial**.

## From a single-cell table to a cohort report

Start in **Report → Cohort**. The full workflow runs in Mosaic Report. Use Mosaic Data first if you want to check cells on images, draw regions, or review gating and QC interactively.

```mermaid
flowchart TD
  C["Single-cell CSV or TSV"] --> I["Link cells to sections, specimens and patients"]
  C --> D["Optional image review in Mosaic Data"]
  D --> B["Import batch with gates, ROIs and QC"]
  B --> I
  I --> F["Check QC and select markers"]
  F --> S["Measure sections and regions"]
  F --> M["Optional specimen IFM or shared spatial LDA"]
  M --> P["Combine repeats within each patient and arm"]
  S --> P
  R["Existing slide summaries"] --> P
  P --> A["Summarize patients or compare groups or paired visits"]
  A --> T["Trace results and export PDF, CSVs and recipe"]
```

1. **Import.** Choose **Import cells** for one long table, multiple files, a folder or a ZIP. Verify the detected headers or select overrides. Click **Review sections**. Patient codes must identify the same person consistently across the study. If a code is only unique within one site, qualify it before pooling. Review the slide, section, patient and group in each row. An explicit patient code can cover many sections. Never assign a new patient to each repeated slide.
2. **Prepare cells.** Check the numbers of cells, physical sections and patients. Inspect assignments locally. Select QC and the region, then choose means or existing positive fractions. An optional raw cutoff adds a separate gate such as CD8ap for CD8a. Choose inclusive or strict comparison. No cutoff is inferred for user data. Unmeasured cells do not enter that marker's denominator. For more complex gates or QC, edit the loaded cells in **Populations** or **Data** and return via **Data → Prepare report**.
3. **Compare patients.** Choose an independent group comparison, paired visits or a descriptive summary. Set a minimum cell count and a rule for repeated sections. The default averages eligible section values within each patient. The weighted option uses the eligible cell count for that measurement. Patients always carry equal weight in the group mean. For longitudinal data, select the intended visit or use complete pairs. Optional IFM uses annotated tumor center and invasive margin compartments and pools cells by specimen. Spatial LDA needs calibrated coordinates and a common ordered vocabulary of calls or counts.
4. **Report & tables.** Generate the report and open **Trace a result from sections to patients**. Change the measurement or region to audit its patient values and contributing sections. Export the PDF, individual CSVs or the **Coded tables** ZIP. The recipe saves the analysis settings and raw cutoffs. Reload the same input and verify its mapping and codes before applying a recipe. The PDF and coded tables still need disclosure review.

### What to include

| Columns in the [simulated example](demo/Single-cell-study.csv) | Role |
| --- | --- |
| CellID, slideName | Positive integer cell key unique within a physical section. A local ID can recur on another slide. Map section or field when one slide contains independent coordinate frames. |
| patient_id, sample | Patient is required by analysis and can be assigned at import. Specimen is optional and defaults to slide. Distinct patients must have distinct codes. |
| cohort, batch | Optional group and batch. Response takes precedence over cohort. A visit or timepoint column enables paired analysis. |
| CD8a and other channels | Continuous means, existing 0/1 calls or report-only thresholds. Select scientific features and review any labels before export. |
| QC_Pass, ROI | Optional pass flag and regional membership. Without a QC filter all cells enter. Without regions use whole tissue. |
| X_centroid, Y_centroid, Region, Phenotype | Optional spatial inputs. The example coordinates are in micrometers. Region 1 marks tumor center and 2 marks invasive margin. |

### Reproduce a comparison in one minute

Choose **Try raw example → Compare patients → Generate report**. This replaces the current cell workspace after confirmation if it contains user data. The example uses 2,372 synthetic cells, 2,257 passing QC, nine slides, eight patients and two groups. It supplies a raw cutoff of **500 for simulation only**. With the default whole-tissue CD8a gate, one patient's sections yield 32/244 and 91/308, or 13.11% and 29.55%. Their mean is 21.33%. The group means are 18.31% and 27.52%, a difference of −9.21 percentage points for A minus B. Reopen the comparison with cell weighting to see the repeated patient's value change to 22.28%.

Follow the same measurement across **measurements.csv** (fraction per section), **patients.csv** (percentage per patient for gates), and **results.csv** (group estimates and contrasts). **gate_summary.csv**, **batch_qc.csv** and **roi_summary.csv** document the input counts. The simulated numbers demonstrate software behavior only.

## Import a Mosaic Data batch directly

Use **Report → Import Mosaic Data** to open a folder, one or more ZIPs, or multiple loose exports. You can also start in **Data → Mosaic Data batch**. The local app recognizes the files from Mosaic Data v1.7.0. A batch can be an ordinary folder of exports. No intermediate workbook, renaming or CSV joins are needed.

1. In Mosaic Data, export **All cells** (or **Export merged CSV**) once per section. Include the accompanying files you want to use. Keep repeated filenames in separate slide folders. The Report importer also accepts matching slide prefixes, a shared gate table and the existing batch manifest. Select just one full measurement table per section.
2. In Report, check the detected slide, patient code and group. **Section details** shows file assignments, specimen, visit, batch, spatial calibration and LDA role. If a match is ambiguous, assign the file here. A shared cell ID sequence is insufficient evidence of a match. Compare the source slide and segmentation run before continuing.
3. Supply missing patient codes in the review grid or include existing metadata. Use the same code for repeated sections. Only use the slide-ID shortcut if every slide represents a different patient. Group names are optional for descriptive reports. Choose **Import and continue**. The app validates the entire batch before replacing or adding sections.
4. Check the QC switch and ROI selector. All cells stay in the local workspace. The initial report includes only passing cells when all sections have QC. With partial coverage the filter starts off. If enabled, sections without QC are excluded. Multiple ROIs default to a union that counts each cell once. Select one ROI or disable the split as needed. These regions do not define IFM compartments.
5. Select **Generate report**. Under **Download CSVs** choose any table individually or use **Coded tables** to save them together with settings and models. Choose **Project → Save** before closing if you plan to resume the work.

| Native file | Treatment |
| --- | --- |
| Mosaic-Data-cells.csv or Mosaic-Data-joined.csv | Keeps original measurements and applied calls. One table per coordinate frame with unique positive cell IDs. Selected-cell exports alone cannot establish whole-tissue denominators. |
| gates.json | Restores thresholds, operators, joint gates, locks and approvals. Existing calls must agree. Missing marker calls are omitted from that marker’s denominator. |
| gateTable.csv or gateTable.xlsx | Matches cutoffs by slide. Including this file applies recorded cutoffs. Confirm CyCIF (strict), natural log (inclusive), or raw (inclusive) because the wide file does not encode the operator. Check the selected slide under Section details. |
| Mosaic-Data-ROI-membership.csv | Joins every ROI column by CellID within the section and preserves overlaps. Use this file when geometry and cell coordinates are in different frames. |
| Mosaic-Data-ROIs.csv or GeoJSON | Builds membership from area shapes in the original coordinate frame and preserves QC roles. Supplied memberships must agree. When QC is absent, explicit include/exclude roles can supply ROI-only QC, which is flagged. |
| Mosaic-Data-QC.csv | Imports status, pass flag, individual checks and reasons by CellID. Blank inactive checks stay inactive. Existing flags must agree. Reasons stay local to the cell workspace. |

For an existing manifest use **path** relative to the manifest. An optional slide metadata CSV can instead use **slideName**, **patient_id** and **Response** when slide names match uniquely. For a multi-slide export without slideName, folder names or table stems supply initial keys. Use **Batch settings** to set a shared pixel size or change whether to append sections. Local staging accepts up to 2 GiB per expanded file, 16 GiB per selection and 10,000 members, subject to available memory.

### Download tables

Each report offers **results.csv**, **patients.csv**, **measurements.csv**, **cohort_counts.csv** and **region_counts.csv**. Available additional tables include **batch_counts.csv**, **ifm_components.csv**, **topic_weights.csv**, **exclusions.csv** and **changes.csv**. The preview of a Mosaic Data batch also offers the following tables when applicable.

| File | Contents |
| --- | --- |
| batch_qc.csv | Total and eligible cells per coded section, pass, review and fail counts and counts flagged by active checks. Individual checks may overlap. |
| gate_summary.csv | Positive and measured cells before and after the QC selection, eligible fraction and lock or approval status for selected imported and report-time gates. |
| roi_summary.csv | Per-area and union membership, QC passing and eligible counts by coded section. ROI codes are shown alongside local names on the comparison screen. |

These three import checks cover whole sections in the selected analysis, before the minimum measurement count and patient aggregation. Their eligible counts reflect the QC switch. Do not sum overlapping areas. Report downloads omit source filenames, patient identifiers, free-text reasons and original imported ROI labels. Review marker names and small groups. The separate Data workspace export retains original cell-level fields. A coded result ZIP cannot substitute for the original batch.

## Generate a cohort report

1. Open **Report → Cohort → Try prepared IFM and LDA → Generate report** to run a simulated cohort with 12 independent patients, two sources, explicit regions, IFM1 and IFM2, spatial LDA and graph interactions. Inspect any page with the page selector. This example is separate from the three identical Exemplar fields in Explore.
2. For a real study, choose **Report → Cohort → Choose files** for slide summaries. For cell data, choose **Report → Cohort → Import cells** or **Data → Prepare report** for loaded tables. The prepared IFM and LDA example leaves the current cell workspace intact.
3. Choose two independent groups, paired visits, or descriptive summaries. Confirm the order of A and B. Select the primary source and optionally compare individual sources and the pooled set. Set a minimum eligible cell count, sections to average within each patient and regions to include. Test the same comparison after changing the repeat rule to check sensitivity.
4. Select **Generate report**. Review scope and counts, caveats, aligned forest plots, patient dots, co-expression, topics, interactions, optional immune scores and methods. Available modules and table length determine the page count. Enable volcano plots or separate figures before generating the report. Figures export as vector PDF and 300 dpi PNG and JPG plates.
5. Save **PDF**, **Recipe**, and where appropriate **Coded tables**. Use **Project → Save** to retain run history between sessions. The ZIP contains aggregate results, coded patient and section measurements, model outputs where available, checksums and run settings. The recipe stores analysis settings. Reopen the inputs and use **Load recipe** to rerun. Recheck coded group and source assignments, especially if the set of labels changes. Use the previous-run selector for numerical changes within a session.

### Add a batch to a study

Open the saved cell-based cohort and choose **Add a batch**. Review patient links, duplicate sections, gates, regions and visit labels. Confirm the proposed additions and check the update summary against the earlier report. The original report stays in the history. Review regenerated findings before sharing the new version.

For a manual comparison, load both sets of sections together under **Choose another cohort**, reuse the earlier recipe and frozen models, and select the prior run under **Output**. The coded ZIP includes **changes.csv** when results change. For summary tables, omit topic comparisons if the original fitted model cannot be verified.

### Accepted inputs

- **Gate names** — Single-marker calls such as `Trop2p`, `EpCAMp` and `pERKp` belong to the single-gate family. For co-expression, include both component gate columns alongside their combined call, or separate the two names with `+` or `_`, as in `Trop2p+EpCAMp`. Legacy CD pairs such as `CD3epCD8ap` are recognized directly. Family assignment affects adjustment for multiple testing. Rerun older analyses if these assignments changed.
- Use the same patient key across files and sources. **Whole.csv** needs one row per slide, with **slideName**, **patient_id** (or **patient** or **patient_provider_label**), **GroupCount** and measurements. Use **Response** or **cohort** to define groups. Optional columns include sample, source, batch, timepoint and section. A missing sample ID defaults to the slide name. Patient and slide IDs are required.
- Add **InsideROI.csv** and **OutsideROI.csv**, or set the **scope** column to Whole, InsideROI or OutsideROI. Empty regions are omitted. Counts and count-weighted fractions must reconstruct whole tissue when both regions are supplied. Missing regions remain unavailable. Report measurements include mean_CD3ep, mean_CD3epCD8ap, mean_topic1 and similar fractions in [0,1]. Imported mean_IFM1 and mean_IFM2 must be complete 0–4 scores. Summary rows cannot recover cell positions, refit LDA or compute new immune scores.
- A coded input ZIP can contain the three CSVs and **Cohort.mat**. Only these four names are read. The results ZIP is a separate output format. Portable MATLAB v5 summaries use string vectors slideName, patient_id, Response, feature (without mean_ prefix) and region, GroupCount [slide, region] and fraction [slide, feature, region]. Optional **arrayClusterScore** is [reference, query, slide] with **labelp** in matching marker order. Optional topicWeights [marker, topic] uses topicMarkers. Pair-only MAT files require matching whole-slide CSVs. Use a trusted numerical export, not an entire v7.3 workspace. No MATLAB script is executed.
- Cell tables use the existing batch manifest. Include patient, sample, cohort or response, timepoint, source and batch. Physical spatial analysis requires calibrated coordinates. Define positive gates in Populations first. Marker lists accept numeric columns. Binary markers become positive fractions. Joint gates are percentages of all eligible cells in the scope. A positive ROI value means inside, zero outside. Check ROI assignment before analysis. The explicit report QC switch restricts the input to QC_Pass = 1. Explore selections and filters do not silently limit the report.

### Research prototypes and statistics

- **Spatial LDA** fits one model to the selected training sections with four offset grids. Apply-only sections do not train it. Save model/fitted.npz in the coded bundle, then attach it with the same ordered calls, topic count and window to apply it to another batch. The report shows topic weights and fractions of assigned cells. Refit topics can have different meanings. Imported topic numbers require confirmation of a common model. The application rejects cross-run comparisons when topic weights or unverified topic inputs change.
- **IFM** uses explicit tumor-center and invasive-margin labels, reviewed binary gates, cohort medians, frozen cutoffs or the Orion CRC reference. Choose a custom four-term model when appropriate. The primary and sensitivity sets share one model and scoring reference when analyzed together. Keep model/reference.json and ifm_components.csv. A generic tumor ROI or outside-only band does not define the two IFM compartments. Inspect skipped specimens before interpreting any score. The Spatial tab adds region estimation and separate per-cell review of numeric coordinates.
- **Interactions** retain directional imported scores separately from unordered distance-limited Delaunay contact enrichment. The latter compares observed counts with the mean of label permutations within one section and region. Section-level p and q in measurements.csv are distinct from between-patient rank tests in results.csv.
- Each patient contributes one value per comparison arm, scope and measurement. Repeat rules average section values equally or by eligible cell counts, or require a single specimen. IFM scores first pool sections belonging to a specimen. Independent groups use two-sided Mann–Whitney tests. Paired visits use signed-rank tests on complete pairs. Effects are differences of means, in percentage points for fractions. Ratios require a nonzero denominator. Pointwise 95% intervals resample patients or complete pairs 10,000 times. BH correction covers tested features within each analysis set, region and family. Sparse comparisons remain descriptive. The pooled cohort overlaps its component sources.

### Privacy and reproducibility

Report exports replace IDs with random codes. Project files retain the underlying identifiers. Group, visit, source and batch labels are coded, with R, NR and A–D kept as standard group labels. No lookup key, source filenames, clinical free text, cell coordinates, individual specimen maps or original images are embedded in the report. Marker labels, small groups, anonymous points and detailed measurements may still be recognizable. Review before sharing. Keep the results ZIP private. **Export data** elsewhere in the app is a separate full-data export and preserves source fields. Use Explore for linked coordinate maps.

### Scientific plots

- **Volcano.** Choose **Compare → Patient tests** and run a comparison. Select **+ Volcano plot** to plot signed differences of patient means against −log₁₀(BH q). Under Figures, edit the significance column, absolute effect cutoff, significance threshold and label count. Choose raw p if appropriate. Zero values use triangles above the largest finite significance for display only. A difference of means and a log₂ fold change have different interpretations. Label imported effects accordingly.
- **Forest.** Select **+ Forest plot** for group A minus group B with pointwise 95% percentile bootstrap intervals. Patients are resampled 10,000 times with seed 42. Matched timepoints resample complete pairs. Rank-test p and BH q retain their original definitions. Interpret small-cohort intervals cautiously. To display externally estimated odds or hazard ratios, map the estimate, lower and upper confidence limits and use a logarithmic axis with a reference at 1.
- **Bubble.** In **Figures → Add panel**, choose Bubble and a grouping column. Area represents the fraction strictly above the specified threshold among measured cells. Color represents the mean. For a binary gate use cutoff 0. You can also map X, Y, size and color from existing columns or an external summary CSV.

All three support preview, multi-panel PDF/PNG/JPG and optional plotted source data. Patient comparisons and external tables are pinned snapshots. Run fresh tests after input changes. Place only whole-section panels in a per-section export queue.

### Orion immune scores

Choose **Spatial → Immune scores** after choosing sections and the desired population. The six small tables in [demo/immune](demo/immune) are entirely synthetic. Import their folder with its manifest, choose both models, use Region labels 1 and 2 and the selected cohort medians. The six scores in manifest order are 0, 1, 2, 2, 3 and 4 for each model. The Exemplar field lacks the required immune panel.

| Model | Tumor center (CT) | Invasive margin (IM) |
| --- | --- | --- |
| IFM1 | CD3ε, CD8α | CD3ε, CD8α |
| IFM2 | α-SMA | CD45, PD-L1, CD4 |
| Custom | Choose any four distinct gated marker and compartment pairs in total | May include CD45RO or other calls |

**Inputs.** Use reviewed binary 0/1 calls from the Populations tab or imported columns. For each component divide the positive cell count by all eligible cells in its compartment. Use the same marker and compartment definitions in each dataset. A missing call must be resolved before scoring. Each compartment must be present for a complete score. Select one sample per patient for a patient-level reference, or keep independent specimen IDs to use specimens as the reference units. Counts pool across sections sharing dataset, patient, sample and timepoint. The slide name substitutes for a missing sample. Spatial calculations stay inside each section.

**Region choices.** Use existing labels or two disjoint binary membership columns for previously annotated regions. For an estimate based on calibrated cell positions, use a pan-CK gate and a majority among 25 nearest cells including the anchor. Each cell within 100 µm of the nearest opposite-class centroid belongs to the IM on either side. The remaining tumor cells form CT. This approximates the paper's interface using points. Its results depend on cell spacing and tissue gaps. The ordinary kNN Region 2 is an outside-only band. The app does not reconstruct image masks or perform the paper's visual gating review.

**Scoring.** The default computes four component medians using complete specimens in all selected sections or a named reference cohort. A fraction must strictly exceed its cutoff to score 1. Equality scores zero. Add the four votes. Low is 0–2 and High is 3–4. Use **Export score ZIP** to save scores, numerators, denominators, thresholds, votes, section counts and settings. Use its **reference.json** to apply fixed cutoffs to a new batch with matching definitions. A new IFM_Region column marks CT (1), IM (2) or outside (0). Filtered cells remain blank. Each run is retained as a snapshot in the batch export.

**Reference choices and validation.** The Orion CRC preset uses the eight medians from the [40 published specimens](https://github.com/labsyspharm/orion-crc/blob/main/matlab-sumAllsample-20220710.mat). Scoring these normalized fractions reproduced all 40 ImmunoScore values and all 40 ImmunoScorePlus values. To repeat the check, install h5py alongside the source environment and run `python tools/validate_orion.py matlab-sumAllsample-20220710.mat`. The separate [fixed MATLAB IFM1 example](https://github.com/labsyspharm/orion-crc/blob/main/ImmunoScore_IFM1_calculation.m) uses CD3 CT 3%, CD8 CT 2.5%, CD3 IM 20% and CD8 IM 7%. It agrees with 22 of the 40 saved IFM1 values. Select it only to reproduce that script's threshold rule.

These are research image feature models from [Lin et al., Nature Cancer 2023, Fig. 4 and Methods](https://www.nature.com/articles/s43018-023-00576-1). The check covers scoring from published fractions only. No clinical Immunoscore assay equivalence, gating equivalence, boundary validation or prognostic validation is claimed.

## Start on Windows

1. Extract the **entire ZIP** to a short writable path such as `C:\Mosaic`. Keep the runtime folder beside **MosaicReport.exe**. The x64 launcher is unsigned and includes Python, numerical libraries and the demo. You need a modern browser. No separate Python installation is required.
2. Open **MosaicReport.exe** and keep the console open. The app launches a temporary session at a unique address on 127.0.0.1. If the browser stays closed, open the address printed in the console.
3. Try **Report → Cohort → Try prepared IFM and LDA → Generate report**. For the original cell workflow, in **Explore**, click **CD45pECADp**. Both the cell map and UMAP highlight 510 cells. Drag a rectangle or lasso to change the selection. Shift adds and Alt subtracts. The sidebar population and QC filters change the displayed scope. Highlighting cells leaves the denominator unchanged.
4. In **Spatial**, click **Run analysis**. The demo uses one training section and two application sections. Inspect areas, clusters, distances and topics in the map selector. Select **Save model** to reuse the fitted LDA model.
5. Select **+ Figure** on a plot. Add another plot, then open **Figures** to set dimensions, preview the layout and export it. Use **Export data → Entire batch** for the tables, models and analysis settings.
6. Download the outputs you need and choose **Project → Save** to resume later. Use **? → Stop local session**, or press Ctrl+C in the console. Closing the tab alone leaves the local server running. The app keeps working data in memory and temporary storage for this session. Input files are never edited.

## Workspace

| Tab | Tasks |
| --- | --- |
| Report | Build a slide, ROI or cohort report, add analyses, edit the outline, preview the PDF and download tables. |
| Data | Import files, folders or a batch manifest. Map IDs and coordinates, edit sample metadata, join additional columns by ID, import ROI geometry and run QC. |
| Explore | Link two histograms, scatter, density, embedding or spatial plots to a cell table. Zoom, pan, brush, lasso, save a population or export the selected rows. **Analyze** opens embedding, clustering and interaction tools. |
| Populations | Preview and apply 1D and 2D gates, use per-slide thresholds, combine sets with AND, OR or EXCEPT, assign phenotypes and annotate clusters. Rule-based sets follow gate changes. Saved ID selections remain fixed. |
| Compare | Check overlaps or exclude shared cells, pin a reference, overlay distributions, compare marker medians and descriptive KS distances, inspect heatmaps and export summaries. **Patient tests** supports independent cohorts and paired timepoints. |
| Spatial | Choose sections and settings, override parameters per section, define areas, segment clusters of positive cells, inspect neighborhoods and fit or apply spatial LDA. See skipped steps and retry after correction. |
| Figures | Compose cell maps, scatter or density plots, embeddings, histograms, bars, boxes, heatmaps, topic weights and word clouds. Duplicate, reorder and edit panels, or export a layout once per selected section. |

### Import your data

Use **Data → Import tables**. Select CSV or TSV files, or choose a folder containing a [manifest.csv](demo/manifest.csv). In a manifest, each path identifies a selected table. Use relative paths when selecting a folder. The browser only reads files you choose. Replace the demo when starting your own analysis.

- Use a single physical section, field or TMA core per table. CellID must be a unique integer from 1 through 4,294,967,295 within that table. ObjectNumber, Label, ObjectID and ID are also recognized. Use **ID column** or manifest field `id_column` for a different name. IDs can recur in different sections.
- Across tables, the key is dataset, slideName, section and CellID. Assign unique section keys. Never merge unrelated spatial frames before analysis. Set patient, sample, cohort and timepoint explicitly for comparisons. Assign the same patient ID to repeated measurements from the same person.
- Map X and Y to centroid columns, for example X_centroid and Y_centroid or Xt and Yt. Use `units=um` for micrometers. For pixels use `units=px` and supply the isotropic calibration in `um_per_unit`. Uncalibrated tables still support non-spatial analysis.
- Give shared measurements consistent names. An optional manifest field `aliases` accepts a JSON mapping such as `{"CD8a":"CD8"}` to add a column while retaining the original. Quote the JSON field as a CSV field and double its internal quotes. Set `role` to train or apply for LDA.
- **Join columns** adds embeddings, annotations and ROI membership tables by CellID. Supply one section at a time. Existing measurements are protected. The log reports matched, missing and extra cells. **Import regions** accepts Mosaic ROI CSV, GeoJSON and QuPath area geometry in the matching original frame. Overlapping ROIs have separate membership columns.
- **Import gates** reads Mosaic Data v1 gate JSON and slideName threshold tables in CSV or XLSX. Choose threshold units explicitly. Raw and display-scale JSON rules store the raw cutoff. CyCIF log cutoffs use a strict raw intensity greater than exp(cutoff). Missing calls stay blank. Check replacement choices and locked rules before applying to all sections.
- QC adds flags and reasons for area, DNA intensity, cycle consistency and selected regions. Use the QC status filter to review or restrict cells. Spatial has its own explicit batch filter. Choose QC_Pass there to analyze only passing cells. After changing gates or inputs, rerun dependent analyses.

**Return to Mosaic Data.** Export the current section as CSV or extract the batch ZIP and choose its numbered section tables. Each table retains the original CellID and measurements plus derived columns. The manifest maps tables to their physical sections. A batch also contains gate JSON, population definitions, settings and available reports. Import the extracted folder to reopen the tables. Reimported derived columns are ordinary input columns. To recompute reserved outputs, start with the original measurements. A batch archive records results and does not restore the entire interactive session.

## Analysis methods

**Cell maps.** The 14 CycIF_tumorview modes include automatic and raw intensity, binary calls, positive density, categorical colors, percentages, four groups, labeled groups, contours and ROI highlighting. Spatial plots preserve aspect ratio with Y increasing downward. Smoothing uses Gaussian-filtered spatial bins. Contours and density shading can differ from MATLAB dscatter. The preview limit affects displayed points. Scientific exports use the full pinned scope.

**Areas and clusters.** The CycIF_tumorknn workflow measures the positive fraction among k nearest cells including the anchor. Defaults use 25 cells and a strict fraction above 0.5. Region 1 is the positive area, Region 2 is outside it at a nearest-area distance strictly between 0 and 100 µm, and Region 0 is the remainder. TDist is −1 in the area or if no area exists. The CycIF general segmentation workflow links gated centroids at most 50 µm apart. Connected components larger than five cells receive local ClusterID values. A chain can span more than 50 µm. Zero means unassigned. The thresholds and marker choices are editable.

**Neighborhoods.** Other-cell analyses exclude self by ID. Distances and graphs stay inside each section. The defaults include a 20 µm radius and ten nearest other cells. A missing target gives a missing nearest distance. A neighborhood with no cells has zero neighbors and an undefined fraction. Unlabeled neighbors contribute to the denominator. Do not interpret local cluster IDs as matched categories across slides.

**Spatial LDA.** Use binary calls or nonnegative integer counts in a consistent order. Each section contributes occupied squares from four grids offset by zero or half a window along each axis. The demo uses 200 µm windows, 16 topics, a minibatch size of 2,000, three passes and seed 42. Only training windows fit the shared model. All sections receive predictions. Empty count vectors abstain. Final topics use the most frequent valid vote and the lowest ID on ties. Inspect vote_count, tied, per-grid frames, window counts and topic_weights.csv. Use the same ordered features, window size and topic count when applying a saved fitted.npz. The Python implementation uses scikit-learn online variational LDA. MATLAB fitlda objects are incompatible. Independent fits can permute topic IDs, and numerical identity with the MATLAB scripts has not been established.

**Additional analysis.** Choose **Analyze** for pooled PCA, UMAP, t-SNE and PhenoGraph-style clustering with Jaccard-weighted neighbor edges and NetworkX Louvain communities. Choose complete numeric markers and raw, asinh or log1p input with optional standardization. Existing coordinates stay intact. First-time UMAP initialization can take a few minutes. Delaunay graphs require distinct centroids per section. Interaction tests shuffle labels within each section on the fixed distance-filtered graph, count unordered pairs and use two-sided deviations from the null expectation with a plus-one Monte Carlo correction. Benjamini–Hochberg adjustment covers the tested pairs within each section. The interaction heatmap displays observed minus expected edges.

**Patient tests.** Each marker uses the mean of measured cells within a patient and group across repeated sections. A binary marker gives the positive fraction. Compare disjoint cohorts using a two-sided Mann–Whitney U test or matched timepoints using paired Wilcoxon signed-rank tests. Effects are differences between group means. The report includes patient counts, omissions and Benjamini–Hochberg adjustment across the selected measurements. At least two independent patients per arm or two complete pairs are required. Assess statistical power separately. The built-in demo is excluded.

## Scientific figures

Pin the same population across multiple views or edit individual panels. Set width and height in millimeters, columns, point size, type size, legends, colors and axes. Preview and export a PDF, PNG, JPG or all three at 300 or 600 dpi. PDF text and axes are vector elements. Dense marks are rasterized at the selected resolution. PNG and PDF support transparency. JPG uses a white background. Save source tables and JSON settings with the figure. A pinned panel records the cell scope and plot settings and uses current values at export. A per-section queue requires whole-section panels. Inspect the final labels at publication size.

## Demo and validation

The [MCMICRO Exemplar-001 demo in Mosaic Data v1.7.0](https://github.com/jrlin1001/mosaic-data/tree/v1.7.0/demo) supplies the quantification, UMAP, group labels, gate definitions and example ROIs. Measurements and embedding were joined by CellID. Group1 through Group8 encode the supplied categories for LDA. CD45 and ECAD use raw gates ≥ 1,500. The example uses 0.65 µm per pixel. The demo copies share the same patient, IDs and positions. They are a software test of batch isolation and model reuse. They represent **one biological sample**.

| Expected result with default demo settings | Per section |
| --- | ---: |
| Cells | 10,991 |
| CD45 positive / ECAD positive / both | 2,198 / 5,907 / 510 |
| Unique cells in four ROIs | 1,492 |
| ECAD area / border / other | 6,121 / 4,868 / 2 |
| CD45 clusters / clustered cells | 17 / 2,114 |
| Occupied windows across four grids | 262 |

The Windows workflow runs source tests, builds a self-contained package, extracts the ZIP to a separate location, launches it and tests the UI in Chrome. Tests include multiple physical CSV copies, spatial isolation, saved models, gating, cohort statistics, interaction graphs, linked selection and exported files. This is research software. Large cohorts and dense spatial graphs can require substantial memory. Start with a representative subset.

## Run from source

Use a Python 3.12 virtual environment. From the repository root run the following commands.

```sh
python -m pip install -r requirements.txt
python -m unittest discover -v
python app.py --self-test
python app.py
```

For scripted kNN, cluster and LDA processing, use a new output directory and the provided [settings](settings.json). Supply complete canonical column names to the command line. The desktop application additionally supports mapping and gate import.

```sh
python batch.py demo/manifest.csv settings.json example-results
python maps.py demo/manifest.csv settings.json example-results
```

For optional AnnData exchange, use the source checkout and install anndata in your Python environment. The converter reads a trusted extracted batch folder. It maps requested markers to X, section keys to imageid, annotations to obs and coordinates to obsm. Preserve the Mosaic metadata in uns for the return trip. Returning from SCIMAP uses the current X matrix. Keep the original batch if values are transformed.

```sh
python -m pip install anndata
python interchange.py to-h5ad extracted-batch cohort.h5ad --markers CD45 ECAD
python interchange.py from-h5ad cohort.h5ad returned-batch
```

### Design references

[Mosaic Data](https://github.com/jrlin1001/mosaic-data) provides the table, gate and ROI conventions. [cyt3](https://github.com/dpeerlab/cyt3) informed linked selections, set operations and distribution comparisons. [SCIMAP](https://github.com/labsyspharm/scimap) informed phenotype rules, neighborhood composition, distance and spatial topic features. The CyCIF tumorview, tumor kNN, general segmentation and four-grid LDA workflows guided the spatial implementation.

To reproduce the regional and batch update checks locally, run `python tools/build_standard.py`, then `python tools/check_updates.py --out dist/examples`. The optional export directory receives simulated projects, held-out batches, PDFs and coded table ZIPs.
