"""Cross-slide region comparisons with section-local masks and patient-level statistics.

Only inspect() exposes source labels, to the local editor. Opaque source keys and
section codes survive project saves and incremental runs. A whole-tissue row is
never built from the sum of regions, since they can overlap or be incomplete.
"""
from collections import defaultdict
from itertools import combinations
import math
import re

import numpy as np
import pandas as pd

from cohort_cells import _row
from cohort_stats import compute, PERCENT


TABLES = (
    ("regional_mapping.csv", "Region assignments and overlap"),
    ("regional_measurements.csv", "Region measurements per section"),
    ("regional_patients.csv", "Patient values and regional enrichment"),
    ("regional_results.csv", "Regional comparisons"),
    ("regional_pairs.csv", "Paired regional gradients"),
    ("regional_heterogeneity.csv", "Within-patient heterogeneity"),
)

CENTER, MARGIN = "Tumor center", "Invasive margin"
_NAMES = {
    CENTER: {"ct", "ctmask", "center", "centre", "core", "tumorcenter", "tumorcentre",
             "tumourcenter", "tumourcentre", "tumorcore", "tumourcore"},
    MARGIN: {"im", "immask", "margin", "invasivemargin", "tumormargin", "invasivefront"},
    "Epithelium": {"epi", "epithelial", "epithelium", "tumorepithelium"},
    "Stroma": {"stroma", "stromal", "tumorstroma"},
    "TLS / lymphoid": {"tls", "lymphoid", "lymphoidaggregate", "lymphoidaggregates",
                       "tertiarylymphoidstructure", "tertiarylymphoidstructures"},
    "Perivascular": {"perivascular", "perivessel", "vessel"},
}
CATEGORIES = [*_NAMES, *("Custom " + str(i) for i in range(1, 13))]
_CODES = {"ctim", "ctimregion", "ifmregion", "compartment", "region"}
_LABELS = _CODES | {"roiid", "arealabel", "tissueregion", "regionlabel", "roilabel"}
_FAMILIES = {"gate", "double", "topic", "mean"}
_META = ("source", "batch", "slide", "section", "sample", "patient", "group", "timepoint")


def _norm(s):
    return re.sub("[^a-z0-9]", "", str(s).casefold()).removeprefix("roi")


def _suggest(name):
    key = _norm(name)
    return next((k for k, aliases in _NAMES.items() if key in aliases), "")


def _canonical(value):
    if isinstance(value, (int, float, np.number, np.bool_)):
        if not math.isfinite(value):
            return ""
        if float(value).is_integer():
            return str(int(value))
    return str(value).strip()


def _choices(s):
    """Identify annotation columns, never arbitrarily treat a gated marker as an ROI."""
    reserved = set(getattr(s, "identity_columns", ())) | {s.meta.get("x"), s.meta.get("y")}
    native = {r["column"] for r in getattr(s, "mosaic", {}).get("roi", [])}
    for name in s.df:
        if not isinstance(name, str) or name in reserved or (s.dirty and name in s.spatial_cols):
            continue
        key = re.sub("[^a-z0-9]", "", name.casefold())
        categorical = key in _LABELS
        is_roi = key.startswith("roi") or name in native
        if not (is_roi or categorical or _suggest(name)):
            continue
        series = s.df[name].dropna()
        if series.empty:
            continue
        # A section can have a binary mask with no positive cells. It remains
        # available to distinguish empty regions from missing masks in the audit.
        if not categorical and series.isin([0, 1, "0", "1"]).all():
            yield (name, "1"), name, _suggest(name), False
            continue
        if not (categorical or is_roi) or series.nunique() > 256:
            continue
        for v in sorted({_canonical(x) for x in series.unique()} - {"", "0"}):
            category = _suggest(v)
            if key in _CODES and v in ("1", "2"):
                category = CENTER if v == "1" else MARGIN
            yield (name, v), name + " · " + v, category, True


