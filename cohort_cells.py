"""Make one set of cohort measurements from section-local cell tables.

Rows are *internal* and carry the identifiers needed to link sections. The
report exporter recodes these identifiers before writing any analytical files.
Only the fitted model, topic weights and reusable IFM thresholds leave this
module as files. The original Section objects remain untouched.
"""
import base64
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import BadZipFile

import numpy as np
import pandas as pd

import advanced
import batch
from cohort_import import check_name
import immunoscore
import spatial


def _norm(value):
    return re.sub(r'[ _-]', '', value.lower())


def _measurement(name, reserved):
    # Reserve identity, coordinate and metadata fields even if they are numeric.
    if (not isinstance(name, str) or not name.strip() or len(name) > 80
            or re.search(r'[\x00-\x1f|:@\\]', name) or name[0] in '=+-'
            or name in reserved or _norm(name) in {
                'cellid', 'id', 'group', 'batch', 'source', 'cohort', 'response',
                'timepoint', 'dataset', 'section', 'name', 'x', 'y', 'xt', 'yt',
                'xcentroid', 'ycentroid', 'topics', 'finaltopics', 'region', 'roi',
            } or re.search(r'patient|subject|slide|specimen|sample|identifier|birth|'
                           r'provider|clinical|address|email|medicalrecord|mrn', name, re.I)):
        raise ValueError("Select marker or gate columns only. Remove identifiers and coordinates.")
    return check_name(name)


def _columns(names, reserved):
    if not isinstance(names, list):
        raise ValueError("Use a list of measurement columns.")
    return list(dict.fromkeys(_measurement(n, reserved) for n in names))


def _prepare(sections, cfg, excluded):
    work = []
    for i, s in enumerate(sections, 1):
        m, df = dict(s.meta), s.df
        if m.get("demo"):
            m["patient"] = m["sample"] = f"Example-{i}"
            m["cohort"] = "Demo"
        if not str(m.get("patient") or "").strip():
            raise ValueError("Assign patient IDs to all sections in Data before reporting.")
        m["cohort"] = m.get("response") or m.get("cohort", "")
        m["source"] = m.get("source") or m.get("dataset") or "Imported"
        m["batch"] = m.get("batch") or ""
        m["sample"] = m.get("sample") or m["slideName"]
        m["timepoint"] = m.get("timepoint") or ""
        m["role"] = m.get("role") or "train"
        if cfg.get("union") is not None:
            cols=cfg["union"].get(m["id"],[])
            if cfg["roi"] in df:raise ValueError("Reserved ROI union field already exists.")
            if cols:
                df=df.copy(deep=False)
                df[cfg["roi"]]=df[cols].eq(1).any(axis=1).astype("uint8")
        m["id"] = str(i)
        if cfg.get("qc"):
            try:
                df = df.loc[immunoscore._binary(df, "QC_Pass")]
            except ValueError:
                excluded["Sections missing valid QC_Pass calls"] += 1
                continue
        if df.empty:
            excluded["Sections with no eligible cells"] += 1
            continue
        work.append(SimpleNamespace(meta=m, df=df, spatial_cols=getattr(s, "spatial_cols", set())))
    if not work:
        raise ValueError("No eligible sections. Review the QC filter or load cell tables.")
    return work


def _classify(work, markers, excluded, continuous=()):
    """Classify once across the batch so a constant section can't change units."""
    binary, all_columns = set(markers).difference(continuous), set()
    for s in work:
        all_columns.update(s.df.columns)
        s.usable = set()
        for marker in markers:
            try:
                if marker in s.df and s.df[marker].isna().any():
                    part=s.df.loc[s.df[marker].notna(),[marker]]
                    if part.empty:raise ValueError("No measured calls.")
                    excluded["Unmeasured cells omitted from individual marker denominators"] += len(s.df)-len(part)
                    v=spatial._numeric(part,marker)
                else:
                    v = spatial._numeric(s.df, marker)
            except ValueError:
                excluded["Unavailable or nonnumeric marker and section combinations"] += 1
                continue
            if not np.isin(v, [0, 1]).all():
                binary.discard(marker)
            s.usable.add(marker)
    labels = {}
    for m in markers:
        joint = re.fullmatch(r'.+p[_+]*[A-Z0-9].*p', m) or any(
            m[:i] in all_columns and m[i:] in all_columns
            for i in range(1, len(m)) if m[i - 1] == 'p' and m.endswith('p'))
        kind = ("double" if joint else "gate") if m in binary else "mean"
        labels[m] = f"{kind}:{m}"
    return labels


