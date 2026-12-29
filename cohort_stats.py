"""Patient-level contrasts for section summaries. All identifiers must be coded upstream."""
from collections import defaultdict
from math import fsum, isfinite

import numpy as np
from scipy.stats import false_discovery_control, mannwhitneyu, wilcoxon

from patient import _interval, _mean


PERCENT = {"gate", "double", "topic"}


def _text(x):
    return "" if x is None else str(x).strip()


def _count(x):
    try:
        number = float(x)
        if number >= 0 and number.is_integer():
            return int(number)
    except (ValueError, TypeError, OverflowError):
        pass
    raise ValueError("Cell counts must be nonnegative integers.")


def _aggregate(parts, weighted):
    """Weights only apply within a patient, never across patients."""
    count = sum(n for _, n in parts)
    values = np.asarray([v for v, _ in parts])
    if weighted and len(parts) > 1:
        # Scale before multiplying so a large count cannot overflow the numerator.
        scale = max(abs(values))
        mean = scale * fsum((v / scale) * (n / count) for v, n in parts) if scale else 0.0
    else:
        mean = _mean(values)
    return float(mean), count


def _contrast(source, scope, feature, groups, eligible, paired, weighted, patients):
    family = feature.split(":", 1)[0]
    labels = list(groups)
    keys = [set(g) for g in groups.values()]
    if paired:
        keys = [keys[0] & keys[1]] * 2
    arms = [[], []]
    omitted = [0, 0]
    for i, label in enumerate(labels):
        omitted[i] = len(eligible[label]) - len(keys[i])
        for code in sorted(keys[i]):
            parts = groups[label][code]
            number, count = _aggregate(parts, weighted)
            arms[i].append(number)
            patients.append(dict(set=source, scope=scope, feature=feature, patient=code,
                                 group=label, value=number, cells=count, sections=len(parts)))

    # Pseudonyms may change on a later run. Sort by values for a repeatable
    # bootstrap, preserving the same patient order in the two paired arms.
    if paired and arms[0]:
        arms = list(zip(*sorted(zip(*arms))))
    elif not paired:
        for arm in arms:
            arm.sort()
    x, y = (np.asarray(v, dtype=float) for v in arms)
    ma = float(_mean(x)) if len(x) else None
    mb = float(_mean(y)) if len(y) else None
    effect = low = high = ratio = p = None
    if len(x) and len(y):
        effect = ma - mb
        if mb != 0 and isfinite(ma / mb):
            ratio = ma / mb
        if min(len(x), len(y)) >= 2:
            if paired:
                with np.errstate(over="ignore"):
                    diff = x - y
                if not np.isfinite(diff).all():
                    raise ValueError("Paired differences exceed the supported numeric range.")
                p = 1.0 if not diff.any() else float(wilcoxon(diff, alternative="two-sided").pvalue)
                effect, low, high = _interval(diff)
            else:
                p = float(mannwhitneyu(x, y, alternative="two-sided").pvalue)
                effect, low, high = _interval(x, y)
    if any(v is not None and not isfinite(v) for v in (ma, mb, effect, low, high, p)):
        raise ValueError("A patient comparison exceeds the supported numeric range.")
    return dict(set=source, scope=scope, feature=feature, na=len(x), nb=len(y), a=ma, b=mb,
                effect=effect, low=low, high=high, ratio=ratio, p=p, q=None,
                values_a=x.tolist(), values_b=y.tolist(), omitted_a=omitted[0],
                omitted_b=omitted[1], family=family)


