"""Research image feature models from Lin et al., Nature Cancer 2023, Fig. 4.

One row per specimen, one vote per marker and compartment. All gating and
geometry are section-local. A scoring reference is independent of LDA roles.
"""
from collections import defaultdict
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from batch import areas
from spatial import _coordinates, _numeric, _positive

PRESETS = {
    "IFM1": [("CD3", "CT"), ("CD8", "CT"), ("CD3", "IM"), ("CD8", "IM")],
    "IFM2": [("SMA", "CT"), ("CD45", "IM"), ("PD-L1", "IM"), ("CD4", "IM")],
}
# Different from the article's empirical medians. See ImmunoScore_IFM1_calculation.m.
SCRIPT = [0.03, 0.025, 0.20, 0.07]


# Median fractions in labsyspharm/orion-crc/matlab-sumAllsample-20220710.mat
ORION = {
    "IFM1": [0.022459449585215074, 0.016177804548960718, 0.171570435105883, 0.05994373592337424],
    "IFM2": [0.01774177844643276, 0.5080282562996088, 0.04474919362976507, 0.08155878048083805],
}


def _binary(df, column):
    v = _numeric(df, column)
    if not np.isin(v, (0, 1)).all():
        raise ValueError(f"{column} must be a binary call (0 or 1). Set the gate first.")
    return v.astype(bool)


def _compartments(df, meta, cfg):
    mode = cfg["regions"]
    if mode == "column":
        col = cfg.get("column")
        if not col or col not in df:
            raise ValueError("Select a CT / IM label column.")
        a, b = [str(cfg.get(k, d)).strip().casefold() for k, d in (("ct", 1), ("im", 2))]
        if not a or not b or a == b:
            raise ValueError("CT and IM must have distinct labels.")
        if pd.api.types.is_numeric_dtype(df[col]):
            x = _numeric(df, col)
            a, b = float(a), float(b)
            if not np.isfinite([a, b]).all() or a == b:
                raise ValueError("CT and IM must have distinct finite labels.")
        else:
            if df[col].isna().any():
                raise ValueError("Provide explicit labels for cells outside CT and IM.")
            x = df[col].astype(str).str.strip().str.casefold().to_numpy()
        return np.select([x == a, x == b], [1, 2], 0)
    if mode == "masks":
        ct, im = [_binary(df, cfg[k]) for k in ("ct", "im")]
        if (ct & im).any():
            raise ValueError("CT and IM overlap. Select disjoint membership columns.")
        return ct.astype(int) + 2 * im
    if mode != "knn":
        raise ValueError("Choose labeled regions, two membership columns or a kNN estimate.")
    xy = _coordinates(df, meta)
    tumor = _binary(df, cfg.get("tumor"))
    k = _positive(cfg, "k", integer=True)
    width = _positive(cfg, "width")
    # Only the binary majority classification is reused. The standard kNN
    # Region 2 in Mosaic is an outside-only band, unlike this two-sided IM.
    inside = areas(xy, tumor, k, .5, 0)[0] == 1
    regions = inside.astype(int)
    if inside.any() and not inside.all():
        # Point-based approximation using the nearest opposite-class centroid.
        for side in (inside, ~inside):
            dist = cKDTree(xy[~side]).query(xy[side], k=1)[0]
            regions[np.flatnonzero(side)[dist <= width]] = 2
    return regions


def models(cfg):
    mode = cfg.get("model")
    if mode == "custom":
        terms = [(entry["marker"], entry["region"]) for entry in cfg["terms"]]
        if len(terms) != 4 or len(set(terms)) != 4 or any(
                not m or r not in ("CT", "IM") for m, r in terms):
            raise ValueError("Choose four distinct marker and region pairs.")
        return {"Custom": terms}
    if mode == "both":
        return PRESETS
    if mode in PRESETS:
        return {mode: PRESETS[mode]}
    raise ValueError("Select IFM1, IFM2, both, or a custom score.")


def score(fractions, cutoffs):
    """Score one complete specimen using strict comparisons, including zero ties."""
    if len(fractions) != 4 or len(cutoffs) != 4 or any(
        isinstance(v, bool) or not isinstance(v, (float, int, np.number)) or
        not np.isfinite(v) or not 0 <= v <= 1 for v in [*fractions, *cutoffs]
    ):
        raise ValueError("Each score needs four finite fractions and cutoffs between 0 and 1.")
    votes = [int(x > c) for x, c in zip(fractions, cutoffs)]
    total = sum(votes)
    return votes, total, "High" if total > 2 else "Low"


def _reference(cfg, name, terms, valid):
    method = cfg["method"]
    if method == "orion":
        if name not in ORION:
            raise ValueError("The Orion reference applies to IFM1 and IFM2 only.")
        return ORION[name], 40
    if method == "script":
        if name != "IFM1" or cfg["regions"] != "column":
            raise ValueError("The MATLAB fixed cutoffs require IFM1 and an existing R1/R2 column.")
        return SCRIPT, None
    if method == "frozen":
        saved = cfg["reference"]
        if not isinstance(saved, dict) or not isinstance(saved.get("models"),dict):
            raise ValueError("Load reference.json from a previous score export.")
        item = saved["models"].get(name, {})
        if (not isinstance(item,dict) or saved.get("format") != "Mosaic-IFM-1" or item.get("terms") != [list(t) for t in terms]
                or saved.get("region_method") != region_method(cfg)):
            raise ValueError("Reference mismatch. Match model, ordered components and region definition.")
        cuts = item.get("cutoffs", [])
        score([0.] * 4, cuts)
        return cuts, item.get("n_reference")
    if method != "median":
        raise ValueError("Choose cohort medians, a frozen reference, or the MATLAB IFM1 preset.")
    cohort = cfg.get("cohort")
    ref = [r for r in valid if not cohort or r["cohort"] == cohort]
    if len(ref) < 2:
        raise ValueError(f"{name} needs at least two complete reference specimens. "
                         "Check marker calls and both regions, or load frozen cutoffs.")
    return np.median([r["fractions"] for r in ref], axis=0).tolist(), len(ref)