def _topics(work, cfg, model_dir, reserved, excluded, methods):
    names = _columns(cfg.get("lda_markers") or [], reserved)
    n_topics = spatial._positive({"n": cfg.get("topics", 16)}, "n", integer=True)
    width = spatial._positive({"w": cfg.get("window", 200)}, "w")
    if n_topics > 128:
        raise ValueError("Select at most 128 topics.")
    if not names:
        raise ValueError("Select ordered binary gate or count columns for LDA.")
    prefs = dict(features=names, n_topics=n_topics, window_um=width, seed=42)
    frozen = cfg.get("lda_model")
    with TemporaryDirectory() as tmp:
        opts = dict(prefs, methods=["lda"])
        if frozen:
            path = Path(tmp) / "input.npz"
            try:
                raw = frozen["data"] if isinstance(frozen, dict) else frozen
                path.write_bytes(base64.b64decode(raw, validate=True))
                batch.load_model(path, prefs)
            except (KeyError, TypeError, ValueError, BadZipFile, OSError, EOFError, AttributeError):
                raise ValueError("Invalid frozen LDA model. Match the gate order, window and topic count.") from None
            opts["model_path"] = path
        # Spatial's ordinary audit tables include source keys. Keep them temporary.
        try:
            computed = spatial.run_spatial([(s.meta, s.df) for s in work], opts, tmp)
        except ValueError:
            excluded["LDA unavailable. Check calibration, training role and nonzero gate counts"] += len(work)
            return {}
        for s in work:
            if s.meta["id"] in computed:
                s.topics = computed[s.meta["id"]]["final_topics"]
            else:
                excluded["Sections missing calibrated coordinates or valid LDA features"] += 1
        model_dir.mkdir(exist_ok=True, parents=True)
        for file in ("fitted.npz", "topic_weights.csv"):
            shutil.copyfile(Path(tmp) / file, model_dir / file)
        matrix = pd.read_csv(model_dir / "topic_weights.csv").iloc[:, 1:]
    mode = "frozen model" if frozen else "one model fitted to training sections only"
    methods.append(f"Spatial LDA used {mode}, {n_topics} topics, four offset {width:g} µm grids "
                   "and seed 42. Topic fractions use assigned cells only.")
    return dict(markers=names, matrix=matrix.to_numpy().tolist())


def _regions(s, roi, excluded):
    yield "Whole", s.df
    if roi:
        try:
            mask = spatial._numeric(s.df, roi)
            if (mask < 0).any():
                raise ValueError
        except ValueError:
            excluded["Sections without usable ROI labels, retained for whole tissue"] += 1
            return
        for scope, take in (("InsideROI", mask > 0), ("OutsideROI", mask == 0)):
            if take.any():
                yield scope, s.df.loc[take]
            else:
                excluded[f"Sections without cells in {scope}"] += 1


def _row(s, scope, frame, labels, weights, excluded):
    m = s.meta
    values, denominators, numerators = {}, {}, {}
    for col, feature in labels.items():
        if col not in s.usable:
            continue
        measured=frame[col].notna()
        if not measured.any():continue
        v = spatial._numeric(frame if measured.all() else frame.loc[measured,[col]], col)
        if not feature.startswith("mean:"):
            numerators[feature] = int(v.sum())
        mean = float(v.mean())
        if not np.isfinite(mean):
            raise ValueError("Marker means must be finite.")
        values[feature] = mean
        denominators[feature] = len(v)
    if hasattr(s, "topics"):
        counts = s.topics.loc[frame.index].value_counts()
        assigned = int(counts.sum())
        if assigned:
            for i in range(1, len(weights["matrix"][0]) + 1):
                feature = f"topic:Topic {i}"
                n = int(counts.get(i, 0))
                values[feature] = n / assigned
                numerators[feature], denominators[feature] = n, assigned
        if assigned < len(frame):
            excluded["Section regions with unassigned LDA cells"] += 1
    return dict(patient=m["patient"], slide=m["slideName"], sample=m["sample"], section=m["section"],
                source=m["source"], batch=m["batch"], group=m["cohort"], timepoint=m["timepoint"],
                demo=bool(m.get("demo")), scope=scope, n=len(frame), values=values,
                denominators=denominators, numerators=numerators)


# Export only familiar categories literally. Free-text values may contain IDs.
_KNOWN_CLASS = re.compile(
    r'(?:[ABT]|CD[0-9]{1,3}[A-Za-z]?[+-]?|(?:Group|Cluster|Class) ?\d{1,3}|'
    r'[0-9]{1,3}|T cells?|B cells?|NK cells?|Tumou?r|Immune|Stroma[l]?|Other|'
    r'Unassigned|Unknown|Macrophages?|Myeloid|Epithelial|Endothelial|Fibroblasts?)', re.I)


