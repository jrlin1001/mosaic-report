"""Join Mosaic Data 1.7 ROI and quality exports to a single physical section.

Return local column names and QC roles only. ROI labels and QC reasons may
contain private text. Never use them verbatim in a shared report.
"""
import re

import numpy as np
import pandas as pd

import tables


_CHECKS = ("QC_Area", "QC_DNA", "QC_Cycle", "QC_ROI")
_QC = {*_CHECKS, "QC_Pass", "QC_Status", "QC_Reason"}


def _aligned(df, file, kind):
    """Every official sidecar covers every cell, including excluded cells."""
    name, content = file
    rows = tables._grid(tables._rows(content, name))
    header = next(rows)
    fields = set(header) - {"CellID"}
    if "CellID" not in header or not fields:
        raise ValueError(f"{kind} export needs CellID and data columns.")
    if kind == "ROI":
        if any(not key.startswith("ROI_") or not key[4:].strip() for key in fields):
            raise ValueError("Use the Mosaic Data membership CSV with CellID and ROI_ columns.")
    elif not fields <= _QC or not fields.intersection({"QC_Pass", "QC_Status"}):
        raise ValueError("Use the Mosaic Data QC CSV with CellID and QC_Pass or QC_Status.")
    side = pd.DataFrame.from_records(rows, columns=header)
    ids = tables._ids(df["CellID"])
    side.index = tables._ids(side.pop("CellID"))
    if len(side) != len(df) or not ids.isin(side.index).all():
        raise ValueError(f"{kind} CellIDs do not match this section. Use the full export from the same slide.")
    return side.reindex(ids).set_axis(df.index)


def _as_flags(series, *, inactive=False):
    """An inactive check is blank down the whole column, never a passing 1."""
    if inactive and (series.isna() | series.eq("")).all():
        return pd.Series(np.nan, index=series.index)
    values = pd.to_numeric(series, errors="coerce")
    if not values.isin([0, 1]).all():
        raise ValueError("Each active QC or membership column needs a 0 or 1 for every cell.")
    return values.astype("uint8")


def _add(columns, key, values):
    if key in columns:
        old = columns[key]
        if not (old.eq(values).fillna(False) | (old.isna() & values.isna())).all():
            raise ValueError("Conflicting ROI or QC values. Check the section, coordinates and export versions.")
    columns[key] = values


def _geometry(df, meta, file, columns, warnings):
    name, data = file
    csv = name.lower().endswith(".csv")
    if len(data) > 20 * 1024 * 1024:
        raise ValueError("Use a Mosaic Data geometry file up to 20 MiB.")
    shapes = tables._csv_areas(data) if csv else tables._geo_areas(data)
    def axis(name):
        if meta.get(name):
            return meta[name]
        return next((k for key in (name+"centroid", "centroid"+name, name+"t", name)
                     for k in df if tables._normal(k) == key), None)
    xname, yname = axis("x"), axis("y")
    xy = xname in df and yname in df
    missing = np.zeros(len(df), dtype=bool)
    if xy:
        # The Mosaic Data mask frame uses pixel centers.
        off = 0.5 if meta.get("units", "px") == "px" else 0
        x = tables._numeric(df, xname) + off
        y = tables._numeric(df, yname) + off
        missing = np.isnan(x) | np.isnan(y)
    roles = {}
    for label, shape, role, parts in shapes:
        if role not in ("include", "exclude", "annotation"):
            raise ValueError("Unknown ROI QC role. Expected include, exclude or annotation.")
        label = str(label or f"ROI {len(roles)+1}").strip()
        if csv:  # Undo the geometry export's spreadsheet escaping before matching membership names.
            label = re.sub(r"^'(?='|\s*[=+@-])", "", label)
        key = "ROI_" + label
        if key in roles:
            raise ValueError("Use unique ROI names within a section.")
        roles[key] = role
        if not xy:
            if key not in columns:
                raise ValueError("ROI geometry requires source X/Y coordinates or matching membership columns.")
            continue
        mask = np.zeros(len(df), dtype=bool)
        for part in parts:
            mask |= tables._part(x, y, part, shape)
        _add(columns, key, pd.Series(mask.astype("uint8"), index=df.index))
    if not roles:
        raise ValueError("No area ROIs found. Points and lines cannot define membership.")
    if not xy:
        warnings.append("ROI roles matched by name to imported memberships. Centroids unavailable for verification.")
    elif missing.any():
        warnings.append("Cells with missing centroids have zero geometry membership, as in Mosaic Data.")
    return roles, missing


