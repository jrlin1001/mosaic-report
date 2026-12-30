"""Validate an appended run against the retained coded exports before committing it."""
from collections import defaultdict
import csv
import hashlib
import json
from math import isclose
from statistics import mean

from cohort_stats import PERCENT, _aggregate

TABLES = (
    ("update_summary.csv", "Cohort update"),
    ("update_results.csv", "Estimates before and after"),
    ("update_patients.csv", "Patient eligibility and changes"),
    ("update_batches.csv", "Acquisition batch comparisons"),
    ("update_models.csv", "Saved model checks"),
)
RESULT = ("set", "scope", "feature")
PATIENT = (*RESULT, "patient", "group")
SECTION = ("source", "slide", "section", "sample", "patient", "timepoint", "scope", "feature")
FIELDS = ("na", "nb", "a", "b", "effect", "low", "high", "p", "q", "omitted_a", "omitted_b")


def _read(folder, name):
    path = folder / name
    if path.is_file():
        with path.open(encoding="utf-8-sig", newline="") as stream:
            yield from csv.DictReader(stream)


def _index(folder, name, key):
    # Regional files also include a whole-tissue reference. Never count it twice.
    result = {}
    for file in (name, "regional_" + name):
        for row in _read(folder, file):
            k = tuple(row[field] for field in key)
            if k in result:
                if file == name or row["scope"] != "Whole":
                    raise ValueError("Duplicate measurements in a saved run. Check the section assignments.")
                continue
            result[k] = row
    return result


def _same(a, b, fields):
    if not a or not b:
        return False
    for key in fields:
        x, y = a.get(key), b.get(key)
        if x != y and (not x or not y or not isclose(float(x), float(y), abs_tol=1e-12, rel_tol=1e-12)):
            return False
    return True


def _unit(feature):
    return "percentage points" if feature.partition(":")[0] in PERCENT else "original"


def _verify_sections(before, after, added_specimens):
    old = _index(before, "measurements.csv", SECTION)
    new = _index(after, "measurements.csv", SECTION)
    checked = pooled = 0
    for k, row in old.items():
        if _same(row, new.get(k), ("value", "numerator", "denominator")):
            checked += 1
            continue
        specimen = tuple(row[c] for c in ("source", "patient", "sample", "timepoint"))
        if row["feature"].startswith("ifm:") and specimen in added_specimens:
            pooled += 1
            continue
        raise ValueError("An existing section measurement changed or disappeared. Check the gates, models and marker mapping.")
    return checked, pooled


def _patients(before, after, touched):
    prior = _index(before, "patients.csv", PATIENT)
    current = _index(after, "patients.csv", PATIENT)
    rows = []
    for key in sorted(prior.keys() | current.keys()):
        a, b = prior.get(key), current.get(key)
        fields = dict(zip(PATIENT, key))
        if _same(a, b, ("cells", "sections", "value")):
            status = "unchanged"
        elif fields["patient"] not in touched:
            raise ValueError("An unchanged patient gained or lost an estimate, or its value changed. Check comparability before updating.")
        elif not a:
            status = "newly eligible"
        elif not b:
            status = "no longer eligible"
        else:
            status = "updated"
        rows.append(dict(fields, status=status,
                         value_units="percent" if fields["feature"].partition(":")[0] in PERCENT else "original",
                         delta_units=_unit(fields["feature"]),
                         old_value=a and a["value"], new_value=b and b["value"],
                         delta=float(b["value"])-float(a["value"]) if a and b else None,
                         old_cells=a and a["cells"], new_cells=b and b["cells"],
                         old_sections=a and a["sections"], new_sections=b and b["sections"]))
    return rows