def inspect(study, registry, reports=None):
    """Collect local choices. Stable keys prevent a later batch shifting assignments."""
    from cohort import _meta
    records, found = [], {}
    codes = reports.codes if reports is not None else registry
    sections = study.get("sections", ())
    for n, s in enumerate(sections, 1):
        if reports is not None:
            source = {**_meta(s), "section": s.meta["section"]}
            code = next(reports._coded([source]))["section"]
        else:
            code = codes.setdefault(("regional-section", s.meta["id"]), "F" + str(len(codes)+1))
        records.append(dict(index=n, code=code, label=f"{s.meta['slideName']} · {s.meta['section']}"))
        for pair, name, category, categorical in _choices(s):
            info = found.setdefault(pair, dict(label=name, category=category, sections=[], categorical=categorical))
            info["sections"].append(n)
    # An explicit mask is normally preferable to guessing the meaning of 1/2 in
    # a compartment column. Only suggest a redundant label if it extends coverage.
    explicit = defaultdict(set)
    for info in found.values():
        if not info["categorical"]:
            explicit[info["category"]].update(info["sections"])
    options, private = [], {}
    ordinal = sum(isinstance(k, tuple) and k[0] == "regional-mask" for k in codes)
    for pair, info in sorted(found.items()):
        key = ("regional-mask", *pair)
        if key not in codes:
            ordinal += 1
            codes[key] = "R" + str(ordinal)
        code = codes[key]
        if info.pop("categorical") and explicit[info["category"]].issuperset(info["sections"]):
            info["category"] = ""
        options.append(dict(info, code=code))
        private[code] = pair
    local = dict(categories=CATEGORIES, options=options, sections=records)
    study["regional"], study["_regional_sources"] = local, private
    return local


def configure(study, cfg, raw):
    """Copy only approved public codes into the recipe. Never export local aliases."""
    if raw is None or raw is False:
        return
    if not isinstance(raw, dict) or not isinstance(raw.get("mappings"), list):
        raise ValueError("Match regional columns to at least two tissue categories.")
    local = study.get("regional") or {}
    options = {o["code"]: set(o["sections"]) for o in local.get("options", [])}
    sections = {s["code"]: s["index"] for s in local.get("sections", [])}
    if not options:
        raise ValueError("Load single-cell sections with region or compartment labels first.")
    mappings = {}
    for item in raw["mappings"]:
        if not isinstance(item, dict):
            raise ValueError("Check the regional mapping.")
        source, target, section = item.get("code"), item.get("category"), item.get("section", "")
        if not isinstance(source, str) or source not in options or not isinstance(section, str):
            raise ValueError("Review the region codes in this project before running.")
        if section and sections.get(section) not in options[source]:
            raise ValueError("That region is unavailable in this section. Review the section override.")
        if (source, section) in mappings or target not in ["", *CATEGORIES]:
            raise ValueError("Choose one category per region and section. Use a Custom code for a local label.")
        mappings[source, section] = target
    focus = raw.get("focus") or ""
    topics = [f"Topic {i+1}" for i in range(cfg.get("topics", 0))] if cfg.get("lda") else []
    if focus and focus not in list(cfg.get("markers", [])) + topics:
        raise ValueError("Select the regional focus among the measured markers or spatial topics.")
    if not _FAMILIES.intersection(cfg["families"]) or not (cfg.get("markers") or topics):
        raise ValueError("Select a regional marker or spatial topic and include its feature family.")
    # A section can explicitly opt out of an otherwise global mapping.
    assignments = [dict(code=key, category=category, section=section)
                   for (key, section), category in mappings.items() if section or category]
    cfg["regional"] = dict(focus=focus, mappings=assignments)
    if len(_resolved(study, cfg["regional"])[1]) < 2:
        raise ValueError("Select at least two distinct regional categories, including section overrides.")


def _resolved(study, settings):
    local = study["regional"]
    lookup = {(m["code"], m.get("section", "")): m["category"] for m in settings["mappings"]}
    matched = defaultdict(dict)
    categories = set()
    for option in local["options"]:
        code = option["code"]
        field, value = study["_regional_sources"][code]
        for i in option["sections"]:
            section = local["sections"][i-1]["code"]
            category = lookup.get((code, section), lookup.get((code, ""), ""))
            if category:
                sid = study["sections"][i-1].meta["id"]
                matched[sid][code] = (category, field, value)
                categories.add(category)
    return matched, [k for k in CATEGORIES if k in categories]


