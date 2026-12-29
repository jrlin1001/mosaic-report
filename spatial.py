"""Spatial operations on independent section tables with optional shared topic fitting."""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

import batch


DEFAULTS = dict(k=25, cutoff=0.5, border_um=100, save_dist=True, area_name="Region",
                link_um=50, size_cutoff=5, cluster_name="ClusterID",
                window_um=200, n_topics=16, seed=42, radius_um=20, neighbors_k=10)
LDA_KEYS = ("features", "window_um", "n_topics", "seed")
METHODS = ("area", "clusters", "neighbors", "lda")
LABELS = ("id", "dataset", "slideName", "section", "patient", "role", "um_per_unit")


def _numeric(data, column):
    if not column or column not in data:
        raise ValueError(f"Missing column: {column or '(none selected)'}.")
    raw = data[column]
    if not pd.api.types.is_numeric_dtype(raw):
        raw = raw.astype("string").str.strip().replace({"true": "1", "True": "1", "false": "0", "False": "0"})
    array = pd.to_numeric(raw, errors="coerce").to_numpy(dtype=float, na_value=np.nan)
    if not np.isfinite(array).all():
        raise ValueError(f"{column} has missing or nonnumeric values. Resolve these before analysis.")
    return array


def _positive(s, key, integer=False, allow_zero=False):
    val = s.get(key)
    if (isinstance(val, bool) or not isinstance(val, (int, float)) or not np.isfinite(val)
            or (integer and int(val) != val) or val < 0 or (not allow_zero and val == 0)):
        raise ValueError(f"Invalid {key}: {val}.")
    return int(val) if integer else val


def _coordinates(data, meta):
    if data.empty or not data.columns.is_unique:
        raise ValueError("Expected a nonempty table with unique column names.")
    x, y = meta.get("x"), meta.get("y")
    if not x or not y or x == y:
        raise ValueError("Choose separate X and Y coordinate columns.")
    scale = float(meta.get("um_per_unit") or 0)
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError("Provide a positive calibration in µm per coordinate unit.")
    xy = np.column_stack([_numeric(data, x), _numeric(data, y)]) * scale
    if not np.isfinite(xy).all():
        raise ValueError("Coordinate scale is out of range.")
    return xy


def _name(s, key):
    value = s[key]
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Provide an output column for {key}.")
    return value.strip()


def _area(data, xy, s, stats):
    name = _name(s, "area_name")
    k = _positive(s, "k", integer=True)
    border = _positive(s, "border_um", allow_zero=True)
    cutoff = _positive(s, "cutoff", allow_zero=True)
    if cutoff > 1:
        raise ValueError("Area cutoff must be between 0 and 1.")
    if s["save_dist"] and name == "TDist":
        raise ValueError("Choose an area column different from TDist.")
    positive = _numeric(data, s.get("area_gate")) > 0
    region, dist = batch.areas(xy, positive, k, cutoff, border)
    stats.update(area_gate=s["area_gate"], area_name=name, k=k, cutoff=cutoff, border_um=border,
                 area_cells=(region == 1).sum(), border_cells=(region == 2).sum(),
                 other_cells=(region == 0).sum())
    return {name: region, **({"TDist": dist} if s["save_dist"] else {})}


def _clusters(data, xy, s, stats):
    name = _name(s, "cluster_name")
    positive = _numeric(data, s.get("cluster_gate")) > 0
    link = _positive(s, "link_um")
    minimum = _positive(s, "size_cutoff", integer=True, allow_zero=True)
    labels = batch.clusters(xy, positive, link, minimum)
    retained = labels > 0
    options = dict(cluster_gate=s["cluster_gate"], cluster_name=name, link_um=link, size_cutoff=minimum)
    stats.update(**options, clusters=labels.max(), clustered_cells=retained.sum(),
                 gate_positive_cells=positive.sum())
    groups = pd.DataFrame({"ClusterID": labels[retained], "x": xy[retained, 0], "y": xy[retained, 1]})
    clusters = groups.groupby("ClusterID", as_index=False).agg(
        cells=("x", "size"), centroid_x_um=("x", "mean"), centroid_y_um=("y", "mean"),
        min_x_um=("x", "min"), min_y_um=("y", "min"), max_x_um=("x", "max"), max_y_um=("y", "max"))
    return {name: labels}, clusters.assign(**options)