def compute(rows, cfg):
    """Compare groups or matched visits, or summarize one descriptive population.

    Input fractions are in [0,1]. Their exported means are percentages and
    differences are percentage points. Other features retain their units.
    Missing observations are omitted per feature. Optional feature-specific
    denominators override the regional cell count for filtering and weighting.
    """
    mode = cfg.get("mode", "groups")
    repeat = cfg.get("repeat", "equal")
    if mode not in ("groups", "paired", "descriptive"):
        raise ValueError("Choose a group comparison, paired visits or a descriptive report.")
    if repeat not in ("equal", "weighted", "reject"):
        raise ValueError("Choose a valid rule for repeated samples.")
    labels = [_text(cfg.get(k)) for k in ("a", "b")]
    if mode == "descriptive":
        labels = ["All"]
    elif not all(labels) or labels[0] == labels[1]:
        raise ValueError("Choose two different groups or visits.")
    paired = mode == "paired"
    minimum = max(1, _count(cfg.get("min_cells", 1)))
    visit = _text(cfg.get("timepoint"))
    primary = _text(cfg.get("primary")) or "All"
    selected = []
    assignments = {}
    sources = set()
    for row in rows:
        timepoint = _text(row.get("timepoint"))
        if not paired and visit and timepoint != visit:
            continue
        source = _text(row.get("source")) or "Unspecified"
        if primary != "All" and not cfg.get("sensitivity") and source != primary:
            continue
        arm = timepoint if paired else _text(row.get("group")) if mode == "groups" else "All"
        if arm not in labels:
            continue
        patient = _text(row.get("patient"))
        if not patient:
            raise ValueError("Every included observation needs a coded patient ID.")
        if row.get("demo") and mode != "descriptive":
            raise ValueError("Demo copies support descriptive summaries only.")
        if mode == "groups" and assignments.setdefault(patient, arm) != arm:
            raise ValueError("Conflicting patient assignments across independent groups.")
        sources.add(source)
        selected.append((row, source, arm, patient))
    if not selected or (primary != "All" and primary not in sources):
        raise ValueError("No eligible rows for the selected source, groups or visits.")
    sets = [primary]
    if cfg.get("sensitivity") and (len(sources) > 1 or primary != "All"):
        if "All" in sources:
            raise ValueError("Rename the source called All to distinguish it from pooled results.")
        sets.extend(s for s in ["All", *sorted(sources)] if s != primary)

    warnings = set()
    families = defaultdict(list)
    results, patients = [], []
    for source in sets:
        measurements = {}
        specimens = {}
        eligible = {label: set() for label in labels}
        for row, src, arm, patient in selected:
            if source != "All" and src != source:
                continue
            eligible[arm].add(patient)
            scope = _text(row.get("scope")) or "Whole"
            n = _count(row["n"])
            sample = _text(row.get("sample")) or _text(row.get("slide"))
            key = (scope, arm, patient)
            specimen = (sample, _text(row.get("timepoint")))
            denominators = row.get("denominators") or {}
            for feature, raw in row["values"].items():
                if not isinstance(feature, str) or not feature.partition(":")[2]:
                    raise ValueError("Provide a feature family and name.")
                family = feature.split(":", 1)[0]
                pair = (scope, feature)
                if pair not in measurements:
                    measurements[pair] = {label: defaultdict(list) for label in labels}
                if raw is None:
                    warnings.add("Missing measurements were omitted separately for each feature.")
                    continue
                count = _count(denominators.get(feature, n))
                if count < minimum:
                    warnings.add("Some measurements fell below the minimum eligible cell count.")
                    continue
                if specimens.setdefault(key, specimen) != specimen:
                    if repeat == "reject":
                        raise ValueError("Repeated samples require an index specimen or an averaging rule.")
                    warnings.add("Repeated specimens were combined within patients. Check specimen and visit eligibility.")
                value = float(raw)
                if not isfinite(value):
                    raise ValueError("Use finite measurements or mark missing measurements as null.")
                if family in PERCENT:
                    if not 0 <= value <= 1:
                        raise ValueError("Gate and topic fractions must be between zero and one.")
                    value *= 100
                measurements[pair][arm][patient].append((value, count))

        for (scope, feature), groups in measurements.items():
            result = _contrast(source, scope, feature, groups, eligible, paired, repeat == "weighted", patients)
            if result["omitted_a"] or result["omitted_b"]:
                if paired:
                    warnings.add("Only patients with both visits for a measurement enter that comparison.")
                else:
                    warnings.add("Some patients lack eligible measurements for one or more regions or features.")
            if result["p"] is not None:
                families[source, scope, result["family"]].append(result)
            elif mode != "descriptive":
                warnings.add("Tests and intervals require two patients per group or two complete pairs.")
            results.append(result)
        if source == primary and not patients:
            raise ValueError("No eligible primary measurements. Check cell counts and complete visits.")
    for family in families.values():
        q = false_discovery_control([r["p"] for r in family], method="bh")
        for result, value in zip(family, q):
            result["q"] = float(value)
    return dict(results=results, patients=patients, primary=primary, warnings=sorted(warnings))
