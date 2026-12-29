"""Read-only, local preflight for selected (and linked) single-cell sections.

Counts precede optional QC and report filters. Keep section indices for coverage,
never concatenate tables or retain a second copy of the cells.
"""
from collections import Counter, defaultdict
import re

import numpy as np
import pandas as pd

from cohort_cells import _ALIASES, _measurement, _norm
from cohort_import import check_name
from immunoscore import PRESETS
from spatial import _numeric


# Explicitly separate annotations and acquisition metadata from marker choices.
_REGIONS = ("IFM_Region", "CT_IM", "Compartment", "Region")
_CT = {"ct", "ctmask", "tumorcenter", "tumorcentre", "tumourcenter", "tumourcentre", "tumorcore"}
_IM = {"im", "immask", "invasivemargin"}
_PHENOTYPE = re.compile(r"(?:cell)?(?:phenotype|type|class|classification|state|cluster|lineage|annotation)s?|leiden|louvain")
_TECHNICAL = re.compile(
    r".*id|(?:id|index|row|column|unnamed|group|class|cluster|topic|umap|tsne|pc|pca|dna|dapi)\d*|"
    r".*centroid.*|[xyz](?:pos|position|coord|coordinate|um|px|pixel|global|local|center)|"
    r"(?:global|local|center|position|pos|coord|coordinate|locationcenter)[xyz]|z|zt|"
    r"(?:cell|nuclei|nucleus|nuclear|cytoplasm|cyto|object)?(?:number|label|area|size|volume|"
    r"perimeter|eccentricity|solidity|extent|orientation|circularity|majoraxislength|minoraxislength)|"
    r"(?:case|person|donor|block|image|field|file|frame|tile|fov|core|well|plate|acquisition|"
    r"visit|arm|status|outcome|treatment|diagnosis|survival|sex|gender|age|race|ethnicity|"
    r"stage|grade|time|phone|dob|ssn|postal|zip|record|qc|roi|region|compartment|mask|"
    r"batch|cohort|response|dataset|group|ifm|quadrant|areashape|boundingbox|pixelcount|"
    r"contact|institution|encounter|pathology|histology|diagnostic).*|"
    r"units|umperunit|role|path|name|scale|pixelsize|code|count|object|label|quality"
)


def _cohort(sections):
    patients, specimens, visits, arms = Counter(), set(), defaultdict(set), defaultdict(set)
    groups = {}
    missing_patients = missing_groups = 0
    for s in sections:
        m = s.meta
        patient = str(m.get("patient") or "").strip()
        group = str(m.get("response") or m.get("cohort") or "").strip()
        visit = str(m.get("timepoint") or "").strip()
        if patient:
            patients[patient] += 1
            specimens.add((m.get("source") or m["dataset"], patient, m.get("sample") or m["slideName"], visit))
            if visit:
                visits[patient].add(visit)
            if group:
                arms[patient].add(group)
        else:
            missing_patients += 1
        if group:
            entry = groups.setdefault(group, dict(label=group, patients=set(), sections=0, cells=0))
            entry["sections"] += 1
            entry["cells"] += len(s.df)
            if patient:
                entry["patients"].add(patient)
        else:
            missing_groups += 1
    return dict(sections=len(sections), cells=sum(len(s.df) for s in sections),
                patients=len(patients), specimens=len(specimens),
                repeats=sum(n > 1 for n in patients.values()),
                paired=sum(len(v) > 1 for v in visits.values()),
                missingPatients=missing_patients, missingGroups=missing_groups,
                conflicts=sum(len(v) > 1 for v in arms.values()),
                groups=[dict(g, patients=len(g["patients"])) for g in groups.values()])


def _values(df, name, partial=False):
    """Use native numeric arrays when available and the analysis parser otherwise."""
    col = df[name]
    if partial and col.hasnans:
        col = col.dropna()
    if col.empty or col.hasnans:
        return None
    v = col.to_numpy(copy=False)
    if v.dtype.kind in "biuf":
        return v if np.isfinite(v).all() else None
    try:
        return _numeric(col.to_frame(), name)
    except ValueError:
        return None


def _binary(v):
    return v is not None and ((v == 0) | (v == 1)).all()


def _phenotypes(series):
    # Bound the work on a mislabeled continuous or unique-valued column.
    labels = set()
    for start in range(0, len(series), 32768):
        part = series.iloc[start:start+32768].astype("string").str.strip()
        if part.isna().any() or part.eq("").any():
            return set()
        labels.update(part.unique())
        if len(labels) > 64:
            break
    return labels


def _default_regions(col):
    if pd.api.types.is_numeric_dtype(col):
        return np.isfinite(col).all() and col.eq(1).any() and col.eq(2).any()
    labels = col.astype("string").str.strip()
    return labels.eq("1").any() and labels.eq("2").any()