def _nearest(xy, src, tgt):
    """Return the distance from each source to its closest *other* target."""
    values = np.full(len(xy), np.nan)
    rows, targets = np.flatnonzero(src), np.flatnonzero(tgt)
    if not len(rows) or not len(targets):
        return values
    tree = cKDTree(xy[targets])
    dist, idx = tree.query(xy[rows], k=[1, 2])
    values[rows] = np.where(targets[idx[:, 0]] == rows, dist[:, 1], dist[:, 0])
    values[~np.isfinite(values)] = np.nan
    return values


def _edges(xy, radius, k):
    """Stream row/neighbor links, excluding only the focal row even at zero distance."""
    n = len(xy)
    tree = cKDTree(xy)
    # Estimate chunk sizes without materializing dense neighbor lists.
    degree = tree.query_ball_point(xy, radius, return_length=True)
    step = max(1, 500_000 // max(k + 1, int(degree.max())))
    for start in range(0, n, step):
        end = min(n, start + step)
        rows = np.arange(start, end)
        adj = tree.query_ball_point(xy[start:end], radius, return_sorted=False)
        a = np.repeat(rows, degree[start:end])
        b = np.concatenate(adj)
        other = a != b
        yield "Radius", a[other], b[other]
        if k:
            idx = tree.query(xy[start:end], k=k + 1)[1]
            keep = idx != rows[:, None]
            # With coincident points the focal row can be absent from the first k+1 hits.
            keep[keep.all(axis=1), -1] = False
            yield "KNN", np.repeat(rows, k), idx[keep]


def _fraction(n, d):
    return np.divide(n, d, out=np.full(len(d), np.nan), where=d > 0)


def _neighbors(data, xy, s, stats, warn):
    n = len(data)
    radius = _positive(s, "radius_um")
    requested_k = _positive(s, "neighbors_k", integer=True)
    k = min(requested_k, n - 1)
    info = dict(radius_um=radius, neighbors_k=requested_k, effective_k=k)
    names = []
    labels = src = tgt = None
    values = {}
    if s.get("source") or s.get("target"):
        try:
            source = _numeric(data, s.get("source")) > 0
            target = _numeric(data, s.get("target")) > 0
        except ValueError as exc:
            warn("nearest", str(exc))
        else:
            src, tgt = source, target
            dist = _nearest(xy, src, tgt)
            values["NearestTarget_um"] = dist
            available = np.isfinite(dist)
            near = (dist <= radius).sum()
            info.update(source=s["source"], target=s["target"], source_cells=src.sum(),
                        target_cells=tgt.sum(), valid_distances=available.sum(), within_radius=near,
                        fraction_within=near / available.sum() if available.any() else np.nan,
                        median_distance_um=np.median(dist[available]) if available.any() else np.nan)
    phenotype = s.get("phenotype")
    if phenotype:
        if phenotype not in data:
            warn("composition", f"Missing phenotype column: {phenotype}.")
        else:
            raw = data[phenotype].astype("string").str.strip()
            codes, cats = pd.factorize(raw.mask(raw == ""), sort=True)
            if len(cats) > 256 or n * len(cats) > 25_000_000:
                warn("composition", "Too many labels for per-cell output. Group phenotypes first.")
            elif len(cats):
                names = cats.tolist()
                labels = codes
                info.update(phenotype=phenotype, unlabeled_cells=(codes < 0).sum())
            else:
                warn("composition", f"No labels in {phenotype}.")
    if tgt is None and labels is None and any(s.get(x) for x in ("source", "target", "phenotype")):
        raise ValueError("No usable source/target pair or phenotype column.")
    for prefix in ("Radius", "KNN"):
        values[prefix + "Count"] = np.zeros(n, np.int32)
        if tgt is not None:
            values[prefix + "TargetCount"] = np.zeros(n, np.int32)
    by_label = {prefix: np.zeros((n, len(names)), dtype=np.int32) for prefix in ("Radius", "KNN")}
    for prefix, a, b in _edges(xy, radius, k):
        np.add.at(values[prefix + "Count"], a, 1)
        if tgt is not None:
            np.add.at(values[prefix + "TargetCount"], a, tgt[b])
        if labels is not None:
            valid = labels[b] >= 0
            np.add.at(by_label[prefix], (a[valid], labels[b[valid]]), 1)
    composition = []
    for prefix, matrix in by_label.items():
        total = values[prefix + "Count"]
        if tgt is not None:
            values[prefix + "TargetFraction"] = _fraction(values[prefix + "TargetCount"], total)
        for j, name in enumerate(names):
            counts = matrix[:, j]
            values[prefix + "Count_" + name] = counts
            # Denominator includes unlabeled neighbors. A missing label never becomes a positive call.
            values[prefix + "Fraction_" + name] = _fraction(counts, total)
            composition.append(dict(phenotype=phenotype, label=name, neighborhood=prefix,
                                    radius_um=radius, neighbors_k=requested_k, effective_k=k,
                                    cells=(labels == j).sum(), neighbors=total.sum(), count=counts.sum(),
                                    fraction=counts.sum() / total.sum() if total.sum() else np.nan))
    stats.update(info)
    return values, info, composition


def _lda_blocks(data, xy, s):
    features = s.get("features")
    if (not isinstance(features, list) or not features
            or not all(isinstance(f, str) and f.strip() for f in features)
            or len(features) != len(set(features))):
        raise ValueError("Choose unique, ordered gate or count columns for LDA.")
    _positive(s, "n_topics", integer=True)
    if _positive(s, "seed", integer=True, allow_zero=True) >= 2**32:
        raise ValueError("LDA seed must be an unsigned 32-bit integer.")
    counts = np.column_stack([_numeric(data, f) for f in features])
    if (counts < 0).any() or (counts != np.floor(counts)).any():
        raise ValueError("Use nonnegative integer feature counts or binary gate calls for LDA.")
    return list(batch.grids(xy, counts, _positive(s, "window_um")))


def _fit(blocks, settings, model_path):
    if model_path is not None:
        if not isinstance(model_path, Path):
            raise ValueError("Select a previously fitted model.")
        return batch.load_model(model_path, settings)
    training = []
    for meta, _, grids in blocks:
        if meta["role"] == "train":
            training.extend(a[a.sum(axis=1) > 0] for _, _, _, a in grids)
    if not any(len(a) for a in training):
        raise ValueError("Select a training section with nonzero feature counts, or supply a fitted model.")
    return batch.new_model(settings).fit(np.vstack(training))


def run_spatial(sections, options, out_dir, progress=None):
    """Execute full-table analyses independently per section. Only LDA training pools windows.

    Return derived columns indexed like their inputs, keyed by section ID. Missing
    prerequisites skip just the affected method and section. The caller supplies a
    fresh run directory and controls how derived columns replace earlier results.
    """
    sections = list(sections)
    requested = options.get("methods", [])
    if not sections or not requested or not set(requested).issubset(METHODS):
        raise ValueError("Select sections and valid analysis methods.")
    ids = [meta["id"] for meta, _ in sections]
    if len(set(ids)) != len(ids):
        raise ValueError("Section IDs must be unique within a batch.")
    common = {**DEFAULTS, **options}
    overrides = options.get("overrides") or {}
    if any(set(o).intersection((*LDA_KEYS, "methods", "model_path")) for o in overrides.values()):
        raise ValueError("Use common methods, model, LDA features, topics, seed and window size.")
    methods = [name for name in METHODS if name in requested]
    total = len(ids) * len(methods) + (len(ids) + 1 if "lda" in methods else 0) + 1
    done = 0
    skipped, clusters, neighbors, compositions, lda, windows = [], [], [], [], [], []
    results, summaries = {}, {}
    out = Path(out_dir)

    def step(text):
        nonlocal done
        if progress:
            progress(done, total, text)
        done += 1

    def skip(key, method, reason):
        skipped.append({**key, "method": method, "reason": str(reason)})

    for meta, data in sections:
        sid = meta["id"]
        s = {**common, **overrides.get(sid, {})}
        key = {q: meta.get(q, "") for q in LABELS}
        if "lda" in methods and common.get("model_path") is not None:
            key["role"] = "apply"
        stats = summaries[sid] = {**key, "cells": len(data)}
        label = f"{key['dataset']} / {key['slideName']} / {key['section']}"
        results[sid] = pd.DataFrame(index=data.index)
        try:
            xy = _coordinates(data, meta)
        except ValueError as exc:
            for name in methods:
                step(f"Skipping {name} for {label}")
                skip(key, name, exc)
            continue
        columns = {}
        for name in methods:
            step(f"{name.upper() if name == 'lda' else name.title()} · {label}")
            try:
                if name == "area":
                    derived = _area(data, xy, s, stats)
                elif name == "clusters":
                    derived, groups = _clusters(data, xy, s, stats)
                    clusters.append(groups.assign(**key))
                elif name == "neighbors":
                    derived, info, composition = _neighbors(
                        data, xy, s, stats, lambda method, msg: skip(key, method, msg))
                    neighbors.append({**key, **info})
                    compositions.extend({**key, **row} for row in composition)
                else:
                    if key["role"] not in ("train", "apply"):
                        raise ValueError("Select a train or apply role for this section.")
                    lda.append((key, data.index, _lda_blocks(data, xy, s)))
                    continue
            except ValueError as exc:
                skip(key, name, exc)
                continue
            collision = set(columns).intersection(derived)
            if collision:
                raise ValueError(f"Overlapping derived column names: {sorted(collision)}.")
            columns.update(derived)
        results[sid] = pd.DataFrame(columns, index=data.index)

    if lda:
        cfg = {k: common[k] for k in LDA_KEYS}
        step("Loading the fitted LDA model" if common.get("model_path") else "Fitting one LDA model")
        try:
            model = _fit(lda, cfg, common.get("model_path"))
        except ValueError as exc:
            for key, _, _ in lda:
                skip(key, "lda", exc)
        else:
            for key, index, blocks in lda:
                sid = key["id"]
                step(f"Assigning topics · {key['slideName']} / {key['section']}")
                frame, audits, counts = batch.predict_grids(model, blocks, key, cfg, index)
                results[sid] = pd.concat([results[sid], frame], axis=1, verify_integrity=True)
                summaries[sid].update(**counts, window_um=cfg["window_um"], n_topics=cfg["n_topics"])
                windows.extend(audits)
            out.mkdir(exist_ok=True, parents=True)
            batch.save_model(model, cfg, out / "fitted.npz")
            weights = model.components_ / model.components_.sum(axis=1, keepdims=True)
            pd.DataFrame(weights.T, index=cfg["features"],
                         columns=[f"topic_{i + 1}" for i in range(len(weights))]).to_csv(
                             out / "topic_weights.csv", index_label="feature")
            pd.concat(windows, ignore_index=True).to_csv(out / "windows.csv", index=False)

    step("Saving section summaries")
    out.mkdir(exist_ok=True, parents=True)
    if skipped:
        pd.DataFrame(skipped).to_csv(out / "skipped.csv", index=False)
    results = {sid: df for sid, df in results.items() if len(df.columns)}
    if not results:
        reasons = list(dict.fromkeys(r["reason"] for r in skipped))
        raise ValueError("No section could be analyzed. " + " ".join(reasons[:4]))
    for sid, row in summaries.items():
        missing = sorted({r["method"] for r in skipped if r["id"] == sid})
        row["skipped"] = ", ".join(missing)
        row["status"] = "skipped" if sid not in results else ("partial" if missing else "done")
    pd.DataFrame(summaries.values()).to_csv(out / "summary.csv", index=False)
    if clusters:
        pd.concat(clusters, ignore_index=True).to_csv(out / "clusters.csv", index=False)
    if neighbors:
        pd.DataFrame(neighbors).to_csv(out / "neighbors.csv", index=False)
    if compositions:
        pd.DataFrame(compositions).to_csv(out / "composition.csv", index=False)
    if progress:
        progress(total, total, f"Analyzed {len(results)} of {len(ids)} sections")
    return results