def _results(before, after):
    old, new = (_index(d, "results.csv", RESULT) for d in (before, after))
    rows = []
    for key in sorted(old.keys() | new.keys()):
        a, b = old.get(key), new.get(key)
        status = ("new" if not a else "removed" if not b else
                  "unchanged" if _same(a, b, FIELDS) else "updated")
        item = dict(zip(RESULT, key))
        item.update(status=status, effect_units=_unit(item["feature"]),
                    mean_units="percent" if item["feature"].partition(":")[0] in PERCENT else "original")
        for field in FIELDS:
            item["old_" + field] = a and a.get(field)
            item["new_" + field] = b and b.get(field)
        for field in ("effect", "a", "b"):
            x, y = item["old_" + field], item["new_" + field]
            item["delta_" + field] = float(y) - float(x) if x and y else None
        rows.append(item)
    return rows


def _batches(before, after, cfg):
    """Descriptive means per patient within each acquisition batch, by arm.

    A patient can appear in multiple batches. No independent-sample test is
    applied. IFM can span batches within a specimen, so is not assigned here.
    """
    groups = {}
    for label, folder in (("old", before), ("new", after)):
        parts = defaultdict(list)
        for row in _index(folder, "measurements.csv", SECTION).values():
            if cfg["primary"] and row["source"] != cfg["primary"]:
                continue
            if row["feature"].startswith("ifm:") or not row["value"]:
                continue
            n = int(row["denominator"])
            if n < cfg["min_cells"]:
                continue
            arm = (row["timepoint"] if cfg["mode"] == "paired" else
                   row["group"] if cfg["mode"] == "groups" else "All")
            key = (row["batch"] or "Unassigned", arm, row["scope"], row["feature"])
            value = float(row["value"]) * (100 if row["feature"].split(":")[0] in PERCENT else 1)
            parts[key, row["patient"]].append((value, n))
        pooled = defaultdict(list)
        for (key, _), values in parts.items():
            pooled[key].append(_aggregate(values, cfg["repeat"] == "weighted"))
        for key, values in pooled.items():
            row = groups.setdefault(key, dict(zip(("batch", "arm", "scope", "feature"), key)))
            row["units"] = "percent" if _unit(row["feature"]) == "percentage points" else "original"
            row["delta_units"] = _unit(row["feature"])
            row[label + "_patients"] = len(values)
            row[label + "_mean"] = mean(v for v, _ in values)
            row[label + "_cells"] = sum(n for _, n in values)
    rows = []
    for k, r in sorted(groups.items()):
        for prefix in ("old_", "new_"):
            r.setdefault(prefix + "patients", 0)
            r.setdefault(prefix + "cells", 0)
            r.setdefault(prefix + "mean", None)
        a, b = r["old_mean"], r["new_mean"]
        r["delta"] = b-a if a is not None and b is not None else None
        rows.append(r)
    return rows


def _model_checks(before, after, cfg):
    """Audit the actual reused fit, independent of ZIP compression and timestamps."""
    import numpy as np
    rows = []
    for key, name in (("ifm", "reference.json"), ("lda", "fitted.npz")):
        if not cfg.get(key):
            continue
        a, b = (folder / "model" / name for folder in (before, after))
        if not a.is_file() or not b.is_file():
            raise ValueError("The original and updated reports must both contain the frozen model.")
        if key == "ifm":
            def reference(path):
                obj = json.loads(path.read_bytes())
                return (obj["format"], obj["region_method"],
                        {k: (v["terms"], v["cutoffs"]) for k, v in obj["models"].items()})
            same = reference(a) == reference(b)
        else:
            with np.load(a, allow_pickle=False) as old, np.load(b, allow_pickle=False) as new:
                same = all(np.array_equal(old[k], new[k]) for k in
                           ("components", "exp_component", "doc_prior", "word_prior"))
        if not same:
            raise ValueError("Frozen model values changed. The prior report has been retained.")
        rows.append(dict(model=key.upper(), file=name, comparison="same fitted values",
                         previous_sha256=hashlib.sha256(a.read_bytes()).hexdigest(),
                         updated_sha256=hashlib.sha256(b.read_bytes()).hexdigest()))
    return rows


