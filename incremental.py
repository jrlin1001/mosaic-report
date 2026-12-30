"""Review a new batch against a saved cohort and commit only a complete, verified report."""
import base64
from collections import defaultdict
from copy import copy, deepcopy
from dataclasses import dataclass
import json
import secrets
import shutil
from zipfile import BadZipFile

import batch
import cell_review
from cohort import _fingerprint, _meta
from cohort_cells import _ALIASES, _norm
import immunoscore
import mosaic_gates
import studio
import tables
from workspace import Workspace, gate_name, jsonbytes


@dataclass(frozen=True)
class Update:
    """Private working data. Send only counts and coded names to public exports."""
    previous: str
    added: tuple
    baseline: tuple
    new_patients: int
    new_samples: int
    overlap_patients: int
    overlap_samples: int
    skipped: int
    aliases: dict
    frozen: tuple
    gates: int
    warnings: tuple


def _baseline(ws, run):
    previous = ws.cohort.history.get(run) if ws.cohort else None
    if not previous or previous["recipe"]["kind"] != "cells" or not ws.sections:
        raise ValueError("Choose an existing cohort report generated from the loaded cell tables.")
    if any(s.meta.get("demo") for s in ws.sections.values()):
        raise ValueError("Technical copies cannot be updated as independent patients.")
    provenance = json.loads((previous["coded"] / "run.json").read_bytes())
    # Include sections outside the current contrast too. A stale exclusion or a
    # new visit can change pairing just as an edited gate can change a value.
    if (not set(previous["ids"]).issubset(ws.sections) or
            [_fingerprint(s) for s in ws.sections.values()] != provenance["inputs"]):
        raise ValueError("Inputs changed since this report. Select the latest matching run or rebuild the cohort first.")
    for key in previous["entry"].get("added", []):
        if key not in ws.attachments or not studio._fresh(ws, ws.attachments[key]["saved"]):
            raise ValueError("A previously added analysis is missing or stale. Update the report before appending.")
    return previous


def _freeze(previous, old, cfg, frozen):
    """Use the exact fitted model and specimen cutoffs, even for a prior median fit."""
    folder = previous["coded"] / "model"
    model = None
    if cfg["lda"]:
        try:
            path = folder / "fitted.npz"
            batch.load_model(path, dict(features=cfg["lda_markers"], n_topics=cfg["topics"], window_um=cfg["window"]))
            model = dict(name=path.name, data=base64.b64encode(path.read_bytes()).decode("ascii"))
        except (ValueError, OSError, KeyError, TypeError, BadZipFile, EOFError, AttributeError) as exc:
            raise ValueError("This run lacks a compatible spatial LDA model. Rebuild the starting report.") from exc
        frozen.append("Spatial LDA")
    if cfg["ifm"]:
        path = folder / "reference.json"
        if not path.is_file():
            raise ValueError("This run lacks IFM cutoffs. Rebuild the starting report with a valid reference.")
        ref = json.loads(path.read_bytes())
        included = set(previous["ids"])
        available = sorted({c for sec in old if sec.meta["id"] in included for c in sec.df})
        def match(aliases):
            return next((c for name in aliases for c in available if _norm(c) == _norm(name)), "")
        conf = dict(model="both", regions="column", ct="1", im="2",
                    column=match(["IFM_Region", "CT_IM", "Compartment", "Region"]))
        conf.update(cfg.get("ifm_config") or {})
        conf.update(method="frozen", reference=ref)
        # Bind the previous column choices before incoming aliases can affect
        # automatic marker discovery.
        mapping = {m: match(names) for m, names in _ALIASES.items()}
        mapping.update(conf.get("markers", {}))
        for parts in previous["immune"].values():
            for marker, column, _, _ in parts:
                mapping[marker] = column
        conf["markers"] = {k: v for k, v in mapping.items() if v} if conf["model"] != "custom" else {}
        models = immunoscore.models(conf)
        if set(models) != set(ref.get("models", {})):
            raise ValueError("This report has incomplete IFM references. Choose a run with all selected scores.")
        for name, terms in models.items():
            immunoscore._reference(conf, name, terms, [])
            frozen.append(name)
        cfg["ifm_config"] = conf
    return model


def _alias_key(name):
    return tables._normal(name).replace("α", "a").replace("ε", "e")