def resolve(study, opts):
    """Resolve local column names in the temporary analysis options only."""
    if opts.get("regional"):
        opts["_regional"] = _resolved(study, opts["regional"])


def _membership(series, value):
    if pd.api.types.is_numeric_dtype(series):
        return series.eq(float(value)).fillna(False).to_numpy(dtype=bool)
    return series.map(_canonical, na_action="ignore").eq(value).fillna(False).to_numpy(dtype=bool)


def measure(work, sections, cfg, labels, weights, excluded):
    """Reuse the original eligible cells, marker definitions and per-cell topic calls."""
    matches, categories = cfg["_regional"]
    output = []
    for s in work:
        # cohort_cells._prepare keeps a 1-based position in the original list,
        # even if earlier sections failed QC and were omitted.
        original = sections[int(s.meta["id"])-1]
        masks = {cat: np.zeros(len(s.df), dtype=bool) for cat in categories}
        repeated = {cat: np.zeros(len(s.df), dtype=bool) for cat in categories}
        codes = defaultdict(list)
        for code, (cat, field, value) in matches.get(original.meta["id"], {}).items():
            if field not in s.df:
                continue
            take = _membership(s.df[field], value)
            repeated[cat] |= masks[cat] & take
            masks[cat] |= take
            codes[cat].append(code)
        shared = sum(m.astype(np.uint8) for m in masks.values()) > 1
        for cat, mask in masks.items():
            frame = s.df.loc[mask]
            row = _row(s, cat, frame, labels, weights, excluded)
            status = "eligible"
            if not codes[cat]:
                status = "missing"
            elif not mask.any():
                status = "empty"
            elif len(frame) < cfg["min_cells"]:
                status = "below minimum"
            row["regional"] = dict(codes="|".join(sorted(codes[cat])), members=len(frame),
                                   overlap=int((mask & shared).sum()), within_union_overlap=int(repeated[cat].sum()),
                                   eligible_cells=len(s.df), status=status)
            output.append(row)
    return output


def _units(feature):
    return "%" if feature.partition(":")[0] in PERCENT else "original"


def _patient_summaries(patients, categories):
    """Patient estimates precede every paired difference, ratio and heterogeneity measure."""
    profiles = defaultdict(dict)
    for row in patients:
        key = tuple(row[k] for k in ("set", "patient", "group", "feature"))
        profiles[key][row["scope"]] = row["value"]
    pairs, dispersion = [], []
    for (source, patient, arm, feature), profile in profiles.items():
        present = {k: profile[k] for k in categories if k in profile}
        if len(present) < 2:
            continue
        units = "pp" if _units(feature) == "%" else "original"
        common = dict(set=source, patient=patient, group=arm, feature=feature)
        for (a, x), (b, y) in combinations(present.items(), 2):
            pairs.append(dict(common, region_a=a, region_b=b, value_a=x, value_b=y,
                              gradient=x-y, units=units))
        x = list(present.values())
        dispersion.append(dict(common, regions=len(x), min=min(x), max=max(x), range=max(x)-min(x),
                               sd=float(np.std(x, ddof=1)), units=units))
    for row in patients:
        units = _units(row["feature"])
        key = tuple(row[k] for k in ("set", "patient", "group", "feature"))
        whole, value = profiles[key].get("Whole"), row["value"]
        delta = value-whole if whole is not None and row["scope"] != "Whole" else None
        ratio = value/whole if units == "%" and delta is not None and whole else None
        row.update(units=units, whole=whole, enrichment=delta, fold_enrichment=ratio)
    return pairs, dispersion


