# Mosaic-analyze

A local companion to [Mosaic Data](https://github.com/jrlin1001/mosaic-data) for analysis of multiplexed single-cell tables. Explore linked plots, apply gates to multiple datasets, compare populations, analyze cell neighborhoods, and export scientific figures. No microscopy files are needed.

For Windows x64, extract the entire [release archive](https://github.com/jrlin1001/mosaic-analyze/releases) and open **MosaicAnalyze.exe**. The unsigned launcher serves the interface in your default browser on this computer. Keep the console open. To run from source, install Python 3.12, run `python -m pip install -r requirements.txt` and then `python app.py`.

The demo consists of three copies of one [MCMICRO Exemplar-001](https://mcmicro.org/datasets/) field from Mosaic Data. They test repeated IDs and spatial isolation, and represent one biological sample. Run the defaults under Spatial. Pin a plot in Explore and export it from Figures. Use Export to save results before closing.

Inspired by [cyt3](https://github.com/dpeerlab/cyt3), [SCIMAP](https://github.com/labsyspharm/scimap) and the CyCIF tumorview, tumor kNN, general segmentation and spatial LDA workflows. Python LDA uses a different solver from MATLAB. This tool is intended for research.