def _aliases(old, new, choices):
    """Match only unambiguous spelling variants. Other mappings require review."""
    targets = sorted(item["name"] for item in cell_review.review(old)["markers"])
    sources = sorted({item["name"] for item in cell_review.review(new)["markers"]} - set(targets))
    if not isinstance(choices, dict) or set(choices) - set(sources):
        raise ValueError("Choose an unmatched incoming marker to harmonize.")
    suggestions = []
    for name in sources:
        matches = [c for c in targets if _alias_key(name) == _alias_key(c)]
        target = choices.get(name, matches[0] if len(matches) == 1 else "")
        if target != "" and target not in targets:
            raise ValueError("Map incoming markers only to existing marker names.")
        suggestions.append(dict(source=name, target=target))
    return suggestions, targets


def _rename(sec, mapping):
    """Rename the staged copy and any linked gate outputs, leaving raw values intact."""
    names = {a:b for a, b in mapping.items() if a in sec.df}
    if not names:
        return
    for rule in sec.rules["gates"]:
        old = gate_name(rule)
        if "pair" in rule:
            rule["pair"] = [names.get(k, k) for k in rule["pair"]]
        else:
            rule["marker"] = names.get(rule["marker"], rule["marker"])
        result = gate_name(rule)
        if names.get(old, result) != result:
            raise ValueError("Map a gate and its raw marker together so their names agree.")
        if old != result:
            names[old] = result
    if len({names.get(k, k) for k in sec.df}) != len(sec.df.columns):
        raise ValueError("Two columns would share a marker name in one section. Check the mappings.")
    for field in ("approved", "locks"):
        sec.rules[field] = [names.get(k, k) for k in sec.rules.get(field, [])]
    sec.mosaic["gates"] = [names.get(k, k) for k in sec.mosaic["gates"]]
    sec.source = {names.get(k, k) for k in sec.source}
    sec.df = sec.df.rename(columns=names, copy=False)
    sec.logs.append("Update · " + ", ".join(f"{k} → {v}" for k, v in names.items()))


def _key(rule):
    return tuple(rule["pair"]) if "pair" in rule else mosaic_gates._boundary(rule)


def _shared_rules(old):
    """Never infer a shared cutoff by averaging slide-specific definitions."""
    definitions = defaultdict(dict)
    for s in old:
        for rule in s.rules["gates"]:
            definitions[gate_name(rule)][_key(rule)] = rule
    return ({k: next(iter(v.values())) for k, v in definitions.items() if len(v) == 1},
            [k for k, v in definitions.items() if len(v) > 1])


def _reuse(sec, shared):
    rules = {gate_name(rule): rule for rule in sec.rules["gates"]}
    reused = set()
    for name, rule in shared.items():
        markers = rule.get("pair") or [rule["marker"]]
        if name in rules and _key(rule) != _key(rules[name]):
            raise ValueError(f"The incoming {name} cutoff differs from the saved rule.")
        if all(c in sec.df for c in markers):
            if "pair" in rule and not all(c+"p" in sec.df or c+"p" in shared for c in markers):
                continue
            rules[name] = rule
            reused.add(name)
    if reused:
        spec = dict(sec.rules, gates=list(rules.values()))
        # Existing binary calls must agree with the saved definitions. The native
        # loader also checks missing values and locks before publishing any calls.
        result = mosaic_gates.apply_gates(sec, ("rules.json", jsonbytes(spec)))
        sec.mosaic["gates"] = result["gates"]
        sec.mosaic["warnings"] = list(dict.fromkeys(sec.mosaic["warnings"] + result["warnings"]))
        sec.logs.append(f"Update · {len(reused)} saved gates applied or verified")
    return reused


def _identity(s):
    row = _meta(s)
    return {**{k: row[k] for k in ("patient", "sample", "slide", "timepoint", "batch")},
            "section": s.meta["section"]}


def _frames(s):
    # Protect both the workspace key and the physical-source key used for coding.
    return {(s.meta[k], s.meta["slideName"], s.meta["section"])
            for k in ("dataset", "source") if s.meta.get(k)}


def _same(s, other):
    keys = ("patient", "sample", "group", "timepoint")
    return (all(_meta(s)[k] == _meta(other)[k] for k in keys)
            and all(s.meta[k] == other.meta[k] for k in ("x", "y", "um_per_unit", "units"))
            and set(s.df) == set(other.df)
            and s.df.sort_values("CellID", ignore_index=True).equals(
                other.df.loc[:, s.df.columns].sort_values("CellID", ignore_index=True)))