def audit(reports, req, previous, report, coded, recipe):
    from cohort import _meta, _write_csv
    from incremental import Update
    update = req["_update"]
    if not isinstance(update, Update) or previous is None or update.previous != req["previous"]:
        raise ValueError("Review the batch again before updating this cohort.")
    before = previous["coded"]
    sections = reports.ws.sections
    added = list(reports._coded([dict(_meta(sections[sid]), section=sections[sid].meta["section"])
                                 for sid in update.added]))
    touched = {r["patient"] for r in added}
    specimens = {tuple(r[k] for k in ("source", "patient", "sample", "timepoint")) for r in added}
    checks = _model_checks(before, coded, recipe)
    stable, pooled = _verify_sections(before, coded, specimens)
    patients = _patients(before, coded, touched)
    results = _results(before, coded)
    batches = _batches(before, coded, recipe)
    initial = {sections[s].meta["patient"] for s in update.baseline}
    total = {s.meta["patient"] for s in sections.values()}
    prior_patients = {r["patient"] for r in patients if r["old_value"] is not None}
    current_patients = {r["patient"] for r in patients if r["new_value"] is not None}
    summary = dict(previous=update.previous, old_patients=len(initial), patients=len(total),
                   old_sections=len(update.baseline), sections=len(sections), added_sections=len(added),
                   new_patients=update.new_patients, new_samples=update.new_samples,
                   repeat_patients=update.overlap_patients, repeat_samples=update.overlap_samples,
                   skipped_sections=update.skipped, mapped_markers=len(update.aliases),
                   gates=update.gates, frozen_models=", ".join(update.frozen),
                   previously_eligible=len(prior_patients), now_eligible=len(current_patients),
                   stable_patients=len(prior_patients-touched), verified_measurements=stable,
                   repooled_ifm=pooled, changed_results=sum(r["status"] != "unchanged" for r in results),
                   total_results=len(results))
    for (name, _), rows in zip(TABLES, ([summary], results, patients, batches, checks), strict=True):
        _write_csv(coded / name, rows)
    report["changes"].insert(0, f"Added {len(added)} sections and {update.new_patients} new patients. "
                            f"Verified {stable} previous measurements. See update_summary.csv and update_results.csv.")
    if pooled:
        report["warnings"].append(f"Adding sections to existing specimens changed {pooled} pooled IFM measurements.")
    if update.overlap_patients:
        report["warnings"].append("Repeat patients contribute updated observations, not additional independent patients.")
    if previous["entry"].get("added"):
        report["warnings"].append("Previously added analysis pages retain their original inputs. Refresh them separately to include new sections.")
    report["methods"].append("Batch means combine eligible sections within each patient and batch first. "
                             "Batch rows describe available visits before pairing. Patients can appear in several batches. "
                             "Specimen-level IFM is excluded from batch summaries.")
    focus = report.get("regional", {}).get("focus")
    selected = [r for r in results if r["set"] == report["primary"]]
    if not focus and selected:
        focus = next((r["feature"] for r in selected if r["feature"] == "gate:CD8ap"), selected[0]["feature"])
    ordered = sorted(selected, key=lambda r: (r["feature"] != focus, r["status"] == "unchanged",
                                              r["scope"] != "Whole", r["feature"], r["scope"]))
    batch_focus = [r for r in batches if r["feature"] == focus and r["scope"] == "Whole"]
    if not batch_focus and batches:
        batch_focus = [r for r in batches if r["feature"] == batches[0]["feature"]
                       and r["scope"] == batches[0]["scope"]]
    report["update"] = dict(summary=summary, results=ordered[:9], batches=batch_focus[:7],
                            batch_count=len(batch_focus), primary_count=len(selected))


