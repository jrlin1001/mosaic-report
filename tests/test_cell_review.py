"""Local preflight uses the same column semantics as the reporting engine."""
import json
import unittest

import numpy as np
import pandas as pd

from cell_review import review
from cohort import CALLS, example
from workspace import Section, Workspace


def section(patient="unique-person", group="A", **columns):
    data = pd.DataFrame(dict(CellID=[1, 2, 3], Xt=[0, 1, 2], Yt=[1, 2, 1], **columns))
    return Section(data, dict(slideName="private-slide", patient=patient, cohort=group, units="um"))


class CellReview(unittest.TestCase):
    def test_example(self):
        cells = example()
        info = review(cells)
        self.assertEqual(info["patients"], 12)
        self.assertEqual(info["groups"], [
            dict(label=name, patients=6, sections=6, cells=3456) for name in ("A", "B")])
        self.assertEqual(info["passed"], sum(s.df.QC_Pass.sum() for s in cells))
        self.assertEqual(info["assessed"], info["cells"])
        self.assertEqual(info["rois"], ["ROI"])
        self.assertEqual(info["compartments"], ["Region"])
        self.assertEqual(info["phenotypes"], ["Phenotype"])
        self.assertEqual(info["gates"], CALLS + ["CD3epCD8ap"])
        for model in ("ifm1", "ifm2"):
            self.assertEqual(info[model], dict(sections=12, missing=[], compartment=True))
        for key in ("calibrated", "graph", "lda", "qc"):
            self.assertEqual(info[key], 12)
        self.assertFalse(info["warnings"])

    def test_exemplar_copies_are_not_independent(self):
        workspace = Workspace(".")
        workspace.load({"copies": 3})
        info = review(workspace.sections.values())
        self.assertEqual(info["sections"], 3)
        self.assertEqual(info["patients"], 1)
        self.assertEqual(info["repeats"], 1)
        self.assertEqual(info["gates"], ["CD45p", "ECADp", "CD45pECADp"])
        self.assertEqual(info["phenotypes"], ["Cluster"])
        self.assertEqual(set(m["name"] for m in info["markers"]) - set(info["gates"]),
                         {"ELANE", "CD57", "CD45", "CD11B", "SMA", "CD16", "ECAD", "FOXP3", "NCAM"})

    def test_linkage_and_conflicts(self):
        first = section()
        repeat = section()
        repeat.meta.update(timepoint="before", response="B")
        later = section()
        later.meta.update(timepoint="after", response="B")
        missing = section("", "")
        info = review([first, repeat, later, missing])
        self.assertEqual(info["patients"], 1)
        self.assertEqual(info["specimens"], 3)
        self.assertEqual(info["paired"], 1)
        self.assertEqual(info["conflicts"], 1)
        self.assertEqual(info["repeats"], 1)
        self.assertEqual(info["missingPatients"], 1)
        self.assertEqual(info["missingGroups"], 1)
        self.assertEqual(info["groups"][1], dict(label="B", patients=1, sections=2, cells=6))
        output = json.dumps(info, allow_nan=False)
        self.assertNotIn("unique-person", output)
        self.assertNotIn("private-slide", output)

    def test_numeric_coverage_and_safe_choices(self):
        first = section(CD3ep=[0, 1, None], CD8a=[0, 1, 0], KI67=["1.2", "0", "2"],
                        HLA=[1, None, 0], CD4p=[1, 0, 0], ROI=[0, 3, 1],
                        QC_Pass=["True", "False", "True"], QC_Area=1, ROI_test=[1, 0, 0],
                        Other=[None, None, None], Bad=[1, "non-numeric", 3], Infinite=[1, np.inf, 2],
                        PatientID=231, case_number=233, Age=40, Gender=1, CustomKey=123, cell_area=23,
                        Cell_ID=1, CentroidX=1, UMAP_1=1, group_1=1, Outcome=0, TumorArea=1)
        first.identity_columns = {"CustomKey"}
        first.spatial_cols.add("TumorArea")
        second = section(CD3ep=[1, 0, 0], CD8a=[1.2, 4.5, 1], QC_Pass=[1, -1, 0])
        second.meta["um_per_unit"] = 0
        before = first.df.copy()
        info = review([first, second])
        markers = {m["name"]: m for m in info["markers"]}
        self.assertEqual(set(markers), {"CD3ep", "CD8a", "KI67", "HLA", "CD4p"})
        self.assertEqual(markers["CD3ep"], dict(name="CD3ep", sections=2, binary=True, complete=1, measured=5))
        self.assertEqual(markers["CD8a"], dict(name="CD8a", sections=2, binary=False, complete=2, measured=6))
        self.assertEqual(info["gates"], ["CD3ep", "CD4p"])
        self.assertEqual(info["rois"], ["ROI", "ROI_test"])
        self.assertEqual([info[k] for k in ("qc", "assessed", "passed")], [1, 3, 2])
        self.assertEqual([info[k] for k in ("coordinates", "calibrated", "lda", "graph")], [2, 1, 1, 0])
        pd.testing.assert_frame_equal(first.df, before)

    def test_custom_labels_and_incomplete_calls(self):
        s = section(CD3p=[0, 1, 0], CD8p=[1, 0, 0], Region=[1, 2, 0], CellType=["A", "B", ""],
                    Compartment=["CT", "IM", "other"], CT=[1, 0, 0], IM=[0, 1, 0])
        s.spatial_cols.add("Region")  # Mosaic kNN's outside border cannot stand in for IM.
        s.df.loc[0, "Xt"] = np.nan
        info = review([s])
        self.assertEqual(info["compartments"], ["Compartment"])
        self.assertEqual(info["ctMasks"], ["CT"])
        self.assertEqual(info["imMasks"], ["IM"])
        self.assertEqual(info["phenotypes"], [])
        self.assertEqual(info["coordinates"], 0)
        self.assertEqual(info["ifm1"], dict(sections=0, missing=[], compartment=False))
        self.assertEqual(info["ifm2"]["missing"], ["SMA", "CD45", "PD-L1", "CD4"])
        s.df["Compartment"] = [1, 2, 0]
        self.assertEqual(review([s])["ifm1"]["sections"], 1)
        s.df.loc[1, "CD8p"] = np.nan
        self.assertEqual(review([s])["ifm1"]["missing"], ["CD8"])

    def test_phenotype_limit_across_sections(self):
        sections = [section(Phenotype=[str(i+j) for j in range(3)]) for i in range(0, 66, 3)]
        self.assertEqual(review(sections[:-1])["graph"], len(sections)-1)
        info = review(sections)
        self.assertEqual(info["graph"], 0)
        self.assertEqual(info["phenotypes"], [])

    def test_roi_masks_stay_out_of_marker_list(self):
        s = section(ROI_CT=[1, 0, 0], ROI_IM=[0, 1, 0], InvasiveMargin=[0, 2, 0])
        info = review([s])
        self.assertEqual(info["rois"], ["ROI_CT", "ROI_IM"])
        self.assertEqual(info["ctMasks"], ["ROI_CT"])
        self.assertEqual(info["imMasks"], ["ROI_IM"])
        self.assertEqual(info["markers"], [])

    def test_empty(self):
        info = review([])
        self.assertEqual(info["patients"], 0)
        self.assertEqual(info["markers"], [])
        self.assertEqual(info["lda"], 0)
        self.assertEqual(info["ifm1"]["sections"], 0)