def _review(old, incoming, cfg, result):
    frames = {k: s for s in old for k in _frames(s)}
    prior = defaultdict(list)
    by_sample = defaultdict(set)
    groups = defaultdict(set)
    def track(sec):
        row = _meta(sec)
        patient, sample = row["patient"], row["sample"]
        by_sample[sample].add(patient)
        if row["group"]:
            groups[patient].add(row["group"])
    for s in old:
        prior[s.meta["patient"]].append(s)
        track(s)
    original = set(prior)
    specimens = {(s.meta["patient"], _meta(s)["sample"]) for s in old}
    added = []
    for i, s in enumerate(incoming, 1):
        row = _identity(s)
        patient, sample = row["patient"], row["sample"]
        match = {frames[k] for k in _frames(s) if k in frames}
        existing = list(prior.get(patient, ()))
        status = "existing patient" if patient in original else "new patient"
        if (patient, sample) in specimens:
            status = "existing specimen"
        problem = None
        if match:
            result["duplicates"] += 1
            if len(match) == 1 and _same(s, next(iter(match))):
                status = "duplicate"
                result["skipped"] += 1
            else:
                problem = "Slide and section already exist with different data or labels."
                existing.extend(x for x in match if x not in existing)
        elif cfg["mode"] == "groups" and groups[patient] and _meta(s)["group"] and _meta(s)["group"] not in groups[patient]:
            problem = "The same patient cannot belong to different independent groups."
        elif by_sample[sample] and patient not in by_sample[sample] and s.meta.get("sample"):
            problem = "A specimen code is assigned to a different patient. Check the patient and specimen codes."
            existing.extend(x for p in by_sample[sample] for x in prior.get(p, ()) if _meta(x)["sample"] == sample)
        if problem:
            status = "conflict"
            result["errors"].append(f"Section {i}. {problem}")
        elif status != "duplicate":
            added.append(s)
            track(s)
            frames.update({k: s for k in _frames(s)})
        result["rows"].append(dict(row, status=status, previous=[_identity(x) for x in existing]))
    patients = {s.meta["patient"] for s in added}
    samples = {(s.meta["patient"], _meta(s)["sample"]) for s in added}
    result.update(sections=len(added), patients=len(patients), new_patients=len(patients - original),
                  new_samples=len(samples - specimens), overlap_patients=len(patients & original),
                  overlap_samples=len(samples & specimens))
    if result["skipped"]:
        result["warnings"].append(f'Skipped {result["skipped"]} unchanged section' + ("." if result["skipped"] == 1 else "s."))
    if not added:
        result["errors"].append("No new sections to add.")
    if result["overlap_patients"]:
        result["warnings"].append("New sections for existing patients may change their pooled values. Each patient still contributes once per comparison arm.")
    return added


