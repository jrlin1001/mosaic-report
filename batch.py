"""Command-line spatial calculations shared with the Mosaic-analyze application.

python batch.py manifest.csv settings.json output_dir
Requires NumPy, pandas, SciPy and scikit-learn. Use --model fitted.npz for
apply-only batches. The Python LDA implementation is not MATLAB fitlda.
"""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
import sklearn
from sklearn.decomposition import LatentDirichletAllocation

MANIFEST = "dataset slideName section path x y um_per_unit role".split()
KEY = MANIFEST[:3]
OFFSETS = {"o00": (0, 0), "o10": (1, 0), "o01": (0, 1), "o11": (1, 1)}
OUTPUTS = ["Region", "TDist", "ClusterID"] + [
    pre + off for pre in ("frame_", "topics_") for off in OFFSETS
] + ["final_topics", "topics", "vote_count", "tied"]
SETTINGS = "area_gate k cutoff border_um cluster_gate link_um size_cutoff features window_um n_topics seed".split()


def validate_settings(s):
    if not isinstance(s, dict) or set(s) != set(SETTINGS):
        raise ValueError("Expected settings: " + ", ".join(SETTINGS))
    if not isinstance(s["features"], list) or not s["features"]:
        raise ValueError("Supply an ordered feature list.")
    for name in [s["area_gate"], s["cluster_gate"], *s["features"]]:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Column names must be nonempty strings.")
    if len(set(s["features"])) != len(s["features"]):
        raise ValueError("Duplicate LDA feature.")
    for key in ("k", "n_topics", "size_cutoff", "seed"):
        if type(s[key]) is not int or s[key] < int(key in ("k", "n_topics")):
            raise ValueError(f"Invalid integer for {key}.")
    if s["seed"] >= 2**32:
        raise ValueError("Seed must fit in an unsigned 32-bit integer.")
    for key in ("cutoff", "border_um", "link_um", "window_um"):
        val = s[key]
        if type(val) not in (float, int) or not np.isfinite(val) or val < 0:
            raise ValueError(f"Invalid {key}.")
    if s["cutoff"] > 1 or min(s["link_um"], s["window_um"]) <= 0:
        raise ValueError("Require cutoff <= 1 and positive link and window sizes.")


def read_table(path):
    # Preserve source text including leading zeros, numeric precision and literal NA labels.
    sep = "\t" if path.suffix.lower() == ".tsv" else ","
    with path.open(encoding="utf-8-sig", newline="") as f:
        cols = next(csv.reader(f, delimiter=sep), [])
    if not cols or "" in cols or len(cols) != len(set(cols)):
        raise ValueError(f"{path}: missing or duplicate headers.")
    table = pd.read_csv(path, sep=sep, encoding="utf-8-sig", dtype=str, na_filter=False)
    if table.empty:
        raise ValueError(f"{path}: empty table.")
    return table


def prepare(path, meta, s):
    table = read_table(path)
    needed = {"CellID", meta["x"], meta["y"], s["area_gate"], s["cluster_gate"], *s["features"]}
    missing = needed.difference(table.columns)
    collision = set(OUTPUTS).intersection(table.columns)
    if missing or collision or meta["x"] == meta["y"]:
        raise ValueError(f"{path}: missing {sorted(missing)}, reserved {sorted(collision)}. Check X and Y.")
    for key in KEY:
        if key in table and not table[key].eq(meta[key]).all():
            raise ValueError(f"{path}: {key} conflicts with manifest.")
    ids = table.CellID.str.strip()
    if not ids.str.fullmatch(r"0*[1-9][0-9]*").all() or ids.str.lstrip("0").duplicated().any():
        raise ValueError(f"{path}: CellID must be a unique positive integer within a section.")
    if len(table) < s["k"]:
        raise ValueError(f"{path}: k exceeds the section cell count.")
    def numbers(col):
        raw = table[col].str.strip().replace({"true": "1", "false": "0", "True": "1", "False": "0"})
        vals = pd.to_numeric(raw, errors="coerce").to_numpy(dtype=float)
        if not np.isfinite(vals).all():
            raise ValueError(f"{path}: nonnumeric or missing {col}. Resolve missing calls before analysis.")
        return vals
    scale = float(meta["um_per_unit"])
    xy = np.column_stack([numbers(meta[c]) for c in ("x", "y")]) * scale
    if not np.isfinite(scale) or scale <= 0 or not np.isfinite(xy).all() or (xy < 0).any():
        raise ValueError(f"{path}: require a positive scale and finite nonnegative coordinates.")
    counts = np.column_stack([numbers(f) for f in s["features"]])
    if (counts < 0).any() or (counts != np.floor(counts)).any():
        raise ValueError(f"{path}: LDA features must be nonnegative counts or 0/1 calls.")
    return table, xy, numbers(s["area_gate"]) > 0, numbers(s["cluster_gate"]) > 0, counts


