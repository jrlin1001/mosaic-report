"""Two-sided rank tests with one observation per patient in each arm."""
from collections import defaultdict

import numpy as np
import pandas as pd
from scipy.stats import false_discovery_control, mannwhitneyu, wilcoxon


def compare(sections, p):
    """Aggregate measured cells before testing. Adjust the requested marker family together."""
    by = p.get("by")
    a, b = (str(p.get(k) or "").strip() for k in ("a", "b"))
    markers = p.get("markers")
    if by not in ("cohort", "timepoint") or not a or not b or a == b:
        raise ValueError("Select two distinct cohorts or two distinct timepoints.")
    if (not isinstance(markers, list) or not markers or
            not all(isinstance(m, str) and m and m != "CellID" for m in markers)
            or len(set(markers)) != len(markers)):
        raise ValueError("Select one or more distinct measurements.")
    paired = by == "timepoint"
    groups = {a: defaultdict(list), b: defaultdict(list)}
    for s in sections:
        label = str(s.meta.get(by) or "").strip()
        if label not in groups:
            continue
        if s.meta.get("demo"):
            raise ValueError("Demo sections and copies cannot be used for patient tests.")
        patient = str(s.meta.get("patient") or "").strip()
        if not patient:
            raise ValueError("Assign patient IDs to all sections in the two selected groups.")
        missing = [m for m in markers if m not in s.df]
        if missing:
            raise ValueError(f"Missing {missing[0]} in group {label}. Choose shared measurements.")
        groups[label][patient].append(s.df)
    if not paired and groups[a].keys() & groups[b].keys():
        raise ValueError("Independent cohorts cannot contain the same patient ID.")

    results = []
    for marker in markers:
        binary = True
        means = {a: {}, b: {}}
        for label, patients in groups.items():
            for patient, frames in patients.items():
                total, count = 0., 0
                for df in frames:
                    raw = df[marker].dropna()
                    v = pd.to_numeric(raw, errors="coerce").to_numpy(dtype=float)
                    if not np.isfinite(v).all():
                        raise ValueError(f"Use finite numeric values for {marker}.")
                    binary = binary and bool(((v == 0) | (v == 1)).all())
                    total += float(v.sum())
                    count += len(v)
                if count:
                    means[label][patient] = total / count
        if paired:
            common = sorted(means[a].keys() & means[b].keys())
            x, y = (np.array([means[g][key] for key in common]) for g in (a, b))
        else:
            x, y = (np.array(list(means[g].values())) for g in (a, b))
        if min(len(x), len(y)) < 2:
            required = "complete patient pairs" if paired else "independent patients per group"
            raise ValueError(f"{marker} requires at least two {required} with measurements.")
        if paired:
            diff = x - y
            prob = 1.0 if np.all(diff == 0) else float(wilcoxon(diff, alternative="two-sided").pvalue)
        else:
            prob = float(mannwhitneyu(x, y, alternative="two-sided").pvalue)
        ma, mb = float(x.mean()), float(y.mean())
        if not np.isfinite([ma, mb, ma - mb, prob]).all():
            raise ValueError(f"Could not compute a finite test for {marker}.")
        results.append(dict(marker=marker, measure="fraction" if binary else "mean",
                            n_a=len(x), n_b=len(y), omitted_a=len(groups[a])-len(x),
                            omitted_b=len(groups[b])-len(y), mean_a=ma, mean_b=mb,
                            effect=ma-mb, p=prob))
    adjusted = false_discovery_control([r["p"] for r in results], method="bh")
    for r, q in zip(results, adjusted):
        r["q"] = float(q)
    return dict(by=by, a=a, b=b, test="Wilcoxon signed-rank" if paired else "Mann-Whitney U",
                paired=paired, results=results)
