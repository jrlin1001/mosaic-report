# Mosaic Report 2.0 · From single cells to a report

[Windows x64 ZIP](https://github.com/jrlin1001/mosaic-report/releases/download/v2.0.0/Mosaic-Report-2.0.0-Win64.zip) · [Release and checksum](https://github.com/jrlin1001/mosaic-report/releases/tag/v2.0.0) · [Offline illustrated tutorial](https://github.com/jrlin1001/mosaic-report/releases/download/v2.0.0/Mosaic-Report-Tutorial.html)

Extract the entire ZIP to a writable folder and launch **MosaicReport.exe**. Keep the console open. The app opens in your browser and processes data locally. Select **Tutorial** in Report for the illustrated guide.

## Try the three modes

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
4. Keep original inputs and any fitted models with the recipe. A recipe can require adding the analyses again. The draft and its history last for this local session. Use **? → Stop local session** when finished.

## Use your own data

Choose **Import cells** for CSVs, TSVs, a folder or ZIP. Check column mapping and section assignments. Use unique positive cell IDs within each physical section. Supply calibrated coordinates for spatial methods.

Choose **Import Mosaic Data** for a batch with gating, region membership or geometry and QC files. Keep each section’s files together. Check assignments in **Section details**, confirm gate scales and verify the eligible counts. Use a consistent patient code across repeated slides and visits.

See the [input guide and analysis methods](../README.md) for the file formats, aggregation rules and research prototypes.