def pages(report):
    from cohort_pdf import _Page, _TEAL, _MUTED, _num, _q, _scope
    update = report["update"]
    s = update["summary"]
    page = _Page("Cohort update", "What changed in this cohort?",
                 "The earlier report is preserved. Patient counts below cover all loaded visits, before filtering and pairing.")
    page.table(152, ["Study", "Previous", "Added", "Current"], [205, 109, 109, 109], [
        ("Patients", s["old_patients"], s["new_patients"], s["patients"]),
        ("Sections", s["old_sections"], s["added_sections"], s["sections"]),
        ("Eligible patients¹", s["previously_eligible"], "—", s["now_eligible"])])
    page.text(40, 264, "¹ At least one reported estimate in the selected analysis sets.", 8, _MUTED)
    page.text(40, 298, "Compatibility and reproducibility", 13, bold=True)
    page.paragraph(318, f'{s["repeat_patients"]} returning patients and {s["repeat_samples"]} repeated specimens. '
                   f'{s["skipped_sections"]} duplicate sections skipped. {s["mapped_markers"]} marker names aligned. '
                   f'{s["gates"]} gate definitions reused. Frozen models include {s["frozen_models"] or "none"}.')
    page.paragraph(372, f'{s["verified_measurements"]:,} existing measurements matched. '
                   f'{s["stable_patients"]} eligible patients with no additional sections retained their values. '
                   f'{s["repooled_ifm"]} pooled IFM measurements changed after adding sections.')
    batch = update["batches"]
    if batch:
        feature = batch[0]["feature"].partition(":")[-1]
        units = " (%)" if batch[0]["units"] == "percent" else ""
        page.text(40, 430, f'Acquisition batches  /  {feature}{units}  /  {_scope(batch[0]["scope"])}', 12, _TEAL, True, width=532)
        bottom = page.table(447, ["Batch", "Arm", "Prior n", "Now n", "Prior mean", "Now mean"],
                            [114, 90, 68, 68, 96, 96],
                            [(r["batch"], r["arm"], r["old_patients"], r["new_patients"],
                              _num(r["old_mean"]), _num(r["new_mean"])) for r in batch], dy=22)
        page.paragraph(bottom+23, f'Showing {len(batch)} of {update["batch_count"]} rows for this feature. '
                       'These patient means are descriptive. A patient may appear in more than one batch. '
                       'See update_batches.csv for all features and regions.', size=9)
    else:
        page.paragraph(450, "No section-level features were eligible for a batch comparison.")
    yield page
    descriptive = report["mode"] == "descriptive"
    header = "mean" if descriptive else "effect"
    page = _Page("Cohort update", "Estimates before and after",
                 "Rows show the regional focus first, then changed results in the primary analysis. "
                 "Differences in positivity and spatial topic fractions are in percentage points.")
    def number(v, row):
        if v is None or v == "":
            return "–"
        return _num(float(v), percentage=row["mean_units"] == "percent")
    def confidence(row, prefix):
        low, high = (row[prefix+k] for k in ("low", "high"))
        return "–" if not low or not high else f'{number(low, row)} to {number(high, row)}'
    def count(r, prefix):
        if r[prefix+"na"] is None:
            return "–"
        return str(r[prefix+"na"]) if descriptive or report["mode"] == "paired" else f'{r[prefix+"na"]}/{r[prefix+"nb"]}'
    rows = update["results"]
    for i, r in enumerate(rows):
        y = 165+i*54
        if i % 2 == 0:
            page.box(40, y-15, 532, 51)
        page.text(48, y, r["feature"].partition(":")[-1] + "  /  " + _scope(r["scope"]), 10, bold=True, width=272)
        for prefix, x in (("old_", 48), ("new_", 310)):
            value = number(r[prefix+("a" if descriptive else "effect")], r)
            text = ("Prior" if prefix == "old_" else "Now") + f'   n = {count(r, prefix)}   {header} {value}'
            page.text(x, y+16, text, 9, width=254)
            if not descriptive:
                q = r[prefix+"q"]
                page.text(x, y+29, f'95% CI {confidence(r, prefix)}   q {_q(float(q) if q else None)}', 8, _MUTED, width=250)
        page.text(564, y, r["status"].capitalize(), 9, _TEAL, True, "right")
    page.paragraph(672, f'{s["changed_results"]} of {s["total_results"]} results changed across all analysis sets. '
                   f'Showing {len(rows)} of {update["primary_count"]} primary results. '
                   'See update_results.csv for all patient counts, estimates, intervals, p and q values.', size=9)
    yield page