def _classes(work, col, methods):
    unique = sorted({v for s in work if col in s.df
                     for v in s.df[col].dropna().astype(str).str.strip().unique()})
    if len(unique) > 64:
        raise ValueError("Choose a categorical phenotype column with at most 64 distinct classes.")
    if all(_KNOWN_CLASS.fullmatch(v) for v in unique):
        return {v:v for v in unique}
    methods.append("Free-text phenotypes were replaced with class codes in sorted label order.")
    return {v:f"Class {i}" for i, v in enumerate(unique, 1)}


def _graph(row, s, frame, opts, classes, excluded):
    try:
        _, report = advanced.analyze([(s.meta, frame)], opts)
    except ValueError:
        excluded["Graphs missing valid phenotype calls, calibration or distinct coordinates"] += 1
        return
    tests = {}
    for t in report["interaction"]:
        if t["expected"] <= 0:
            continue
        feature = "graph:" + "|".join(classes[t[k]] for k in ("phenotype_a", "phenotype_b"))
        row["values"][feature] = t["observed"] / t["expected"]
        tests[feature] = dict(p=t["p_value"], q=t["q_value"], observed=t["observed"], expected=t["expected"])
    row["graph_tests"] = tests
    if not tests:
        excluded["Section regions without estimable graph enrichment"] += 1


_ALIASES = {
    "CD3": ["CD3ep", "CD3εp", "CD3p"], "CD8": ["CD8ap", "CD8αp", "CD8p"],
    "SMA": ["SMAp", "aSMAp", "αSMAp"], "CD45": ["CD45p"],
    "PD-L1": ["PD_L1p"], "CD4": ["CD4p"],
}


def _specimen(s):
    m = s.meta
    return m["source"], m["patient"], m["sample"], m["timepoint"]


def _usable_specimen(specimen, calls, opts):
    """An invalid section must not change a specimen's apparent fractions."""
    try:
        for s in specimen:
            for col in set(calls):
                immunoscore._binary(s.df, col)
            if opts["regions"] == "column" and opts.get("column") in s.spatial_cols:
                # A kNN area has an outside-only border, not the IFM margin.
                return False
            if opts["regions"] in ("column", "masks"):
                immunoscore._compartments(s.df, s.meta, opts)
            if opts["regions"] == "knn":
                immunoscore._binary(s.df, opts.get("tumor"))
                spatial._coordinates(s.df, s.meta)
    except (ValueError, KeyError):
        return False
    return True


def _immune(work, cfg, model_dir, reserved, excluded, methods):
    available = {col for s in work for col in s.df}
    def match(aliases):
        return next((n for a in aliases for n in sorted(available) if _norm(n) == _norm(a)), "")

    conf = dict(model="both", regions="column", method="median",
                column=match(["IFM_Region", "CT_IM", "Compartment", "Region"]),
                ct=1, im=2)
    conf.update(cfg.get("ifm_config") or {})
    mapping = {m:match(aliases) for m, aliases in _ALIASES.items()}
    mapping.update(conf.get("markers") or {})
    conf["markers"] = mapping
    if conf["regions"] == "column" and conf.get("column") == "Region":
        methods.append("IFM assumes the selected Region labels denote tumor center and invasive margin. "
                       "Verify the labels before interpreting scores.")
    models = immunoscore.models(conf)
    members = defaultdict(list)
    for s in work:
        members[_specimen(s)].append(s)
    if any(len({s.meta["cohort"] for s in cells}) > 1 for cells in members.values()):
        raise ValueError("Conflicting group labels for one IFM specimen.")
    reference = None
    for name, terms in models.items():
        calls = [m if name == "Custom" else mapping.get(m) for m, _ in terms]
        for call in filter(None, calls):
            _measurement(call, reserved)
        if not all(calls):
            excluded[f"{name} specimens missing required binary gates"] += len(members)
            continue
        opts = dict(conf, model="custom" if name == "Custom" else name)
        selected = []
        for specimen in members.values():
            if not _usable_specimen(specimen, calls, opts):
                excluded[f"{name} specimens missing gates or explicit CT/IM labels"] += 1
                continue
            for s in specimen:
                meta = dict(s.meta, dataset=s.meta["source"])
                selected.append(SimpleNamespace(meta=meta, df=s.df))
        if not selected:
            continue
        try:
            result, _ = immunoscore.analyze(selected, opts)
        except ValueError:
            if opts["method"] == "frozen":
                raise ValueError("Check the frozen IFM cutoffs, ordered gates and region definition.") from None
            excluded[f"{name} unavailable. Verify binary gates, compartments and reference specimens"] += len(selected)
            continue
        if reference is None:
            reference = dict(result["reference"], cohort="", models={})
        spec = result["reference"]["models"][name]
        n_ref = spec.get("n_reference")
        if n_ref is not None and (type(n_ref) is not int or n_ref < 1):
            raise ValueError("Invalid reference specimen count.")
        reference["models"][name] = spec
        by_specimen = defaultdict(list)
        for c in result["components"]:
            by_specimen[c["specimen"]].append({k:c[k] for k in
                ("marker","column","region","positive","denominator","fraction","cutoff","vote")})
        for score in result["scores"]:
            if score["score"] is None:
                excluded[f"{name} specimens without complete compartments"] += 1
                continue
            key = tuple(score[k] for k in ("dataset", "patient", "sample", "timepoint"))
            # Each specimen contributes its pooled score once even with multiple sections.
            row = members[key][0].whole
            feature = "ifm:" + name
            row["values"][feature] = score["score"]
            row["denominators"][feature] = score["CT"] + score["IM"]
            row.setdefault("ifm_components", {})[feature] = by_specimen[score["specimen"]]
    if reference is not None:
        model_dir.mkdir(exist_ok=True, parents=True)
        (model_dir / "reference.json").write_text(json.dumps(reference, allow_nan=False, indent=2), encoding="utf8")
        if conf["regions"] == "knn":
            methods.append(f"IFM uses a point-based margin estimate with k={conf.get('k',25)} "
                           f"and {conf.get('width',100)} µm on each side.")
        methods.append("IFM prototypes pool eligible cells by specimen. One point per fraction strictly "
                       f"above its {reference['method']} cutoff, 0–4 total. Research use only.")