def areas(xy, positive, k, cutoff, border_um):
    """Self-inclusive kNN. For coincident centroids ensure the focal row is included."""
    tree = cKDTree(xy)
    if k < 1 or k > len(xy):
        raise ValueError("k must be between one and the section cell count.")
    # Bound the temporary distance and index matrices for large sections.
    core = np.zeros(len(xy), dtype=bool)
    chunk = max(1, 1_000_000 // k)
    for start in range(0, len(xy), chunk):
        end = min(len(xy), start + chunk)
        idx = tree.query(xy[start:end], k=k)[1].reshape(end - start, k)
        rows = np.arange(start, end)
        absent = ~(idx == rows[:, None]).any(axis=1)
        idx[absent, -1] = rows[absent]
        core[start:end] = positive[idx].mean(axis=1) > cutoff
    region = core.astype(int)
    dist = np.full(len(xy), -1.0)
    if core.any() and (~core).any():
        dist[~core] = cKDTree(xy[core]).query(xy[~core], k=1)[0]
        region[(dist > 0) & (dist < border_um)] = 2
    return region, dist


def clusters(xy, positive, link_um, size_cutoff):
    """Radius graph connected components. Label retained groups in source row order."""
    result = np.zeros(len(xy), dtype=int)
    pts = xy[positive]
    if len(pts):
        pairs = cKDTree(pts).query_pairs(link_um, output_type="ndarray")
        adj = coo_matrix((np.ones(len(pairs), dtype=np.int8), pairs.T), shape=(len(pts), len(pts)))
        _, labels = connected_components(adj, directed=False)
        keep = np.bincount(labels) > size_cutoff
        result[positive] = (keep.cumsum() * keep)[labels]
    return result


def grids(xy, counts, window_um):
    """One observation per occupied square per offset. Keep empty-count squares for audit."""
    for suffix, shift in OFFSETS.items():
        ij = np.floor((xy + np.asarray(shift) * (window_um / 2)) / window_um)
        if not np.isfinite(ij).all() or ij.min() < 0 or ij.max() >= np.iinfo(np.int64).max:
            raise ValueError("LDA requires nonnegative coordinates and a valid window size.")
        col, row = ij.astype(np.int64).T + 1
        width = int(col.max())
        if width * int(row.max()) > np.iinfo(np.int64).max:
            raise ValueError("Frame IDs exceed int64. Check coordinate scale.")
        frames, inv = np.unique(col + width * (row - 1), return_inverse=True)
        totals = np.zeros((len(frames), counts.shape[1]))
        np.add.at(totals, inv, counts)
        yield suffix, frames, inv, totals


def consensus(votes):
    """0 denotes no vote. Equal vote counts resolve to the lowest topic ID."""
    best = np.zeros(len(votes), int)
    count = np.zeros(len(votes), int)
    tied = np.zeros(len(votes), bool)
    for j in range(votes.shape[1]):
        candidate = votes[:, j]
        n = (votes == candidate[:, None]).sum(axis=1)
        valid = candidate > 0
        more = valid & (n > count)
        same = valid & (n == count) & (candidate != best)
        tied[same] = True
        tied[more] = False
        replace = more | (same & (candidate < best))
        best[replace] = candidate[replace]
        count[more] = n[more]
    return best, count, tied.astype(int)


def new_model(s):
    return LatentDirichletAllocation(n_components=s["n_topics"], learning_method="online",
                                    batch_size=2000, max_iter=3, random_state=s["seed"])


def save_model(model, settings, path):
    np.savez_compressed(path, components=model.components_, exp_component=model.exp_dirichlet_component_,
                        doc_prior=model.doc_topic_prior_, word_prior=model.topic_word_prior_,
                        settings=json.dumps(settings), sklearn_version=sklearn.__version__)


def load_model(path, settings):
    with np.load(path, allow_pickle=False) as z:
        old = json.loads(z["settings"].item())
        for key in ("features", "window_um", "n_topics"):
            if settings[key] != old[key]:
                raise ValueError(f"Model and application disagree on {key}.")
        model = new_model(old)
        model.components_ = z["components"]
        model.exp_dirichlet_component_ = z["exp_component"]
        model.doc_topic_prior_ = z["doc_prior"].item()
        model.topic_word_prior_ = z["word_prior"].item()
        model.n_features_in_ = len(old["features"])
        shape = (settings["n_topics"], model.n_features_in_)
        for array in (model.components_, model.exp_dirichlet_component_):
            if (array.shape != shape or array.dtype != np.float64 or not np.isfinite(array).all()
                    or np.any(array < 0) or np.any(array.sum(axis=1) <= 0)):
                raise ValueError("Invalid LDA model matrix.")
        for prior in (model.doc_topic_prior_, model.topic_word_prior_):
            if not np.isfinite(prior) or prior <= 0:
                raise ValueError("Invalid LDA prior.")
    return model


def predict_grids(model, blocks, meta, s, index):
    """Return one cell-aligned result, window audit tables and summary statistics."""
    table = pd.DataFrame(index=index)
    window_tables = []
    votes = []
    num_windows = skipped = 0
    for suffix, frames, inv, totals in blocks:
        used = totals.sum(axis=1) > 0
        topic = np.zeros(len(frames), int)
        if used.any():
            topic[used] = model.transform(totals[used]).argmax(axis=1) + 1
        table["frame_" + suffix] = frames[inv]
        table["topics_" + suffix] = pd.array(np.where(topic[inv], topic[inv], np.nan), dtype="Int64")
        votes.append(topic[inv])
        win = pd.DataFrame({**meta, "offset": suffix, "frame": frames, "cells": np.bincount(inv),
                            "topic": pd.array(np.where(used, topic, np.nan), dtype="Int64")})
        for j, name in enumerate(s["features"]):
            win["sum_" + name] = totals[:, j].astype(np.int64)
        window_tables.append(win)
        num_windows += len(frames)
        skipped += int((~used).sum())
    final, support, tied = consensus(np.column_stack(votes))
    table["final_topics"] = pd.array(np.where(final, final, np.nan), dtype="Int64")
    table["topics"] = table["final_topics"]
    table["vote_count"] = support
    table["tied"] = tied
    stats = {"windows": num_windows, "zero_windows": skipped, "unassigned": (final == 0).sum(),
             "tied": tied.sum(), **{f"topic_{i}": (final == i).sum() for i in range(1, s["n_topics"] + 1)}}
    return table, window_tables, stats


def run(manifest, settings, output_dir, model_path=None):
    """Validate all sections before fitting. Pass paths to the manifest and JSON settings."""
    manifest = Path(manifest)
    s = json.loads(Path(settings).read_text(encoding="utf-8-sig"))
    validate_settings(s)
    m = read_table(manifest)
    if not set(MANIFEST).issubset(m.columns) or m.duplicated(KEY).any() or m[MANIFEST].apply(lambda c: c.str.strip().eq("")).any().any():
        raise ValueError("Check manifest headers, empty fields and repeated dataset/slideName/section keys.")
    m = m[MANIFEST]
    if not m.role.isin(["train", "apply"]).all() or (model_path and not m.role.eq("apply").all()):
        raise ValueError("Use roles train or apply. With --model use only apply.")
    paths = [(manifest.parent / p).resolve() for p in m.path]
    if len(set(paths)) != len(paths):
        raise ValueError("Each manifest row must point to a different section file.")
    out = Path(output_dir)
    if out.exists() and any(out.iterdir()):
        raise ValueError("Use a new or empty output directory.")
    sections = []
    training = []
    for i, (meta, path) in enumerate(zip(m.to_dict("records"), paths), 1):
        table, xy, area, cluster, counts = prepare(path, meta, s)
        table["Region"], table["TDist"] = areas(xy, area, s["k"], s["cutoff"], s["border_um"])
        table["ClusterID"] = clusters(xy, cluster, s["link_um"], s["size_cutoff"])
        blocks = list(grids(xy, counts, s["window_um"]))
        if meta["role"] == "train":
            training.extend(a[a.sum(axis=1) > 0] for _, _, _, a in blocks)
        sections.append((dict(meta, output=f"{i:03d}.csv"), table, blocks))
    if model_path:
        model = load_model(model_path, s)
    else:
        if not any(len(a) for a in training):
            raise ValueError("Supply nonzero training windows or a saved model.")
        model = new_model(s).fit(np.vstack(training))
    out.mkdir(parents=True, exist_ok=True)
    save_model(model, s, out / "fitted.npz")
    weights = model.components_ / model.components_.sum(axis=1, keepdims=True)
    pd.DataFrame(weights.T, index=s["features"], columns=[f"topic_{i+1}" for i in range(len(weights))]).to_csv(
        out / "topic_weights.csv", index_label="feature")
    summaries = []
    window_tables = []
    for meta, table, blocks in sections:
        table_lda, window_frames, stats = predict_grids(model, blocks, meta, s, table.index)
        table = pd.concat([table, table_lda], axis=1)
        window_tables.extend(window_frames)
        raw = [c for c in table if c not in OUTPUTS]
        table[raw + OUTPUTS].to_csv(out / meta["output"], index=False)
        summaries.append({**meta, "cells": len(table), "area_cells": (table.Region == 1).sum(),
                          "border_cells": (table.Region == 2).sum(), "other_cells": (table.Region == 0).sum(),
                          "clusters": table.ClusterID.max(), "clustered_cells": (table.ClusterID > 0).sum(),
                          **stats})
    pd.concat(window_tables, ignore_index=True).to_csv(out / "windows.csv", index=False)
    result = pd.DataFrame(summaries)
    result.to_csv(out / "summary.csv", index=False)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest")
    parser.add_argument("settings")
    parser.add_argument("output_dir")
    parser.add_argument("--model", help="Reuse fitted.npz with an apply-only manifest.")
    args = parser.parse_args()
    try:
        print(run(args.manifest, args.settings, args.output_dir, args.model).to_string(index=False))
    except (OSError, ValueError) as err:
        parser.error(str(err))
