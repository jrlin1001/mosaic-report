"""Recount the tutorial from independent aggregate truth and inspect the exported ZIP.

The original patient/section codes are random on each export. Compare multisets
within groups and visits, preserving repeated measurements and denominators.
"""
from collections import Counter, defaultdict
import csv
import io
import json
import math
from pathlib import Path
from statistics import mean, median
from zipfile import BadZipFile, ZipFile

WHOLE = "Whole slide"
VISITS = {"T0": "Visit 1", "T1": "Visit 2"}
REGION = {"CT": "ROI 1", "IM": "ROI 2"}
TERMS = {
    "IFM1": [("CT", "CD3ep"), ("CT", "CD8ap"), ("IM", "CD3ep"), ("IM", "CD8ap")],
    "IFM2": [("CT", "SMAp"), ("IM", "CD45p"), ("IM", "PD_L1p"), ("IM", "CD4p")],
}
TOPICS = [f"topic:Topic {i}" for i in range(1, 5)]


class Audit:
    def __init__(self, z):
        self.z = z
        self.checks = []

    def table(self, name, added=False):
        files = [p for p in self.z.namelist() if
                 (p.startswith("analysis_") and p.endswith("_" + name + ".csv") if added
                  else p == name + ".csv")]
        if len(files) != 1:
            raise ValueError("Missing or ambiguous table")
        return list(csv.DictReader(io.StringIO(self.z.read(files[0]).decode("utf-8-sig"))))

    def add(self, label, expected, observed, passed):
        self.checks.append(dict(label=label, expected=expected, observed=observed, passed=passed))

    def number(self, label, expected, observed, fmt=",.0f", units=""):
        ok = math.isclose(expected, observed, abs_tol=1e-9, rel_tol=0.)
        def show(v):
            return format(0 if abs(v) < 1e-12 else v, fmt) + units
        self.add(label, show(expected), show(observed), ok)

    def rows(self, label, expected, observed):
        # Normalize insignificant float representation differences in CSVs.
        def counts(rows):
            return Counter(tuple(round(x, 8) if isinstance(x, float) else x for x in row) for row in rows)
        want, got = counts(expected), counts(observed)
        n, matched = want.total(), (want & got).total()
        extra = f" + {(got - want).total()} unexpected" if got.total() > n else ""
        self.add(label, f"{n:,} rows", f"{matched:,} matched{extra}", n > 0 and want == got)


def one(rows, **fields):
    result, = [r for r in rows if all(r[k] == v for k, v in fields.items())]
    return result


def specimens(sections):
    groups = defaultdict(list)
    for s in sections:
        groups[s["patient"], s["visit"]].append(s)
    return groups


def immune(audit, data, sections, profile):
    """Freeze baseline medians from development patients, then pool each specimen."""
    ref = specimens(s for s in data["sections"] if s["reference"])
    selected = specimens(sections)
    parts, scores = [], []
    for model, terms in TERMS.items():
        for region, gate in terms:
            index = data["markers"].index(gate)
            def pooled(slides):
                areas = [s["areas"][REGION[region]] for s in slides]
                n = sum(a["passed"] for a in areas)
                k = sum(a["positive"][index] for a in areas)
                return k, n, k / n
            cutoff = median(pooled(s)[2] for s in ref.values())
            for sample, slides in selected.items():
                k, n, value = pooled(slides)
                parts.append((sample, model, region, gate, k, n, value, cutoff, int(value > cutoff)))
        for key in selected:
            score = sum(p[-1] for p in parts if p[:2] == (key, model))
            scores.append((key, model, score))
    def code(key):
        first = selected[key][0]
        return () if profile else (first["group"], VISITS[first["visit"]])
    observed = audit.table("components" if profile else "ifm_components", added=profile)
    audit.rows("IFM components and votes", (code(key) + tuple(row) for key, *row in parts),
               ((() if profile else (r["group"], r["timepoint"])) +
                (r["model"] if profile else r["feature"].removeprefix("ifm:"), r["region"],
                 r["gate" if profile else "column"], int(r["positive"]), int(r["denominator"]),
                 float(r["fraction"]), float(r["cutoff"]), int(r["vote"])) for r in observed))
    return scores