def _coverage(study, added, cfg, result):
    """Distinguish visits intentionally excluded from columns that need mapping."""
    def selected(s):
        m = _meta(s)
        def code(key):
            return study["maps"][key].get(m[key], "")
        if cfg["primary"] and not cfg["sensitivity"] and code("source") != cfg["primary"]:
            return False
        if cfg["timepoint"] and code("timepoint") != cfg["timepoint"]:
            return False
        label = "timepoint" if cfg["mode"] == "paired" else "group"
        return cfg["mode"] == "descriptive" or code(label) in (cfg["a"], cfg["b"])

    eligible = [s for s in added if selected(s)]
    errors, warnings = result["errors"], result["warnings"]
    if len(added) != len(eligible):
        n = len(added) - len(eligible)
        warnings.append(f"{n} incoming {'section falls' if n == 1 else 'sections fall'} outside the saved groups, visits or source. All sections stay in the project.")
    if not eligible:
        return
    if cfg["qc"]:
        n = len(eligible)
        eligible = [s for s in eligible if "QC_Pass" in s.df and s.df.QC_Pass.eq(1).any()]
        if not eligible:
            errors.append("No incoming sections pass the saved QC filter. Check QC_Pass or provide the QC sidecars.")
            return
        if len(eligible) < n:
            n -= len(eligible)
            warnings.append(f"{n} incoming {'section has' if n == 1 else 'sections have'} no QC-passing cells.")
    required = set(cfg["markers"])
    if cfg["lda"]:
        required.update(cfg["lda_markers"])
    if cfg["ifm"]:
        conf = cfg["ifm_config"]
        for terms in immunoscore.models(conf).values():
            required.update(m if conf["model"] == "custom" else conf["markers"][m] for m, _ in terms)
        if conf["regions"] == "column":
            required.add(conf["column"])
        elif conf["regions"] == "masks":
            required.update((conf["ct"], conf["im"]))
        else:
            required.add(conf["tumor"])
    if cfg["graph"]:
        required.add(cfg["phenotype"] or "Phenotype")
    if cfg["roi"] and cfg["roi"] != "Mosaic ROI union":
        cols = {code: name for name, code in study["rois"].items()}
        required.add(cols.get(cfg["roi"], cfg["roi"]))
    for rule in cfg.get("preparation", {}).get("gates", []):
        required.discard(rule["marker"] + "p")
        required.add(rule["marker"])
    missing = sorted(name for name in required if not any(name in s.df for s in eligible))
    if missing:
        errors.append("Missing saved inputs. Match marker names or check the files for " + ", ".join(missing) + ".")
    partial = sorted(name for name in required if name not in missing and not all(name in s.df for s in eligible))
    if partial:
        warnings.append("Incomplete coverage. Missing measurements are omitted for " + ", ".join(partial) + ".")
    if cfg["lda"] or cfg["graph"]:
        uncalibrated = sum(not s.meta["um_per_unit"] or not s.meta["x"] or not s.meta["y"] for s in eligible)
        if uncalibrated:
            messages = errors if uncalibrated == len(eligible) else warnings
            messages.append(f"{uncalibrated} incoming {'section lacks' if uncalibrated == 1 else 'sections lack'} calibrated coordinates for spatial measurements.")


class _Stage(Workspace):
    """Only progress is shared while parsing files and rendering the new run."""
    def __init__(self, parent):
        self.parent = parent
        super().__init__(parent.root)

    @property
    def progress(self):
        return self.parent.progress

    @progress.setter
    def progress(self, value):
        self.parent.progress = value


def _inspect(stage, added):
    # References to existing Sections are read-only during inspection and run.
    # Registries, history and downloads are published only on success.
    parent = stage.parent
    stage.sections = dict(parent.sections)
    stage.sections.update({s.meta["id"]: s for s in added})
    stage.check(stage.sections)
    stage.attachments = parent.attachments
    stage.reports = parent.reports
    stage.advanced = parent.advanced
    reports = stage.cohort = copy(parent.cohort)
    reports.ws = stage
    reports.history = reports.history.copy()
    reports.codes = reports.codes.copy()
    reports.area_codes = reports.area_codes.copy()
    reports.labels = deepcopy(reports.labels)
    return reports.inspect(dict(kind="cells"))