def analyze(eligible, cfg, report, coded):
    """Compute patient contrasts for each tissue category and a whole-section reference."""
    from cohort import _write_csv
    regional_rows = [r for r in eligible if "regional" in r]
    categories = [cat for cat in CATEGORIES if any(r["scope"] == cat for r in regional_rows)]
    mapping = [dict({k: r[k] for k in _META}, scope=r["scope"], **r["regional"]) for r in regional_rows]
    rows, measurements = [], []
    for row in eligible:
        if row["scope"] != "Whole" and "regional" not in row:
            continue
        values = {f: v for f, v in row["values"].items() if f.partition(":")[0] in _FAMILIES}
        rows.append(dict(row, values=values))
        for feature, value in values.items():
            measurements.append(dict({k: row[k] for k in _META}, scope=row["scope"], feature=feature,
                                     value=value, denominator=row["denominators"][feature],
                                     numerator=row["numerators"].get(feature)))
    features = list(dict.fromkeys(x["feature"] for x in measurements))
    if not features:
        raise ValueError("No measured regional markers or topics. Check the selections and feature families.")
    # Make fully missing category/feature combinations explicit, with N=0 and
    # null estimates. A missing mask is never a negative marker measurement.
    for row in rows:
        row["values"] = {feature: row["values"].get(feature) for feature in features}
    stats = compute(rows, cfg)
    patients = stats["patients"]
    primary = stats["primary"]
    available = {p["feature"] for p in patients if p["set"] == primary and p["scope"] != "Whole"}
    request = cfg["regional"]["focus"]
    focus = next((f for f in features if f in available and (not request or f.partition(":")[2] == request)), None)
    if not focus:
        raise ValueError("No eligible patients for the selected regional focus. Check the marker, QC, cell minimum and visits.")
    pairs, dispersion = _patient_summaries(patients, categories)
    results = [{k: v for k, v in r.items() if k not in ("values_a", "values_b")} for r in stats["results"]]
    for result in results:
        result["units"] = _units(result["feature"])
    selected = [r for r in patients if r["set"] == primary and r["feature"] == focus]
    # Local row numbers keep all coded patient identifiers off printed charts.
    index = {p: i for i, p in enumerate(sorted({r["patient"] for r in selected}), 1)}
    for row in patients:
        row["heatmap_row"] = index.get(row["patient"]) if row["set"] == primary and row["feature"] == focus else None
    matrix = [dict(row=r["heatmap_row"], group=r["group"], scope=r["scope"], value=r["value"],
                   enrichment=r["enrichment"]) for r in selected]
    for (filename, _), records in zip(TABLES, (mapping, measurements, patients, results, pairs, dispersion), strict=True):
        _write_csv(coded / filename, records)
    warnings = report["warnings"]
    warnings.extend(s for s in stats["warnings"] if s not in warnings)
    missing = sum(r["status"] == "missing" for r in mapping)
    empty = sum(r["status"] == "empty" for r in mapping)
    shared = sum(bool(r["overlap"]) for r in mapping)
    if missing or empty:
        warnings.append(f"Regional coverage includes {missing} missing and {empty} empty section-category combinations. "
                        "Missing values do not count as zero. See regional_mapping.csv.")
    if shared:
        warnings.append(f"Overlapping categories affect {shared} section-category combinations. Each includes shared cells. "
                        "Regional cell counts cannot be summed.")
    if not any(r["feature"] == focus and r["set"] == primary for r in pairs):
        warnings.append("No primary patient had the focus measurement in two categories. Regional gradients are unavailable.")
    report["methods"].extend([
        "Source masks for each category form a union within each section. Regional cells can contribute to several "
        "categories. Whole tissue includes all eligible cells, including unassigned cells.",
        "Region comparisons follow the repeat and pairing rules of the cohort. Each patient contributes once per "
        "category and arm. The minimum applies to measured cells in a section for each feature.",
        "Patient enrichment is the regional value minus that patient's whole-tissue value in the same arm. "
        "Fold enrichment uses fractions with positive whole-tissue denominators.",
        "Paired regional gradients subtract region B from A within a patient and arm. Heterogeneity uses the "
        "range and sample SD of available region values, excluding whole tissue. Fraction differences are percentage points.",
    ])
    return dict(categories=categories, focus=focus, results=results, matrix=matrix)
