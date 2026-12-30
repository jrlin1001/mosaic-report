"""Descriptive, traceable findings drawn exclusively from coded result tables.

Selection uses the requested focus, template, eligible counts and table order.
Neither significance nor the size or sign of the observed effect selects a finding.
CSV row references count data records from one and exclude the header.
"""
import csv
import hashlib
import json
from math import isfinite
from pathlib import Path

from cohort_pdf import _num, _scope


_UNITS = {"gate": "%", "double": "%", "topic": "%", "mean": "raw",
          "ifm": "score", "graph": "ratio", "pair": "proximity"}
_STANDARD = ("gate", "ifm", "topic", "mean", "double", "graph", "pair")
_IMMUNE = ("ifm", "topic", "gate", "double", "graph", "pair", "mean")
_REGION_TEXT = {"Whole": "In whole tissue", "InsideROI": "Inside the ROI",
                "OutsideROI": "Outside the ROI", "Tumor center": "In the tumor center",
                "Invasive margin": "At the invasive margin", "Stroma": "In the stroma",
                "Epithelium": "In the epithelium", "Perivascular": "In perivascular tissue"}


def _table(coded, filename):
    path = coded / filename
    if path.is_file():
        with path.open(encoding="utf-8-sig", newline="") as stream:
            yield from enumerate(csv.DictReader(stream), 1)


def _number(value):
    if value in (None, ""):
        return None
    x = float(value)
    return x if isfinite(x) else None


def _name(family, name):
    if family == "gate":
        return (name.removesuffix("p") or name) + " positivity"
    if family == "double":
        return name + " co-expression"
    if family == "topic":
        return name + " fraction"
    if family == "ifm":
        return name + " score"
    if family == "graph":
        return name.replace("|", " ↔ ") + " enrichment"
    if family == "pair":
        return name.replace("|", " → ") + " proximity"
    return name


def _value(x, unit):
    return _num(x, percentage=unit == "%") + ("%" if unit == "%" else "")


def _difference(x, unit):
    value = _num(x, percentage=unit == "%")
    if x > 0 and value != "0.00":
        value = "+" + value
    return value + (" percentage points" if unit == "%" else "")


def _record(mode, source, row, section, feature, scope, name, text, unit,
            a, na, label_a, *, b=None, nb=None, label_b="", effect=None,
            low=None, high=None, q=None, primary="", positive=None):
    if len(text) > 220:
        # A pair may contain two 64-character labels. Keep the exact feature
        # key in the evidence and shorten the noun, never the qualifications.
        text = text.replace(name, "measurement", 1)
    item = dict(source=source, row=row, section=section, feature=feature, scope=scope,
                label=f"{name} · {_scope(scope)}", text=text, unit=unit,
                a=a, na=na, label_a=label_a, b=b, nb=nb, label_b=label_b,
                effect=effect, low=low, high=high, q=q, set=primary, mode=mode,
                positive=positive)
    # A saved annotation must never attach to a new estimate. Row numbers may
    # shift when another measurement is added, without changing these facts.
    facts = {k: v for k, v in item.items() if k not in ("row", "text", "label", "section")}
    item["id"] = hashlib.sha256(json.dumps(facts, sort_keys=True, allow_nan=False).encode()).hexdigest()[:20]
    return item


def _profiles(coded, focus):
    # Counts come from the same marker/region, not the total number of cells in
    # that region. Missing marker calls therefore never inflate the denominator.
    measured = {}
    single = []
    roi = (coded / "roi_contrasts.csv").is_file()
    for i, r in _table(coded, "measurements.csv"):
        n, v = int(r["measured"]), _number(r["value"])
        if n and v is not None:
            measured[r["marker"], r["region"]] = n
            single.append((i, r, n, v))
    ranked = []
    for i, r in _table(coded, "roi_contrasts.csv"):
        marker, left, right = r["marker"], r["region_a"], r["region_b"]
        a, b, effect = (_number(r[k]) for k in ("a", "b", "difference"))
        na, nb = measured.get((marker, left)), measured.get((marker, right))
        if not na or not nb or None in (a, b, effect):
            continue
        unit = "%" if r["metric"] == "positivity" else "raw"
        name = _name("gate", marker) if unit == "%" else "Mean " + marker
        text = (f"{name} was {_value(a, unit)} in {left} (n={na:,}) and "
                f"{_value(b, unit)} in {right} (n={nb:,}). "
                f"{left} minus {right} was {_difference(effect, unit)}.")
        finding = _record("roi", "roi_contrasts.csv", i, "overview" if marker == focus else "markers",
                          marker, f"{left} vs {right}", name, text, unit, a, na, left,
                          b=b, nb=nb, label_b=right, effect=effect)
        ranked.append(((marker != focus, -min(na, nb), i), finding))
    if not ranked:
        # Fall back to a measured region if there is no estimable ROI contrast.
        for i, r, n, value in single:
            scope, marker, unit = r["region"], r["marker"], r["unit"]
            if roi and not (scope.startswith("ROI ") and scope[4:].isdigit()):
                continue
            where = f"In {scope}" if roi else "Across the slide"
            positive = int(r["positive"]) if unit == "%" else None
            cells = "cell" if n == 1 else "cells"
            if unit == "%":
                name = _name("gate", marker)
                text = f"{where}, {name} was {_value(value, unit)} ({positive:,} of {n:,} measured {cells})."
            else:
                name = "Mean " + marker
                text = f"{where}, mean {marker} was {_value(value, unit)} across {n:,} measured {cells}."
            finding = _record("roi" if roi else "slide", "measurements.csv", i,
                              "overview" if marker == focus and not roi else "markers",
                              marker, scope, name, text, unit, value, n, scope, positive=positive)
            ranked.append(((marker != focus, -n, i), finding))
    return [item for _, item in sorted(ranked, key=lambda pair: pair[0])[:3]]