def profile(audit, data, roi):
    slide = data["sections"][0]
    areas = slide["areas"] if roi else {WHOLE: slide["areas"][WHOLE]}
    counts = audit.table("region_counts")
    audit.number("Cells passing QC", areas[WHOLE]["passed"], int(one(counts, region=WHOLE)["eligible"]))
    if roi:
        union = one(counts, region="ROI union")
        audit.number("Distinct cells in ROIs after QC", areas["ROI union"]["passed"], int(union["eligible"]))
        audit.number("Overlapping cells before QC", areas["ROI union"]["overlap"], int(union["overlap_cells"]))
    audit.rows("Region counts and exclusions",
               ((label, a["total"], a["passed"], a["passed"], a["total"] - a["passed"], a["overlap"] if roi else 0)
                for label, a in areas.items()),
               ((r["region"], int(r["cells"]), int(r["eligible"]), int(r["qc_pass"]), int(r["qc_excluded"]),
                 int(r["overlap_cells"])) for r in counts))
    measurements = audit.table("measurements")
    expected = [(label, marker, positive, a["passed"], a["passed"], 100 * positive / a["passed"])
                for label, a in areas.items() for marker, positive in zip(data["markers"], a["positive"])]
    audit.rows("Marker positives and percentages", expected,
               ((r["region"], r["marker"], int(r["positive"]), int(r["measured"]), int(r["eligible"]), float(r["value"]))
                for r in measurements))
    cd8 = {area: pct for area, gate, _, _, _, pct in expected if gate == "CD8ap"}
    if roi:
        contrast = one(audit.table("roi_contrasts"), marker="CD8ap")
        audit.number("CD8a center minus margin", cd8["ROI 1"] - cd8["ROI 2"],
                     float(contrast["difference"]), ".2f", " pp")
    else:
        audit.number("CD8a positivity", cd8[WHOLE],
                     float(one(measurements, marker="CD8ap")["value"]), ".2f", "%")
    scores = audit.table("scores", added=True)
    for _, model, value in immune(audit, data, [slide], True):
        audit.number(model + " on this section", value, int(one(scores, model=model)["score"]), "d", " / 4")
    topics = audit.table("topic_counts", added=True)
    n = areas[WHOLE]["passed"]
    audit.rows("Frozen LDA topic counts and shares",
               ((i, k, n, k * 100 / n) for i, k in enumerate(areas[WHOLE]["topics"], 1)),
               ((int(r["topic"]), int(r["cells"]), int(r["assigned"]), float(r["percent"])) for r in topics))