def _preview(ws, upload, req):
    # Invalidate earlier previews even if a subsequent mapping fails to parse.
    upload.update_plan = None
    previous = _baseline(ws, req["run"])
    cfg = deepcopy(previous["recipe"])
    old = list(ws.sections.values())
    stage = _Stage(ws)
    upload.load(stage, dict(req, replace=True, report=True))
    incoming = list(stage.sections.values())
    if len({bool(getattr(s, "simulation", False)) for s in old + incoming}) > 1:
        raise ValueError("Simulated and real cohorts cannot be combined.")
    frozen, warnings, errors = [], [], []
    model = _freeze(previous, old, cfg, frozen)
    markers, targets = _aliases(old, incoming, req.get("aliases", {}))
    mapping = {r["source"]: r["target"] for r in markers if r["target"]}
    shared, variable = _shared_rules(old)
    if variable:
        warnings.append("Section-specific cutoffs cannot be transferred automatically. Retain the supplied calls or provide gates for each new section.")
    if previous["entry"].get("added"):
        warnings.append("Previously added analyses are retained as snapshots of their original sections.")
    reused = set()
    for i, s in enumerate(incoming, 1):
        try:
            _rename(s, mapping)
            reused.update(_reuse(s, shared))
        except ValueError as exc:
            errors.append(f"Section {i}. {exc}")
    gated = len(reused) + len(cfg.get("preparation", {}).get("gates", []))
    result = dict(token=None, rows=[], markers=markers, targets=targets, warnings=warnings, errors=errors,
                  frozen=frozen, gates=gated, duplicates=0, skipped=0, regional=[], categories=[])
    added = _review(old, incoming, cfg, result)
    if errors:
        return result
    if cfg["lda"]:
        for sec in added:
            sec.meta["role"] = "apply"
    inspection = _inspect(stage, added)
    _coverage(stage.cohort.study, added, cfg, result)
    try:
        stage.cohort._options(cfg)
    except ValueError as exc:
        errors.append(str(exc))
    if cfg.get("regional"):
        areas = inspection["regional"]
        result["categories"] = areas["categories"]
        # Only expose new labels here. Reassigning a previously excluded region
        # on existing slides would change old measurements.
        result["regional"] = [item for item in areas["options"]
                              if item["sections"] and min(item["sections"]) > len(old)]
        mapped = {m["code"] for m in cfg["regional"]["mappings"] if not m.get("section")}
        if not any(o["code"] in mapped and max(o["sections"]) > len(old) for o in areas["options"]):
            warnings.append("No saved regional assignment covers the new sections. Match their labels below to include them in regional comparisons.")
    if errors:
        return result
    result["token"] = secrets.token_hex(16)
    audit = Update(previous=req["run"], added=tuple(s.meta["id"] for s in added), baseline=tuple(ws.sections),
                   new_patients=result["new_patients"], new_samples=result["new_samples"],
                   overlap_patients=result["overlap_patients"], overlap_samples=result["overlap_samples"],
                   skipped=result["skipped"], aliases=mapping, frozen=tuple(frozen), gates=gated,
                   warnings=tuple(warnings))
    upload.update_plan = dict(token=result["token"], audit=audit, cfg=cfg, added=added, model=model,
                              options={r["code"] for r in result["regional"]}, history=tuple(ws.cohort.history),
                              inspection=ws.cohort.study and ws.cohort.study["token"])
    return result


def _apply(ws, upload, plan, req):
    audit = plan["audit"]
    if (audit.overlap_patients or audit.overlap_samples) and req.get("confirm_repeats") is not True:
        raise ValueError("Confirm the repeated patient and specimen links before updating.")
    previous = _baseline(ws, audit.previous)
    if (tuple(ws.cohort.history) != plan["history"] or tuple(ws.sections) != audit.baseline or
            (ws.cohort.study and ws.cohort.study["token"]) != plan["inspection"]):
        raise ValueError("The cohort changed after review. Check the batch again.")
    cfg = deepcopy(plan["cfg"])
    new_regions = req.get("regions", {})
    if not isinstance(new_regions, dict) or not set(new_regions).issubset(plan["options"]):
        raise ValueError("Only newly added region labels can be mapped during an update.")
    for code, category in new_regions.items():
        if category:
            cfg["regional"]["mappings"].append(dict(code=code, category=category, section=""))
    stage = _Stage(ws)
    inspection = _inspect(stage, plan["added"])
    stage.root = ws.newdir()
    model = plan["model"]
    try:
        entry = stage.cohort.run(dict(token=inspection["token"], previous=audit.previous,
                                      settings=cfg, added=previous["entry"].get("added", []),
                                      layout=cfg.get("layout", []), _update=audit,
                                      lda_model=model["data"] if model else None))
        reply = dict(state=stage.state(active=audit.added[0]), study=inspection, entry=entry, model=model)
        jsonbytes(reply)
    except Exception:
        shutil.rmtree(stage.root, ignore_errors=True)
        raise
    # Commit together. Old downloads, model files and attachments remain valid.
    stage.cohort.ws = ws
    ws.sections, ws.cohort = stage.sections, stage.cohort
    ws.files.update(stage.files)
    upload.close()
    ws.mosaic_batch = None
    return reply


def dispatch(ws, req):
    action, token = req["action"], req.get("token")
    upload = getattr(ws, "mosaic_batch", None)
    plan = getattr(upload, "update_plan", None)
    if action == "update_cancel":
        if plan and token == plan["token"]:
            upload.update_plan = None
        return {}
    if action == "update_preview" and upload and token == upload.token:
        return _preview(ws, upload, req)
    if action == "update_apply" and plan and token == plan["token"]:
        return _apply(ws, upload, plan, req)
    raise ValueError("Choose the incoming batch and review the update again.")