def _cohort_row(report, filename, i, r):
    feature, scope, mode = r["feature"], r["scope"], report["mode"]
    family, _, key = feature.partition(":")
    if r["set"] != report["primary"] or family not in _UNITS:
        return None
    a, b, effect = (_number(r[k]) for k in ("a", "b", "effect"))
    na, nb = int(r["na"]), int(r["nb"])
    if not na or a is None:
        return None
    label_a, label_b = report["a"], report["b"]
    name, unit = _name(family, key), _UNITS[family]
    where = _REGION_TEXT.get(scope, f"For {_scope(scope)}")
    subject = f"{where}, mean {name}"
    if family == "ifm" and scope == "Whole":
        # IFM uses multiple compartments even though its row is stored in Whole.
        subject = f"Mean {name}"
    if mode == "descriptive":
        b = nb = effect = None
        people = "patient" if na == 1 else "patients"
        text = f"{subject} was {_value(a, unit)} across {na:,} {people}."
    else:
        if not nb or b is None or effect is None or (mode == "paired" and na != nb):
            return None
        x, y = _value(a, unit), _value(b, unit)
        if mode == "paired":
            pairs = "pair" if na == 1 else "pairs"
            text = (f"{subject} was {x} at {label_a} and {y} at {label_b} "
                    f"({na:,} complete {pairs}).")
        else:
            text = (f"{subject} was {x} in {label_a} (n={na:,}) "
                    f"and {y} in {label_b} (n={nb:,}).")
        text += f" {label_a} minus {label_b} was {_difference(effect, unit)}."
        if min(na, nb) < 2:
            text += " Descriptive only."
    section = "regional" if filename == "regional_results.csv" else family
    return _record(mode, filename, i, section, feature, scope, name, text, unit,
                   a, na, label_a, b=b, nb=nb, label_b=label_b, effect=effect,
                   low=_number(r.get("low")), high=_number(r.get("high")),
                   q=_number(r.get("q")), primary=r["set"])


def findings(report, coded, template, focus=""):
    """Return up to three numerical statements, in presentation order."""
    coded = Path(coded)
    if "_profile" in report:
        return _profiles(coded, focus)
    selected = []
    regional = report.get("regional", {})
    if regional and template != "immune":
        by_scope = {}
        for i, row in _table(coded, "regional_results.csv"):
            if row["feature"] == regional["focus"]:
                item = _cohort_row(report, "regional_results.csv", i, row)
                if item:
                    by_scope[row["scope"]] = item
        for scope in dict.fromkeys(["Whole", "Tumor center", "Invasive margin", *by_scope]):
            if scope in by_scope:
                selected.append(by_scope[scope])
                if len(selected) == 3:
                    return selected

    families = _IMMUNE if template == "immune" else _STANDARD
    ranked = []
    for i, row in _table(coded, "results.csv"):
        item = _cohort_row(report, "results.csv", i, row)
        if not item or any((s["feature"], s["scope"]) == (item["feature"], item["scope"]) for s in selected):
            continue
        coverage = min(item["na"], item["nb"] or item["na"])
        priority = (focus not in (item["feature"], item["feature"].partition(":")[2]),
                    families.index(item["section"]), -coverage, i)
        ranked.append((priority, item))
    options = [item for _, item in sorted(ranked, key=lambda pair: pair[0])]
    if not selected and options:
        selected.append(options[0])
        # Retain the reference and the selected ROI for the lead marker.
        if template != "immune":
            for item in options[1:]:
                if item["feature"] == selected[0]["feature"] and item["scope"] in ("Whole", "InsideROI"):
                    selected.append(item)
                    break
    for distinct in (True, False):
        for item in options:
            if len(selected) == 3:
                break
            if item not in selected and (not distinct or all(x["section"] != item["section"] for x in selected)):
                selected.append(item)
    return selected