def _quality(side, columns):
    for key in side:
        column = side[key]
        if key == "QC_Status":
            if not column.isin(["Pass", "Review", "Fail"]).all():
                raise ValueError("QC_Status must be Pass, Review or Fail for every cell.")
        elif key == "QC_Reason":
            column = column.fillna("").astype(str)
        else:
            column = _as_flags(column, inactive=key in _CHECKS)
        _add(columns, key, column)


def apply_regions(section, membership=None, geometry=None, qc=None):
    """Apply optional (filename, bytes) sidecars atomically, retaining overlaps."""
    df, columns, warnings = section.df, {}, []
    for key in df:
        if key == "ROI" or key.startswith("ROI_"):
            if key in ("ROI", "ROI_ID") and not df[key].isin([0, 1]).all():
                # Existing categorical identifiers remain available to the ordinary ROI selector.
                continue
            columns[key] = _as_flags(df[key])
    existing = set(columns)
    if membership is not None:
        side = _aligned(df, membership, "ROI")
        for key in side:
            _add(columns, key, _as_flags(side[key]))
    roles = {}
    if geometry is not None:
        roles, missing = _geometry(df, section.meta, geometry, columns, warnings)
    regions = [dict(column=k, name=k[4:] if k.startswith("ROI_") else k, role=roles.get(k, "annotation"))
               for k in columns]
    _quality(df.loc[:, [key for key in df if key in _QC]], columns)
    if qc is not None:
        _quality(_aligned(df, qc, "QC"), columns)
    if "QC_Status" in columns:
        _add(columns, "QC_Pass", columns["QC_Status"].eq("Pass").astype("uint8"))
    if "QC_Pass" in columns:
        # ROI checks can be disabled at export time. Never overwrite an explicit result.
        for key in _CHECKS:
            if key in columns and (columns[key].eq(0) & columns["QC_Pass"].eq(1)).any():
                raise ValueError("QC_Pass contradicts an individual QC check.")
    elif any(k in columns for k in _CHECKS):
        warnings.append("QC checks have no pass flag or status. QC filtering is unavailable for this section.")
    elif any(role != "annotation" for role in roles.values()):
        # Inclusion is a union, exclusion takes precedence and absent centroids require review.
        rules = {role: [k for k, r in roles.items() if r == role] for role in ("include", "exclude")}
        mask = pd.DataFrame({k: columns[k] for k in roles}, index=df.index)
        if missing.any():
            mask = mask.astype(float)
            mask.loc[missing] = np.nan
        result = tables.qc(mask, {"roi": rules})
        _quality(result, columns)
        warnings.append("No QC export supplied. QC_Pass was calculated only from explicit ROI include/exclude roles.")
    if columns:
        # Prevent silently shadowing a similarly named source field or an existing gate.
        names = list(dict.fromkeys([*df, *columns]))
        protected = {key.casefold() for key in columns}
        if sum(key.casefold() in protected for key in names) != len(protected):
            raise ValueError("Ambiguous ROI or QC column names. Check case and duplicated labels.")
        if any(key in df and (key not in section.source or key not in existing | _QC)
               for key in columns):
            raise ValueError("An ROI or QC label overlaps another measurement.")
        updated = pd.concat([df.drop(columns=list(columns), errors="ignore"),
                             pd.DataFrame(columns, index=df.index)], axis=1)
        section.df = updated.reindex(columns=names)
        section.source.update(columns)
    return dict(roi=regions, qc="QC_Pass" in columns, warnings=warnings)
