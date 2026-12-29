"""Pooled feature analysis and section-specific spatial graph statistics."""
import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from scipy.spatial import Delaunay, QhullError
from scipy.stats import false_discovery_control
from sklearn.decomposition import PCA
from sklearn.manifold import TSNE
from sklearn.neighbors import kneighbors_graph
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from spatial import _coordinates, _numeric, _positive


EMBED = ("pca", "tsne", "umap", "phenograph")
SPATIAL = ("delaunay", "interaction")


def _matrix(sections, config):
    names = config.get("features")
    if (not isinstance(names, list) or not names or not all(isinstance(c, str) and c for c in names)
            or len(set(names)) != len(names)):
        raise ValueError("Choose unique numeric features.")
    matrix = np.vstack([np.column_stack([_numeric(df, name) for name in names]) for _, df in sections])
    if min(matrix.shape) < 2:
        raise ValueError("Choose at least two cells and two features for joint analysis.")
    transform = config["transform"]
    if transform == "asinh":
        matrix = np.arcsinh(matrix)
    elif transform == "log1p":
        if matrix.min() <= -1:
            raise ValueError("log1p requires every value to exceed −1.")
        matrix = np.log1p(matrix)
    elif transform != "raw":
        raise ValueError("Choose raw, asinh or log1p.")
    if config["standardize"]:
        matrix = StandardScaler().fit_transform(matrix)
    if not np.any(np.ptp(matrix, axis=0)):
        raise ValueError("All selected features are constant.")
    return matrix


