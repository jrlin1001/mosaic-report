"""Rebuild the tutorial answer key from the synthetic toolkit's studies directory.

Run python tools/build_demo_truth.py /path/to/studies. No application or report
imports are needed. The compact reference contains only aggregate counts.
"""
import argparse
import json
from pathlib import Path

import pandas as pd


REGIONS = {"Whole slide": "Whole slide", "ROI 1": "ROI_Center", "ROI 2": "ROI_Margin",
           "ROI 3": "ROI_Lymphoid", "ROI 4": "ROI_Vessel", "ROI union": "ROI union",
           "Outside union": "Outside union"}


def build(root):
    plan = pd.read_csv(root / "allocation.csv")
    counts = pd.read_csv(root / "truth/section_counts.csv").set_index(["slideName", "region"])
    calls = pd.read_csv(root / "truth/section_gates.csv")
    markers = sorted(calls.gate.unique())
    calls = calls.pivot(index=["slideName", "region"], columns="gate", values="positive")
    key = ["slideName", "CellID"]
    cells = pd.read_csv(root / "flat.csv", usecols=key + ["QC_Pass", "ROI_Center", "ROI_Margin"])
    topics = pd.read_csv(root / "audit/topics.csv.gz")
    frame = cells[cells.QC_Pass == 1].merge(topics, on=key, how="outer", validate="one_to_one")
    if not (frame.QC_Pass.eq(1).all() and frame.Topic.isin([1, 2, 3, 4]).all()):
        raise ValueError("Expected a frozen topic for each passing cell.")
    by_slide = {k: v for k, v in frame.groupby("slideName")}
    sections = []
    for row in plan.itertuples():
        eligible = by_slide[row.slideName]
        areas = {}
        for label, region in REGIONS.items():
            primary = label in ("Whole slide", "ROI 1", "ROI 2")
            if sections and not primary:
                continue
            index = (row.slideName, region)
            n = counts.loc[index]
            area = dict(total=int(n.cells), passed=int(n.eligible), overlap=int(n.overlap_cells),
                        positive=calls.loc[index, markers].astype(int).tolist())
            if primary:
                part = eligible if label == "Whole slide" else eligible[eligible[region] == 1]
                area["topics"] = [int(part.Topic.eq(i).sum()) for i in range(1, 5)]
                if sum(area["topics"]) != area["passed"]:
                    raise ValueError(f"Topic denominator mismatch in {index}")
            areas[label] = area
        sections.append(dict(patient=row.patient_id, group=row.cohort, visit=row.timepoint,
                             reference=bool(row.baseline_ifm_reference), areas=areas))

    # Score held-out niche labels only after mapping topics by marker signature.
    held = plan[plan.split == "holdout"]
    labels = pd.read_csv(root / "truth/cells.csv.gz", usecols=key + ["Niche", "TruePass"])
    mapped = pd.read_csv(root / "audit/lda_matching.csv").set_index("topic").matched_niche
    expected = labels[(labels.TruePass == 1) & labels.slideName.isin(held.slideName)]
    test = expected.merge(topics, on=key, how="left", validate="one_to_one")
    accuracy = test.Topic.map(mapped).eq(test.Niche).mean()
    summary = json.loads((root / "audit/lda_summary.json").read_text(encoding="utf-8"))
    if (summary["assignment_mismatches"] or len(test) != summary["held_out_cells"]
            or abs(accuracy - summary["held_out_accuracy"]) > 1e-10):
        raise ValueError("Check the frozen LDA replay and held-out assignments.")
    return dict(markers=markers, sections=sections, accuracy=float(accuracy),
                held_out=int(held.patient_id.nunique()))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("studies", type=Path)
    p.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "demo/tutorial_truth.json")
    args = p.parse_args()
    data = {size: build(args.studies / size) for size in ("Mini", "Standard")}
    args.out.write_text(json.dumps(data, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")
