"""Optional SCIMAP / AnnData interchange for a Mosaic Report batch.

In a separate Python environment install anndata, then run
  python interchange.py to-h5ad batch cohort.h5ad --markers CD45 ECAD
  python interchange.py from-h5ad cohort.h5ad returned

The first command takes an extracted batch folder or manifest.csv. X contains
the specified raw measurements in order. Each section has a separate imageid.
X_centroid/Y_centroid and obsm["spatial"] use the source coordinates and units.
Consult obs["um_per_unit"] before comparing distances. UMAPs are not refitted.

The return command expects the Mosaic metadata in uns, imageid and CellID in
obs, and the original marker names in var_names. It writes the current X, so
keep an untransformed copy if SCIMAP changes intensities. Section filters, row
reordering and new per-cell obs annotations are supported. This exchanges
tables and their manifest. Keep the original archive for rules and reports.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


META = ("dataset", "slideName", "section", "patient", "sample", "timepoint",
        "cohort", "x", "y", "units", "role", "um_per_unit")
SYSTEM = {*META, "imageid", "X_centroid", "Y_centroid", "_index"}
# Stable AnnData key shared with files exported before the project rename.
SCHEMA = "mosaic_analyze"


def _read(path):
    return pd.read_csv(path, sep="\t" if path.suffix.lower() == ".tsv" else ",",
                       encoding="utf-8-sig", dtype=str, na_filter=False)


def _ids(df):
    ids = pd.to_numeric(df["CellID"].astype(str), errors="coerce")
    if not ((ids > 0) & (ids <= 4294967295) & (ids % 1 == 0)).all() or ids.duplicated().any():
        raise ValueError("Expected unique positive integer CellID values in each section.")
    return ids.astype("int64")


def _numeric(series):
    return pd.to_numeric(series.replace("", np.nan), errors="raise").astype("float64")


def _umap_pair(df):
    for a, b in (("UMAP1", "UMAP2"), ("UMAP_1", "UMAP_2"), ("UMAP_0", "UMAP_1"),
                 ("UMAP0", "UMAP1"), ("UMAP_X", "UMAP_Y")):
        if a in df and b in df:
            return [a, b]
    return []


def build_parts(source, markers):
    """Build AnnData constructor arguments separately so the desktop has no HDF5 dependency."""
    path = Path(source)
    if path.is_dir():
        path /= "manifest.csv"
    manifest = _read(path)
    if manifest.empty or not {"dataset", "slideName", "section", "path"}.issubset(manifest):
        raise ValueError("Use a Mosaic Report manifest with dataset, slideName, section and path.")
    if manifest.duplicated(list(META[:3])).any():
        raise ValueError("Duplicate dataset, slide and section in manifest.")
    if not markers or len(set(markers)) != len(markers) or "CellID" in markers:
        raise ValueError("Choose unique marker names excluding CellID.")
    metadata, aliases, observations, matrices, maps = {}, {}, [], [], []
    root = path.resolve().parent
    for i, row in enumerate(manifest.to_dict("records"), 1):
        file = (root / row["path"]).resolve()
        if not file.is_relative_to(root):
            raise ValueError("Cell tables must be inside the exported batch folder.")
        table = _read(file)
        if table.empty or not {"CellID", *markers}.issubset(table):
            raise ValueError(f"{file.name} requires CellID and all requested markers.")
        imageid = f"section-{i:03d}"
        meta = {key: row.get(key, "") for key in META}
        coords = [meta["x"], meta["y"]]
        if coords == ["", ""]:
            coords = next((pair for pair in (["X_centroid", "Y_centroid"], ["Xt", "Yt"])
                           if all(c in table for c in pair)), [])
            if coords:
                meta["x"], meta["y"] = coords
        if coords and (coords[0] == coords[1] or not all(c in table for c in coords)):
            raise ValueError(f"Check coordinates in {file.name}.")
        if set(coords).intersection(markers):
            raise ValueError("Coordinates cannot be expression markers.")
        metadata[imageid] = dict(meta=meta, columns=list(table))
        ids = _ids(table)
        obs = pd.DataFrame(index=table.index)
        obs["CellID"], obs["imageid"] = ids, imageid
        for key, value in meta.items():
            obs[key] = float(value) if key == "um_per_unit" and value else value
        for col in table:
            if col in markers or col == "CellID":
                continue
            key = col
            if col in SYSTEM or "/" in col or col.startswith("mosaic_input_"):
                key = aliases.setdefault(col, f"mosaic_input_{len(aliases)}")
            # Keep image identifiers and labels with leading zeros intact.
            values = table[col]
            if col not in SYSTEM and not values.str.match(r"^0\d+$").any():
                try:
                    values = _numeric(values)
                except (ValueError, TypeError):
                    pass
            obs[key] = values
        for canonical, original in zip(("X_centroid", "Y_centroid"), coords):
            obs[canonical] = _numeric(table[original])
            obs[aliases.get(original, original)] = obs[canonical]
        obs.index = pd.Index([f"{imageid}:{cid}" for cid in ids], dtype=object)
        observations.append(obs)
        matrices.append(np.column_stack([_numeric(table[name]) for name in markers]))
        pair = _umap_pair(table)
        maps.append(np.column_stack([_numeric(table[c]) for c in pair]) if pair else None)
    obs = pd.concat(observations)
    for col in obs:
        if not pd.api.types.is_numeric_dtype(obs[col]):
            values = [str(x) if not pd.isna(x) else None for x in obs[col]]
            obs[col] = pd.Categorical(values)
    obsm = {}
    if "X_centroid" in obs:
        obsm["spatial"] = obs[["X_centroid", "Y_centroid"]].to_numpy(float)
    if any(v is not None for v in maps):
        obsm["X_umap"] = np.vstack([v if v is not None else np.full((len(f), 2), np.nan)
                                    for v, f in zip(maps, observations)])
    schema = dict(version=1, sections=metadata, aliases=aliases, markers=markers, obs=list(obs))
    return dict(X=np.vstack(matrices), obs=obs, var=pd.DataFrame(index=pd.Index(markers, dtype=object)),
                obsm=obsm, uns={SCHEMA: json.dumps(schema)})


def restore(adata, destination):
    """Restore the observed sections of a Mosaic-origin H5AD without densifying the full cohort."""
    target = Path(destination)
    if target.exists() and any(target.iterdir()):
        raise ValueError("Choose a new or empty destination folder.")
    if SCHEMA not in adata.uns or not {"CellID", "imageid"}.issubset(adata.obs):
        raise ValueError("Expected a Mosaic-origin H5AD with CellID, imageid and mosaic_analyze metadata.")
    schema = json.loads(adata.uns[SCHEMA])
    obs = adata.obs
    if schema["version"] != 1 or obs.empty or not obs.imageid.isin(schema["sections"].keys()).all():
        raise ValueError("Invalid Mosaic schema or unknown section identifiers.")
    markers = schema["markers"]
    marker_index = adata.var_names.get_indexer(markers)
    if np.any(marker_index < 0):
        raise ValueError("The original marker set is incomplete.")
    extras = [name for name in obs if name not in schema["obs"]]
    manifest = []
    target.mkdir(exist_ok=True, parents=True)
    for imageid, spec in schema["sections"].items():
        indices = np.flatnonzero(obs.imageid == imageid)
        if not len(indices):
            continue
        subset = obs.iloc[indices]
        expression = adata.X[indices, :][:, marker_index]
        if hasattr(expression, "toarray"):
            expression = expression.toarray()
        values = dict(zip(markers, np.asarray(expression).T))
        values["CellID"] = _ids(subset).to_numpy()
        for name in spec["columns"]:
            if name not in values:
                key = schema["aliases"].get(name, name)
                if key not in obs:
                    raise ValueError(f"Missing original observation column: {name}")
                values[name] = subset[key].to_numpy()
        for name in extras:
            if name in values:
                raise ValueError(f"Rename the new annotation that conflicts with {name}.")
            values[name] = subset[name].to_numpy()
        if "X_umap" in adata.obsm and not _umap_pair(values):
            embedding = np.asarray(adata.obsm["X_umap"])[indices, :2]
            if np.isfinite(embedding).any() and "UMAP1" not in values and "UMAP2" not in values:
                values["UMAP1"], values["UMAP2"] = embedding.T
        filename = f"section-{len(manifest)+1:03d}.csv"
        result = pd.DataFrame(values)
        result[spec["columns"] + [c for c in result if c not in spec["columns"]]].to_csv(target / filename, index=False)
        manifest.append({**spec["meta"], "path": filename})
    pd.DataFrame(manifest).to_csv(target / "manifest.csv", index=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("to-h5ad", "from-h5ad"):
        sub = commands.add_parser(name)
        sub.add_argument("source", type=Path)
        sub.add_argument("destination", type=Path)
        if name == "to-h5ad":
            sub.add_argument("--markers", nargs="+", required=True)
    args = parser.parse_args(argv)
    try:
        import anndata
    except ImportError:
        parser.error("Install the optional dependency in a separate Python environment with python -m pip install anndata")
    try:
        if args.command == "to-h5ad":
            if args.destination.exists():
                raise ValueError("Choose a new .h5ad filename.")
            adata = anndata.AnnData(**build_parts(args.source, args.markers))
            adata.write_h5ad(args.destination, compression="gzip")
        else:
            restore(anndata.read_h5ad(args.source), args.destination)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