def _phenograph(x, k, resolution, seed):
    """PhenoGraph-style kNN union, Jaccard weights and Louvain communities.

    This uses the NetworkX optimizer, not the original PhenoGraph executable.
    https://github.com/dpeerlab/PhenoGraph
    """
    try:
        import networkx as nx
    except ImportError as exc:
        raise ValueError("Install networkx from requirements.txt to run Louvain clustering.") from exc
    adj = kneighbors_graph(x, k, mode="connectivity", include_self=False).tocsr()
    a, b = adj.maximum(adj.T).nonzero()
    keep = a < b
    a, b = a[keep], b[keep]
    weights = np.empty(len(a))
    # Compute only the intersections on candidate edges. Avoid a dense n x n product.
    step = max(1, 400_000 // k)
    for i in range(0, len(a), step):
        sl = slice(i, i + step)
        shared = np.asarray(adj[a[sl]].multiply(adj[b[sl]]).sum(axis=1)).ravel()
        weights[sl] = shared / (2 * k - shared)
    graph = csr_matrix((weights, (a, b)), shape=adj.shape)
    graph.eliminate_zeros()
    if not graph.nnz:
        raise ValueError("No shared neighbors. Increase k for graph clustering.")
    groups = nx.community.louvain_communities(
        nx.from_scipy_sparse_array(graph), weight="weight", resolution=resolution, seed=seed)
    labels = np.zeros(len(x), dtype=int)
    for cluster, ids in enumerate(sorted(groups, key=lambda g: (-len(g), min(g))), 1):
        labels[list(ids)] = cluster
    return labels


def _embed(method, matrix, cfg, generated, reports):
    n = len(matrix)
    seed = int(cfg["seed"])
    if method in ("phenograph", "umap"):
        k = _positive(cfg, "k", integer=True)
        if not 2 <= k < n:
            raise ValueError("k must be at least 2 and smaller than the pooled cell count.")
    if method == "pca":
        estimator = PCA(n_components=2, random_state=seed)
        points = estimator.fit_transform(matrix)
        variance = estimator.explained_variance_ratio_
        reports["pca"] = [
            dict(feature=name, PCA1=float(a), PCA2=float(b),
                 variance1=float(variance[0]), variance2=float(variance[1]))
            for name, (a, b) in zip(cfg["features"], estimator.components_.T)]
        prefix = "PCA"
    elif method == "tsne":
        perplexity = _positive(cfg, "perplexity")
        if perplexity >= n:
            raise ValueError("Perplexity must be smaller than the pooled cell count.")
        points = TSNE(n_components=2, perplexity=perplexity, learning_rate="auto",
                      init="pca", random_state=seed, n_jobs=1).fit_transform(matrix)
        prefix = "tSNE"
    elif method == "umap":
        try:
            from umap import UMAP
        except ImportError as exc:
            raise ValueError("Install umap-learn from requirements.txt to run UMAP.") from exc
        minimum = _positive(cfg, "min_dist", allow_zero=True)
        if minimum > 1:
            raise ValueError("Use a UMAP minimum distance between 0 and 1.")
        points = UMAP(n_neighbors=k, min_dist=minimum, random_state=seed, n_jobs=1,
                      init="random" if n < 5 else "spectral").fit_transform(matrix)
        prefix = "UMAP"
    else:
        generated["PhenoGraph"] = _phenograph(matrix, k, _positive(cfg, "resolution"), seed)
        return
    if not np.isfinite(points).all():
        raise ValueError(f"{prefix} returned non-finite coordinates. Check your input features.")
    generated[prefix + "1"], generated[prefix + "2"] = points.T


def _edges(xy, cutoff):
    """Undirected edges on the section triangulation. Include the cutoff itself."""
    if len(np.unique(xy, axis=0)) != len(xy):
        raise ValueError("Delaunay requires distinct cell centroids within each section.")
    if len(xy) <= 2 or np.linalg.matrix_rank(xy-xy[0]) < 2:
        # A one-dimensional Delaunay graph joins adjacent points.
        order = np.argsort(xy[:, np.argmax(np.ptp(xy, axis=0))])
        edges = np.column_stack([order[:-1], order[1:]])
    else:
        try:
            tri = Delaunay(xy)
        except QhullError as exc:
            raise ValueError("Could not triangulate these centroids. Check the coordinates.") from exc
        if tri.coplanar.size:
            raise ValueError("Triangulation dropped centroids. Check coordinate precision.")
        indptr, indices = tri.vertex_neighbor_vertices
        a = np.repeat(np.arange(len(xy)), np.diff(indptr))
        mask = a < indices
        edges = np.column_stack([a[mask], indices[mask]])
    lengths = np.linalg.norm(xy[edges[:, 0]] - xy[edges[:, 1]], axis=1)
    keep = lengths <= cutoff
    return edges[keep], lengths[keep]


def _test_pairs(frame, cfg, edges, info, rng, tick):
    """Fixed graph, labels permuted within section. BH covers all unordered pairs here."""
    name = cfg.get("phenotype")
    if not name or name not in frame:
        raise ValueError("Choose a phenotype column present in each section.")
    labels = frame[name].astype("string").str.strip()
    if labels.isna().any() or labels.eq("").any():
        raise ValueError("Resolve missing phenotype labels before permutation testing.")
    codes, names = pd.factorize(labels, sort=True)
    n, levels = len(codes), len(names)
    if levels > 256:
        raise ValueError("Use a categorical phenotype with at most 256 levels.")
    i, j = np.triu_indices(levels)
    a, b = edges.T
    def count(z):
        cells = np.bincount(z[a] * levels + z[b], minlength=levels * levels).reshape(levels, levels)
        return cells[i, j] + (i != j) * cells[j, i]
    sizes = np.bincount(codes).astype(float)
    expected = len(edges) * sizes[i] * (sizes[j] - (i == j)) * np.where(i == j, 1, 2) / max(n * (n-1), 1)
    observed = count(codes)
    delta = observed - expected
    repeats = _positive(cfg, "permutations", integer=True)
    extreme = np.zeros(len(i), dtype=np.int64)
    if len(edges):
        for r in range(repeats):
            if r % max(1, repeats // 20) == 0:
                tick(r / repeats, f"Permuting phenotypes · {r + 1} of {repeats}")
            extreme += np.abs(count(rng.permutation(codes)) - expected) >= np.abs(delta) - 1e-12
    else:
        extreme[:] = repeats
    p = (extreme + 1) / (repeats + 1)
    q = false_discovery_control(p, method="bh")
    return [{**info, "phenotype_a": str(names[i[t]]), "phenotype_b": str(names[j[t]]),
             "observed": int(observed[t]), "expected": float(expected[t]), "difference": float(delta[t]),
             "p_value": float(p[t]), "q_value": float(q[t]), "permutations": repeats} for t in range(len(i))]


def analyze(sections, options, progress=None):
    """Return cell-aligned derived columns and JSON-ready results, with section-local graphs."""
    sections = list(sections)
    config = dict(transform="raw", standardize=True, k=15, seed=42, perplexity=30,
                  min_dist=.1, resolution=1, cutoff_um=20)
    config.update(options)
    methods = set(config.get("methods") or [])
    if not sections or not methods or not methods.issubset(EMBED + SPATIAL):
        raise ValueError("Select sections and analysis methods.")
    seed = _positive(config, "seed", integer=True, allow_zero=True)
    if seed >= 2**32:
        raise ValueError("Seed must be an unsigned 32-bit integer.")
    if "interaction" in methods:
        _positive(config, "permutations", integer=True)
    derived = {m["id"]: pd.DataFrame(index=d.index) for m, d in sections}
    if len(derived) != len(sections) or any(d.empty for _, d in sections):
        raise ValueError("Provide distinct section IDs and at least one cell per section.")
    reports = {"settings": config, "pca": [], "delaunay": [], "interaction": []}
    embeddings = [k for k in EMBED if k in methods]
    spatial = bool(methods.intersection(SPATIAL))
    total = len(embeddings) + (len(sections) if spatial else 0)
    done = 0

    def tick(fraction, text):
        if progress:
            progress(done * 100 + int(100 * fraction), total * 100, text)

    if embeddings:
        values = _matrix(sections, config)
        generated = {}
        with threadpool_limits(limits=1):
            for method in embeddings:
                tick(0, f"Computing {method.upper()} on {len(values):,} pooled cells")
                _embed(method, values, config, generated, reports)
                done += 1
        offset = 0
        for meta, df in sections:
            columns = {k: v[offset:offset + len(df)] for k, v in generated.items()}
            derived[meta["id"]] = pd.DataFrame(columns, index=df.index)
            offset += len(df)

    if spatial:
        cutoff = _positive(config, "cutoff_um")
        rng = np.random.default_rng(seed)
        for meta, df in sections:
            info = {k: str(meta.get(k, "")) for k in ("id", "dataset", "slideName", "section", "patient")}
            tick(0, "Delaunay graph · " + info["slideName"])
            edges, lengths = _edges(_coordinates(df, meta), cutoff)
            degree = np.bincount(edges.ravel(), minlength=len(df))
            summed = np.bincount(edges.ravel(), weights=lengths.repeat(2), minlength=len(df))
            output = derived[meta["id"]]
            output["DelaunayDegree"] = degree
            output["DelaunayMean_um"] = np.divide(summed, degree, where=degree > 0,
                                                  out=np.full(len(df), np.nan))
            reports["delaunay"].append({**info, "cells": len(df), "edges": len(edges),
                "cutoff_um": cutoff, "mean_degree": float(degree.mean()),
                "mean_edge_um": float(lengths.mean()) if len(edges) else None,
                "isolated": int((degree == 0).sum())})
            if "interaction" in methods:
                reports["interaction"].extend(_test_pairs(df, config, edges, info, rng, tick))
            done += 1
    tick(0, "Analysis complete")
    return derived, reports