def region_method(cfg):
    return {k: cfg[k] for k in ("regions", "width", "k") if k == "regions" or cfg["regions"] == "knn"}


def analyze(sections, cfg, progress=None):
    """Pool cell counts within an explicit specimen, never pool coordinates."""
    cfg = {"regions": "knn", "width": 100, "k": 25, "method": "median", **cfg}
    definitions = models(cfg)
    if cfg["method"] == "script" and cfg.get("model") != "IFM1":
        raise ValueError("Fixed script thresholds apply to IFM1 only.")
    markers = list(dict.fromkeys(m for terms in definitions.values() for m, _ in terms))
    mapping = cfg.get("markers", {}) if cfg["model"] != "custom" else {m:m for m in markers}
    if any(not mapping.get(m) for m in markers) or len({mapping[m] for m in markers}) != len(markers):
        raise ValueError("Select a distinct binary call for each marker.")
    if cfg["regions"] == "knn" and cfg.get("tumor") in [mapping[m] for m in markers]:
        raise ValueError("Use a separate tumor gate for the kNN region estimate.")
    buckets = {}
    annotations = {}
    audit = []
    for i, s in enumerate(sections):
        meta, df = s.meta, s.df
        if progress:
            progress(i, len(sections), "Scoring " + meta["slideName"])
        try:
            if cfg.get("filter"):
                df = df.loc[_binary(df, cfg["filter"])]
            if df.empty:
                raise ValueError("No cells in the selected scope.")
            region = _compartments(df, meta, cfg)
            calls = {m: _binary(df, mapping[m]) for m in markers}
        except ValueError as exc:
            raise ValueError(f'{meta["slideName"]} / {meta["section"]} — {exc}') from exc
        annotations[meta["id"]] = pd.Series(region, index=df.index, dtype="Int8").reindex(s.df.index)
        sample = meta.get("sample") or meta["slideName"]
        labels = dict(dataset=meta["dataset"], patient=meta.get("patient",""), sample=sample,
                      timepoint=meta.get("timepoint",""), cohort=meta.get("cohort",""))
        key = (labels["dataset"], labels["patient"], bool(meta.get("sample")), sample, labels["timepoint"])
        bucket = buckets.setdefault(key, dict(labels=labels, counts=defaultdict(int), sections=[]))
        if bucket["labels"]["cohort"] != labels["cohort"]:
            raise ValueError(f"Conflicting cohort labels for specimen {sample}.")
        counts = bucket["counts"]
        bucket["sections"].append(meta["id"])
        record = {**labels, "slideName":meta["slideName"], "section":meta["section"],
                  "id":meta["id"], "eligible":len(df)}
        for code, compartment in [(1,"CT"), (2,"IM")]:
            take = region == code
            record[compartment] = int(take.sum())
            counts[compartment] += record[compartment]
            for marker, values in calls.items():
                n = int((values & take).sum())
                counts[marker,compartment] += n
                record[f"{marker}_{compartment}"] = n
        audit.append(record)

    reference = dict(format="Mosaic-IFM-1", region_method=region_method(cfg), models={},
                     cohort=cfg.get("cohort") or "", method=cfg["method"])
    scores, components = [], []
    for name, terms in definitions.items():
        work = []
        for idx, item in enumerate(buckets.values(), 1):
            counts = item["counts"]
            denominators = [counts[r] for m, r in terms]
            positives = [counts[t] for t in terms]
            fractions = [n / d if d else None for n, d in zip(positives, denominators)]
            work.append(dict(**item["labels"], specimen=idx, model=name, n_sections=len(item["sections"]),
                             CT=counts["CT"], IM=counts["IM"], fractions=fractions, positives=positives))
        valid = [r for r in work if None not in r["fractions"]]
        if not valid:
            raise ValueError(f"No specimen has all required compartments for {name}. Check the region settings.")
        cuts, nref = _reference(cfg, name, terms, valid)
        reference["models"][name] = dict(terms=[list(t) for t in terms], cutoffs=cuts, n_reference=nref)
        for row in work:
            fractions, positives = row.pop("fractions"), row.pop("positives")
            if None in fractions:
                votes, total, group = [None]*4, None, "Incomplete"
            else:
                votes, total, group = score(fractions, cuts)
            scores.append(dict(**row, score=total, group=group))
            for j, (m, compartment) in enumerate(terms):
                components.append(dict(**row, marker=m, column=mapping[m], region=compartment,
                                       positive=positives[j], denominator=row[compartment],
                                       fraction=fractions[j], cutoff=cuts[j], vote=votes[j]))
    return dict(scores=scores, components=components, sections=audit,
                settings=cfg, reference=reference), annotations


def write_report(folder, report):
    folder = Path(folder)
    folder.mkdir(exist_ok=True, parents=True)
    for key in ("scores", "components", "sections"):
        pd.DataFrame(report[key]).to_csv(folder/(key+".csv"), index=False)
    for key in ("reference", "settings"):
        (folder/(key+".json")).write_text(json.dumps(report[key], indent=2, ensure_ascii=False,
                                                   allow_nan=False), encoding="utf8")
