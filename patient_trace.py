"""Trace one immutable, coded comparison to its eligible patient and section rows."""
import csv
import json
from math import isclose

from cohort_stats import PERCENT, _aggregate


LIMIT = 30
KEYS = ("set", "scope", "feature")


def _read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def _page(path, choice, groups, paired, offset):
    # patients.csv already excludes incomplete pairs and patients without
    # eligible measurements. Preserve the run's values and visit order.
    # Each group was written in patient code order. For paired comparisons
    # interleave the visits while retaining only this page in memory.
    counts = {g["group"]: 0 for g in groups}
    page = {}
    for r in _read(path):
        if any(r[k] != choice[k] for k in KEYS):
            continue
        group = r["group"]
        pos = 2 * counts[group] + (group != groups[0]["group"]) if paired else sum(counts.values())
        counts[group] += 1
        if offset <= pos < offset + LIMIT:
            page[pos] = dict(patient=r["patient"], group=group, value=float(r["value"]),
                             cells=int(r["cells"]), sections=int(r["sections"]), parts=[])
    if any(counts.values()) and any(counts[g["group"]] != g["n"] for g in groups):
        raise ValueError("Saved patient counts do not match this comparison.")
    return [page[i] for i in sorted(page)], sum(counts.values())


def _parts(path, choice, rows, recipe, units, level):
    by_key = {(row["patient"], row["group"]): row["parts"] for row in rows}
    mode = recipe["mode"]
    for r in _read(path):
        if r["scope"] != choice["scope"] or r["feature"] != choice["feature"]:
            continue
        if choice["set"] != "All" and choice["set"] != r["source"]:
            continue
        group = r["timepoint"] if mode == "paired" else r["group"] if mode == "groups" else "All"
        parts = by_key.get((r["patient"], group))
        if parts is None or not r["value"]:
            continue
        # The run exports section values before applying minimum cell counts.
        # Each marker can have a different measured denominator after QC.
        n = int(r["denominator"])
        if n < recipe["min_cells"]:
            continue
        value = float(r["value"]) * (100 if units == "percent" else 1)
        # IFM is pooled once per specimen and attached to its first section
        # for storage. Do not attribute that score to an individual slide.
        parts.append(dict(sample=r["sample"], section="" if level == "specimen" else r["section"],
                          slide="" if level == "specimen" else r["slide"], value=value,
                          numerator=int(r["numerator"]) if r.get("numerator") else None, denominator=n))
    for row in rows:
        parts = row["parts"]
        if not parts or len(parts) != row["sections"]:
            raise ValueError("Saved measurement counts do not match the patient table.")
        value, n = _aggregate([(p["value"], p["denominator"]) for p in parts], recipe["repeat"] == "weighted")
        if n != row["cells"] or not isclose(value, row["value"], rel_tol=1e-12, abs_tol=1e-12):
            raise ValueError("Saved measurements do not match the patient estimate.")


def trace(folder, req):
    """Read only fixed products of the server-selected run. Offsets count patient/visit rows."""
    index, offset = req.get("index"), req.get("offset", 0)
    if type(offset) is not int or offset < 0 or (index is not None and (type(index) is not int or index < 0)):
        raise ValueError("Choose a valid result and patient offset.")
    empty = dict(choices=[], index=None, units="", groups=[], result=None, patients=[],
                 offset=0, limit=LIMIT, total=0, mode="", repeat="", min_cells=None, level="")
    paths = [folder / name for name in ("recipe.json", "results.csv", "patients.csv", "measurements.csv")]
    if folder.is_symlink() or any(p.is_symlink() or not p.is_file() for p in paths):
        return empty
    settings, results, patients, measurements = paths
    recipe = json.loads(settings.read_text(encoding="utf-8-sig"))
    valid = [r for r in _read(results) if int(r["na"]) + int(r["nb"])]
    count = len(valid)
    # A regional table carries its own whole-tissue reference. Keep the main
    # result when it is already present so the selector never duplicates it.
    regional = [folder / ("regional_" + path.name) for path in paths[1:]]
    if all(p.is_file() and not p.is_symlink() for p in regional):
        standard = {tuple(r[k] for k in KEYS) for r in valid}
        valid.extend(r for r in _read(regional[0])
                     if int(r["na"]) + int(r["nb"]) and tuple(r[k] for k in KEYS) not in standard)
    if not valid:
        return empty
    choices = [{k: r[k] for k in KEYS} for r in valid]
    if index is None:
        index = next((i for i, r in enumerate(choices)
                      if r["set"] == "All" and r["feature"] == "gate:CD8ap"), 0)
    if index >= len(choices):
        raise ValueError("Choose an available result.")
    if index >= count:
        _, patients, measurements = regional
    choice, saved = choices[index], valid[index]
    result = dict(choice, family=saved["family"])
    for k in ("na", "nb", "omitted_a", "omitted_b"):
        result[k] = int(saved[k])
    for k in ("a", "b", "effect", "low", "high", "ratio", "p", "q"):
        result[k] = float(saved[k]) if saved[k] else None
    mode = recipe["mode"]
    arms = ("a",) if mode == "descriptive" else ("a", "b")
    groups = [dict(group=recipe[k], n=result["n" + k], mean=result[k], omitted=result["omitted_" + k])
              for k in arms]
    family = result["family"]
    units = "percent" if family in PERCENT else {"mean": "mean", "ifm": "score"}.get(family, "value")
    level = "summary" if recipe.get("kind") == "summary" else "specimen" if family == "ifm" else "section"
    page, total = _page(patients, choice, groups, mode == "paired", offset)
    if not total:
        return empty
    if page:
        _parts(measurements, choice, page, recipe, units, level)
    return dict(choices=choices, index=index, units=units, groups=groups, result=result, patients=page,
                offset=offset, limit=LIMIT, total=total, mode=mode, repeat=recipe["repeat"],
                min_cells=recipe["min_cells"], level=level)