def _ifm(available, coverage, regions):
    # Match cohort_cells._immune's batch-wide alias preference. Different
    # aliases in different sections need an explicit mapping before scoring.
    lookup = {_norm(name): name for name in sorted(available, reverse=True)}
    def match(names):
        return next((lookup[_norm(n)] for n in names if _norm(n) in lookup), None)

    compartments = regions.get(match(_REGIONS), set())
    result = {}
    for model, terms in PRESETS.items():
        valid, missing = set(compartments), []
        for marker in dict.fromkeys(m for m, _ in terms):
            present = coverage.get(match(_ALIASES[marker]), set())
            if not present:
                missing.append(marker)
            valid.intersection_update(present)
        result[model.lower()] = dict(sections=len(valid), missing=missing, compartment=bool(compartments))
    return result


def review(sections):
    """Return aggregate readiness and local column choices, without modifying inputs."""
    sections = list(sections)
    result = _cohort(sections)
    reserved = {s.meta.get(k) for s in sections for k in ("x", "y")}
    for s in sections:
        reserved.update(getattr(s, "identity_columns", ()))
    available = {c for s in sections for c in s.df if isinstance(c, str)}
    markers, rois, compartments = {}, set(), set()
    complete, regions = defaultdict(set), defaultdict(set)
    classes, phenotypes = defaultdict(set), defaultdict(set)
    ct_masks, im_masks = set(), set()
    qc = assessed = passed = coordinates = 0
    calibrated = set()
    for i, s in enumerate(sections):
        df, m = s.df, s.meta
        x, y = m.get("x"), m.get("y")
        if x in df and y in df and x != y and all(_values(df, k) is not None for k in (x, y)):
            coordinates += 1
            scale = m.get("um_per_unit") or 0
            if np.isfinite(scale) and scale > 0:
                calibrated.add(i)
        if "QC_Pass" in df:
            flags = _values(df, "QC_Pass")
            if _binary(flags):
                qc += 1
                assessed += len(df)
                passed += int(flags.sum())
        native = {r["column"] for r in getattr(s, "mosaic", {}).get("roi", [])}
        for name in df:
            if name in reserved or not isinstance(name, str) or df.empty:
                continue
            key = _norm(name)
            try:
                check_name(name)
                roi = key.startswith("roi") or name in native
                mask = key.removeprefix("roi")
                if roi or mask in _CT or mask in _IM:
                    v = _values(df, name)
                    if roi and v is not None and v.min() >= 0:
                        rois.add(name)
                    if (mask in _CT or mask in _IM) and _binary(v):
                        (ct_masks if mask in _CT else im_masks).add(name)
                    continue
                if key in ("region", "compartment", "ifmregion", "ctim", "tissueregion", "ctimregion"):
                    if name not in s.spatial_cols and not df[name].hasnans:
                        compartments.add(name)
                        if _default_regions(df[name]):
                            regions[name].add(i)
                    continue
                _measurement(name, reserved)
            except ValueError:
                continue
            if _PHENOTYPE.fullmatch(key):
                if len(classes[name]) <= 64:
                    labels = _phenotypes(df[name])
                    if labels:
                        classes[name].update(labels)
                        phenotypes[name].add(i)
                continue
            if name in s.spatial_cols or _TECHNICAL.fullmatch(key):
                continue
            values = _values(df, name, partial=True)
            if values is None:
                continue
            item = markers.setdefault(name, dict(name=name, sections=0, binary=True, complete=0, measured=0))
            item["sections"] += 1
            item["measured"] += len(values)
            item["binary"] &= bool(_binary(values))
            if len(values) == len(df):
                item["complete"] += 1
                complete[name].add(i)

    gates = {name: complete[name] for name, item in markers.items() if item["binary"] and item["complete"]}
    types = {name: ids for name, ids in phenotypes.items() if len(classes[name]) <= 64}
    warnings = []
    if result["missingPatients"]:
        warnings.append("Link all sections to patients before reporting.")
    if result["missingGroups"]:
        warnings.append("Some sections lack group labels. Assign groups for independent comparisons.")
    if result["conflicts"]:
        warnings.append("Some patients have multiple group labels. Resolve these before independent comparisons.")
    if qc < len(sections):
        warnings.append("The QC filter excludes sections without complete binary QC_Pass calls.")
    if len(calibrated) < len(sections):
        warnings.append("Spatial analysis requires finite X and Y coordinates and a positive calibration.")
    if any(m["measured"] < result["cells"] for m in markers.values()):
        warnings.append("Marker coverage varies. Fractions and means use only measured cells.")
    return dict(result, markers=list(markers.values()), gates=list(gates),
                qc=qc, assessed=assessed, passed=passed, coordinates=coordinates, calibrated=len(calibrated),
                rois=sorted(rois), compartments=sorted(compartments), phenotypes=sorted(types),
                ctMasks=sorted(ct_masks), imMasks=sorted(im_masks),
                lda=len(calibrated.intersection(set().union(*gates.values()))),
                graph=len(calibrated.intersection(set().union(*types.values()))),
                warnings=warnings, **_ifm(available, gates, regions))