def from_cells(sections, cfg, folder):
    """Compute all selected report modules without changing the live workspace."""
    if isinstance(sections, dict):
        sections = sections.values()
    model_dir = Path(folder) / "model"
    excluded, methods, warnings = Counter(), [], []
    work = _prepare(sections, cfg, excluded)
    reserved = {s.meta.get(k) for s in work for k in ("x", "y")}
    reserved.update(c for s in sections for c in getattr(s, "identity_columns", ()))
    markers = _columns(cfg.get("markers") or [], reserved)
    labels = _classify(work, markers, excluded, cfg.get("continuous", ()))
    if markers:
        methods.append("Binary calls use the fraction of positive cells. Continuous measurements use "
                       "the section mean. Joint gates count cells positive for both calls.")
    if cfg.get("qc"):
        methods.append("Only QC_Pass cells were included.")
    if cfg.get("roi"):
        methods.append("Inside ROI uses positive labels and outside uses zero. Whole tissue includes both.")
    demo = any(s.meta.get("demo") for s in work)
    if demo:
        warnings.append("Example copies are technical replicates. Use descriptive statistics only.")
    weights = _topics(work, cfg, model_dir, reserved, excluded, methods) if cfg.get("lda") else {}
    graph_basis = None
    if cfg.get("graph"):
        col = _measurement(cfg.get("phenotype") or "Phenotype", reserved)
        classes = _classes(work, col, methods)
        graph = dict(methods=["interaction"], phenotype=col, cutoff_um=cfg.get("distance", 20),
                     permutations=cfg.get("permutations", 99), seed=42)
        distance = spatial._positive(graph, "cutoff_um")
        # A new free-text class may reorder all Class N codes. Keep only a session fingerprint.
        graph_basis = hashlib.sha256(json.dumps([col, distance, classes], sort_keys=True).encode()).hexdigest()
        repeats = spatial._positive(graph, "permutations", integer=True)
        methods.append(f"Delaunay edges at most {distance:g} µm long were counted separately in each "
                       f"section and scope. Observed/expected ratios have null 1. Within-section "
                       f"tests use {repeats} label permutations, separate from group tests.")
    rows = []
    for s in work:
        for scope, frame in _regions(s, cfg.get("roi"), excluded):
            row = _row(s, scope, frame, labels, weights, excluded)
            rows.append(row)
            if scope == "Whole":
                s.whole = row
            if cfg.get("graph"):
                _graph(row, s, frame, graph, classes, excluded)
    if cfg.get("regional"):
        import regional
        rows.extend(regional.measure(work, sections, cfg, labels, weights, excluded))
    if cfg.get("ifm"):
        _immune(work, cfg, model_dir, reserved, excluded, methods)
    warnings.extend(f"{reason} ({n})." for reason, n in excluded.items())
    if not any(r["values"] for r in rows):
        raise ValueError("No usable measurements. Select markers and check the module inputs. " + " ".join(warnings))
    return dict(rows=rows, methods=methods, warnings=warnings, weights=weights, demo=demo, graph_basis=graph_basis,
                exclusions=[dict(reason=reason, count=n) for reason, n in excluded.items()])
