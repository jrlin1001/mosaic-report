"""Two-sided rank tests with one observation per patient in each arm."""
from collections import defaultdict
from math import fsum

import numpy as np
import pandas as pd
from scipy.stats import false_discovery_control, mannwhitneyu, wilcoxon


BOOTSTRAP_COUNT = 10_000
BOOTSTRAP_SEED = 42


def _mean(values):
    """Accurate mean even when summing unscaled measurements would overflow."""
    try:
        return fsum(values) / len(values)
    except OverflowError:
        scale = float(np.max(np.abs(values)))
        return (fsum(values / scale) / len(values)) * scale


def _resampled_means(rng, values):
    # Bound temporary allocations even for large patient cohorts.
    means = np.empty(BOOTSTRAP_COUNT)
    step = max(1, 500_000 // len(values))
    for start in range(0, len(means), step):
        block = means[start:start + step]
        indices = rng.integers(len(values), size=(len(block), len(values)))
        block[:] = values[indices].mean(axis=1)
    return means


def _interval(x, y=None):
    """Bootstrap paired differences (one array) or independent patient means (two arrays)."""
    # Start the same stream for each marker, independent of the requested marker order.
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    if y is None:
        exponent = int(np.frexp(np.abs(x).max())[1])
        differences = np.ldexp(x, -exponent)
        effect = _mean(differences)
        draws = _resampled_means(rng, differences)
    else:
        # Remove a common offset and scale by a power of two to avoid overflow.
        origin = np.clip(0., min(x.min(), y.min()), max(x.max(), y.max()))
        a, b = x - origin, y - origin
        exponent = int(np.frexp(max(np.abs(a).max(), np.abs(b).max()))[1])
        a, b = np.ldexp(a, -exponent), np.ldexp(b, -exponent)
        effect = _mean(a) - _mean(b)
        draws = _resampled_means(rng, a) - _resampled_means(rng, b)
    limits = np.quantile(draws, [.025, .975], method="linear")
    with np.errstate(over="ignore"):
        return np.ldexp([effect, *limits], exponent).tolist()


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
                parts = []
                for df in frames:
                    raw = df[marker].dropna()
                    v = pd.to_numeric(raw, errors="coerce").to_numpy(dtype=float)
                    if not np.isfinite(v).all():
                        raise ValueError(f"Use finite numeric values for {marker}.")
                    binary = binary and bool(((v == 0) | (v == 1)).all())
                    if len(v):
                        parts.append(v)
                if parts:
                    means[label][patient] = _mean(parts[0] if len(parts) == 1 else np.concatenate(parts))
        if paired:
            common = sorted(means[a].keys() & means[b].keys())
            x, y = (np.array([means[g][key] for key in common]) for g in (a, b))
        else:
            x, y = (np.array([means[g][key] for key in sorted(means[g])]) for g in (a, b))
        if min(len(x), len(y)) < 2:
            required = "complete patient pairs" if paired else "independent patients per group"
            raise ValueError(f"{marker} requires at least two {required} with measurements.")
        if paired:
            with np.errstate(over="ignore"):
                diff = x - y
            if not np.isfinite(diff).all():
                raise ValueError(f"Pair differences exceed numeric range for {marker}.")
            prob = 1.0 if np.all(diff == 0) else float(wilcoxon(diff, alternative="two-sided").pvalue)
        else:
            prob = float(mannwhitneyu(x, y, alternative="two-sided").pvalue)
        ma, mb = _mean(x), _mean(y)
        effect, low, high = _interval(diff) if paired else _interval(x, y)
        if not np.isfinite([ma, mb, effect, low, high, prob]).all():
            raise ValueError(f"Could not compute a finite test for {marker}.")
        results.append(dict(marker=marker, measure="fraction" if binary else "mean",
                            n_a=len(x), n_b=len(y), omitted_a=len(groups[a])-len(x),
                            omitted_b=len(groups[b])-len(y), mean_a=ma, mean_b=mb,
                            effect=effect, low=low, high=high, p=prob))
    adjusted = false_discovery_control([r["p"] for r in results], method="bh")
    for r, q in zip(results, adjusted):
        r["q"] = float(q)
    return dict(by=by, a=a, b=b, test="Wilcoxon signed-rank" if paired else "Mann-Whitney U",
                paired=paired, results=results, ci_level=0.95,
                ci_method=("Percentile bootstrap of complete patient-pair differences (A − B)"
                           if paired else "Percentile bootstrap of patient means within each cohort (A − B)"),
                bootstrap_count=BOOTSTRAP_COUNT, bootstrap_seed=BOOTSTRAP_SEED)