def cohort(audit, data, scenario):
    paired = scenario == "paired"
    selected = "ROI 2" if scenario == "margin" else "ROI 1"
    sections = [s for s in data["sections"] if paired or s["visit"] == "T0"]
    qc = audit.table("batch_qc")
    audit.number("Cells passing QC across loaded visits", sum(s["areas"][WHOLE]["passed"] for s in sections),
                 sum(int(r["eligible"]) for r in qc))
    audit.rows("Section counts before and after QC",
               ((s["group"], VISITS[s["visit"]], s["areas"][WHOLE]["total"], s["areas"][WHOLE]["passed"])
                for s in sections),
               ((r["group"], r["timepoint"], int(r["cells"]), int(r["eligible"])) for r in qc))
    groups = defaultdict(list)
    for s in sections:
        groups[VISITS[s["visit"]] if paired else s["group"]].append(s)
    audit.rows("Patient, specimen and section counts",
               ((group, len({s["patient"] for s in rows}), len(specimens(rows)), len(rows),
                 sum(s["areas"][WHOLE]["passed"] for s in rows)) for group, rows in groups.items()),
               ((r["group"], int(r["patients"]), int(r["samples"]), int(r["slides"]), int(r["cells"]))
                for r in audit.table("cohort_counts")))
    expected = defaultdict(list)
    patient = defaultdict(list)
    samples = specimens(sections)
    features = ["gate:" + marker for marker in data["markers"]] + TOPICS
    def vector(a):
        return [a["passed"], *a["positive"], *a["topics"]]
    for s in sections:
        whole, inside = s["areas"][WHOLE], s["areas"][selected]
        outside = [u - v for u, v in zip(vector(whole), vector(inside))]
        for scope, values in [("Whole", vector(whole)), ("InsideROI", vector(inside)), ("OutsideROI", outside)]:
            n = values[0]
            for feat, k in zip(features, values[1:]):
                row = s["group"], VISITS[s["visit"]], scope, feat, k, n, k / n
                expected[feat.split(":")[0]].append(row)
                patient[(s["patient"], s["visit"]), scope, feat].append(100 * k / n)
    for key, model, score in immune(audit, data, sections, False):
        s = samples[key][0]
        denominator = sum(section["areas"][region]["passed"]
                          for section in samples[key] for region in REGION.values())
        expected["ifm"].append((s["group"], VISITS[s["visit"]], "Whole", "ifm:" + model, denominator, score))
        patient[key, "Whole", "ifm:" + model].append(score)
    measured = audit.table("measurements")
    for family, label in (("gate", "Gate counts by section and region"),
                          ("topic", "Frozen LDA counts by section and region"),
                          ("ifm", "IFM1 and IFM2 specimen scores")):
        audit.rows(label, expected[family],
                   ((r["group"], r["timepoint"], r["scope"], r["feature"]) +
                    (() if family == "ifm" else (int(r["numerator"]),)) +
                    (int(r["denominator"]), float(r["value"])) for r in measured if r["feature"].startswith(family + ":")))

    # Each patient's sections have equal weight. Exclude missing visits from both paired means.
    values = defaultdict(lambda: [[], []])
    by_patient = []
    for (key, scope, feature), observations in patient.items():
        pid, visit = key
        if paired and (pid, "T1") not in samples:
            continue
        group = VISITS[visit] if paired else samples[key][0]["group"]
        average = mean(observations)
        by_patient.append((group, scope, feature, average))
        values[scope, feature][int(group in ("B", "Visit 1"))].append(average)
    audit.rows("Patient values after combining sections", by_patient,
               ((r["group"], r["scope"], r["feature"], float(r["value"])) for r in audit.table("patients")))
    results = audit.table("results")
    audit.rows("Group means and differences",
               ((scope, feat, len(a), len(b), mean(a), mean(b), mean(a) - mean(b))
                for (scope, feat), (a, b) in values.items()),
               ((r["scope"], r["feature"], int(r["na"]), int(r["nb"]), float(r["a"]), float(r["b"]),
                 float(r["effect"])) for r in results))
    for scope in ("Whole", "InsideROI"):
        a, b = values[scope, "gate:CD8ap"]
        row = one(results, scope=scope, feature="gate:CD8ap")
        if scope == "Whole":
            audit.number("Complete pairs" if paired else "Patients per group", len(a), int(row["na"]))
        area = "whole section" if scope == "Whole" else "margin" if selected == "ROI 2" else "center"
        audit.number(f"CD8a {area} " + ("T1 − T0" if paired else "A − B"),
                     mean(a) - mean(b), float(row["effect"]), ".2f", " pp")


def validate(size, scenario, archive):
    """Validate only a server-generated demo export against the bundled study key."""
    if size not in ("Mini", "Standard") or scenario not in ("slide", "roi", "center", "margin", "paired"):
        raise ValueError("Choose a tutorial dataset and report.")
    key = Path(__file__).resolve().parent / "demo/tutorial_truth.json"
    data = json.loads(key.read_text(encoding="utf-8"))[size]
    try:
        with ZipFile(archive) as z:
            audit = Audit(z)
            if scenario in ("slide", "roi"):
                profile(audit, data, scenario == "roi")
            else:
                cohort(audit, data, scenario)
            checks = audit.checks
    except (BadZipFile, csv.Error, KeyError, TypeError, ValueError, OSError, OverflowError):
        checks = [dict(label="Report tables", expected="Complete export", observed="Missing or invalid data",
                       passed=False)]
    note = (f"LDA checks compare counts from the frozen model. In a separate test on {data['held_out']} "
            f"held-out patients, {data['accuracy']:.1%} of cells matched their simulated niche.")
    if size == "Mini":
        note += " Mini is for practice. Use Standard to demonstrate niche recovery."
    return dict(passed=all(c["passed"] for c in checks) and bool(checks), checks=checks, note=note)
