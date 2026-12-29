"""Mosaic Data v1.7 cell tables, thresholds, QC and coordinate-only ROIs.

Call per physical section. All operations are non-mutating. Except for join_table,
computed results are separate DataFrames aligned to the input index.
"""
import csv
import io
import json
import math
import re
from pathlib import Path
from zipfile import BadZipFile

import numpy as np
import pandas as pd


def _normal(name):
    return re.sub(r"[\s_.-]", "", str(name)).lower()


def _text(raw):
    return raw.decode("utf-8-sig") if isinstance(raw, (bytes, bytearray)) else raw.lstrip("\ufeff")


def _rows(raw, filename):
    text = _text(raw)
    delimiter = "\t" if str(filename).lower().endswith(".tsv") or "\t" in text.partition("\n")[0] else ","
    try:
        for row in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True):
            if any(v.strip() for v in row):
                yield row
    except csv.Error as exc:
        raise ValueError(f"Invalid delimited table: {exc}") from exc


def _grid(rows):
    rows = iter(rows)
    names = [str(value).strip() if value is not None else "" for value in next(rows, [])]
    if not names or "" in names or len(set(names)) != len(names):
        raise ValueError("Use unique, nonempty column names.")
    yield names
    for i, row in enumerate(rows, 2):
        if len(row) != len(names):
            raise ValueError(f"Inconsistent column count at row {i}.")
        yield row


def _ids(values):
    numbers = pd.to_numeric(values, errors="coerce")
    if not (numbers.between(1, 4294967295) & numbers.mod(1).eq(0)).fillna(False).all():
        raise ValueError("Cell IDs must be integers from 1 through 4294967295.")
    ids = numbers.astype("int64")
    if ids.duplicated().any():
        raise ValueError("Duplicate cell ID. Load one measurement table per section.")
    return ids


def read_table(file_bytes, filename, id_column="CellID"):
    """Read a UTF-8 CSV/TSV, preserving metadata identifiers such as slideName 001."""
    rows = _grid(_rows(file_bytes, filename))
    names = next(rows)
    if not id_column or (id_column == "CellID" and id_column not in names):
        id_column = next((n for key in ("cellid", "objectnumber", "label", "objectid", "id")
                          for n in names if _normal(n) == key), None)
    if id_column not in names or (id_column != "CellID" and "CellID" in names):
        raise ValueError("Choose an unambiguous cell ID column.")
    df = pd.DataFrame.from_records(rows, columns=names)
    if df.empty:
        raise ValueError("The measurement table has no cells.")
    df["CellID"] = _ids(df[id_column])
    for name in names:
        if name == "CellID" or _normal(name) in {
                "dataset", "slidename", "patient", "patientid", "sample", "sampleid", "section", "core"}:
            continue
        values = df[name].str.strip()
        missing = values.str.lower().isin({"", "na", "nan", "n/a", "null"})
        try:
            # Parse to double directly to preserve equality at raw gate thresholds.
            numeric = values.mask(missing).astype(float)
        except (TypeError, ValueError):
            df[name] = df[name].mask(values.eq(""))
            continue
        if np.isinf(numeric).any():
            raise ValueError(f"Non-finite measurement in {name}. Use blank for missing values.")
        if not missing.any() and values.str.fullmatch(r"[+-]?\d+").all():
            numeric = pd.to_numeric(values, errors="raise")
        df[name] = numeric
    return df


def join_table(df, extra):
    """Left join one section by CellID, preserving input row order and columns."""
    left, right = _ids(df["CellID"]), _ids(extra["CellID"])
    shared = set(df).intersection(extra) - {"CellID"}
    for name in sorted(shared):
        if name not in {"slideName", "dataset", "section"}:
            raise ValueError(f"Existing column {name} is protected. Rename it before attaching.")
        if set(df[name].astype(str)) != set(extra[name].astype(str)) or df[name].nunique() != 1:
            raise ValueError(f"Conflicting {name}. Join one section at a time.")
    added = [c for c in extra if c != "CellID" and c not in shared]
    matched = int(left.isin(right).sum())
    subset = extra[added].set_axis(right).reindex(left).set_axis(df.index)
    merged = pd.concat([df, subset], axis=1)
    return merged, {"matched": matched, "missing": len(df) - matched,
                    "extra": len(extra) - matched, "columns": added}


def _numeric(df, name, binary=False):
    if not isinstance(name, str) or name not in df:
        raise ValueError(f"Missing column {name}.")
    values = df[name]
    if not pd.api.types.is_numeric_dtype(values):
        values = values.astype("string").str.strip().str.lower()
        values = values.mask(values.isin(["", "na", "nan", "n/a", "null"]))
        if binary:
            values = values.replace({"true": "1", "false": "0"})
    try:
        x = values.to_numpy(dtype=float, na_value=np.nan)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be numeric.") from exc
    if np.isinf(x).any() or (binary and (~np.isnan(x) & (x != 0) & (x != 1)).any()):
        raise ValueError(f"Invalid {'binary call' if binary else 'measurement'} in {name}.")
    return x


def _exp(cut):
    try:
        value = math.exp(cut)
    except OverflowError as exc:
        raise ValueError("Log cutoff is out of range.") from exc
    if value == 0 or not math.isfinite(value):
        raise ValueError("Log cutoff is out of range.")
    return value


def _pair_names(names, output):
    return [(output[:i], output[i+1:-1]) for i in range(1, len(output)-2)
            if output[i] == "p" and output[:i] in names and output[i+1:-1] in names
            and _normal(output[:i]) != _normal(output[i+1:-1])]


def apply_gates(df, spec):
    """Calculate v1 gates. Only cycif JSON thresholds are in log units."""
    if isinstance(spec, dict):
        if spec.get("version", 1) != 1:
            raise ValueError("Expected version 1 gate rules.")
        spec = spec.get("gates")
    if not isinstance(spec, list):
        raise ValueError("Provide a list of gates.")
    names, calls, pairs, order, used = set(df), {}, {}, [], set()
    for rule in spec:
        if not isinstance(rule, dict) or not isinstance(rule.get("replace", False), bool):
            raise ValueError("Invalid gate definition or replacement flag.")
        if "pair" in rule:
            markers = rule["pair"]
            if (set(rule) - {"pair", "replace"} or not isinstance(markers, list) or len(markers) != 2
                    or _normal(markers[0]) == _normal(markers[1])):
                raise ValueError("A pair needs two distinct markers and no cutoff.")
        else:
            markers = [rule.get("marker")]
            if set(rule) - {"marker", "threshold", "scale", "op", "replace"}:
                raise ValueError("Unknown gate setting.")
        for m in markers:
            if (not isinstance(m, str) or m not in names or _normal(m) in
                    {"cellid", "xcentroid", "ycentroid", "centroidx", "centroidy", "xt", "yt"}
                    or _pair_names(names, m + "p")):
                raise ValueError(f"Missing, reserved or ambiguous source marker {m}.")
        name = "".join(m + "p" for m in markers)
        if _normal(name) in used:
            raise ValueError(f"Duplicate gate for {name}.")
        used.add(_normal(name))
        order.append(name)
        conflicts = [c for c in df if _normal(c) == _normal(name)]
        if conflicts:
            if not rule.get("replace") or conflicts != [name]:
                raise ValueError(f"Existing {name} is protected. Use replace=true for an exact binary call.")
            _numeric(df, name, binary=True)
        if len(markers) == 2:
            if len(_pair_names(names, name)) != 1 or _normal(name[:-1]) in {_normal(c) for c in names}:
                raise ValueError(f"Ambiguous pair name {name}.")
            pairs[name] = markers
            continue
        scale = rule.get("scale", "raw")
        op = rule.get("op", ">" if scale == "cycif" else ">=")
        if (scale not in ("raw", "ln", "log10", "asinh", "cycif") or op not in (">", ">=")
                or (scale == "cycif" and op != ">")):
            raise ValueError("Invalid gate scale or operator. CyCIF requires strict >.")
        cut = rule.get("threshold")
        if type(cut) not in (float, int) or not math.isfinite(cut):
            raise ValueError("Enter a finite numeric threshold.")
        if scale == "cycif":
            cut = _exp(cut)
        values = _numeric(df, markers[0])
        calls[name] = np.where(np.isnan(values), np.nan, values > cut if op == ">" else values >= cut)
    for name, pair in pairs.items():
        inputs = [m + "p" for m in pair]
        a, b = (calls[k] if k in calls else _numeric(df, k, binary=True) for k in inputs)
        calls[name] = a * b  # Missing in either input remains missing, including 0 * NaN.
    return pd.DataFrame(calls, index=df.index, columns=order)


def _workbook(raw):
    from openpyxl import load_workbook
    try:
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    except (BadZipFile, KeyError, OSError) as exc:
        raise ValueError("Invalid XLSX workbook.") from exc
    try:
        if "Gating" not in book.sheetnames and len(book.sheetnames) != 1:
            raise ValueError("Use a Gating worksheet or a single-sheet workbook.")
        sheet = book["Gating"] if "Gating" in book.sheetnames else book.active
        for row in sheet.iter_rows():
            if any(c.data_type in ("f", "e") for c in row):
                raise ValueError("Paste values instead of formulas or spreadsheet errors.")
            if any(c.value is not None for c in row):
                yield [c.value for c in row]
    finally:
        book.close()


def gate_table(file_bytes, filename, units):
    """Read a wide slideName CSV, TSV or XLSX as a dictionary of v1 specs."""
    units = units.lower()
    if units not in ("raw", "ln", "cycif"):
        raise ValueError("Select raw, ln or cycif gate units.")
    source = _workbook(file_bytes) if Path(filename).suffix.lower() == ".xlsx" else _rows(file_bytes, filename)
    rows = _grid(source)
    header = next(rows)
    if header[0].lower() != "slidename" or len(header) < 2 or any(c.lower() == "slidename" for c in header[1:]):
        raise ValueError("Use slideName followed by marker columns.")
    result = {}
    for row in rows:
        slide = "" if row[0] is None else str(row[0]).strip()
        if not slide or slide in result:
            raise ValueError(f"Empty or duplicate slideName {slide}.")
        gates = []
        for marker, value in zip(header[1:], row[1:]):
            if value is None or str(value).strip().lower() in ("", "nan"):
                continue
            try:
                raw = float(value)
            except (ValueError, TypeError) as exc:
                raise ValueError(f"Invalid cutoff for {slide}, {marker}.") from exc
            if isinstance(value, bool) or not math.isfinite(raw) or (units == "raw" and raw <= 0):
                raise ValueError(f"Invalid {units} cutoff for {slide}, {marker}.")
            if units == "cycif":
                _exp(raw)
                gates.append(dict(marker=marker, threshold=raw, scale="cycif", op=">"))
            else:
                if units == "ln":
                    # Match Mosaic's inclusive equality when exp(log(x)) is one ULP off.
                    exp = _exp(raw)
                    decimal = float(format(exp, ".15g"))
                    raw = decimal if math.log(decimal) == raw else exp
                gates.append(dict(marker=marker, threshold=raw))
        result[slide] = dict(version=1, gates=gates, locks=[], approved=[])
    if not result:
        raise ValueError("No rows in the gate table.")
    return result


def _limits(kind, rule, values):
    """Mosaic per-section MAD suggestion unless both limits were supplied."""
    lo, hi = rule.get("lo"), rule.get("hi")
    if lo is not None or hi is not None:
        if lo is None or hi is None:
            raise ValueError(f"Enter both limits or neither for {kind}.")
        lo, hi = float(lo), float(hi)
        if not math.isfinite(lo) or not math.isfinite(hi) or lo > hi:
            raise ValueError(f"Use finite, ordered {kind} limits.")
        return lo, hi
    values = values[np.isfinite(values)]
    if not len(values):
        return (0, 1) if kind == "area" else (-1, 1)
    if kind == "area":
        values = np.log(values)
    center = 0 if kind == "cycle" else float(np.median(values))
    dev = np.abs(values - center)
    half = float(dev.max() if len(dev) < 20 else 3.5 * 1.4826 * np.median(dev)) or math.log(1.25)
    if kind == "area":
        return math.floor(math.exp(center - half)), math.ceil(math.exp(center + half))
    return math.floor((center - half) * 1e4) / 1e4, math.ceil((center + half) * 1e4) / 1e4


def qc(df, options):
    """Evaluate all cells. DNA limits are ln units and cycle ratios are median-centered.

    Example: {'area': {'column': 'Area'}, 'dna': {'column':'DNA_6', 'lo':7, 'hi':10},
              'cycle': {'reference':'DNA_6', 'targets':['DNA_7','DNA_8']},
              'roi': {'include':['ROI_Core'], 'exclude':['ROI_Artifact']}}.
    Omit a rule to disable it. Omit both limits for automatic limits.
    """
    if not isinstance(options, dict) or set(options) - {"area", "dna", "cycle", "roi"}:
        raise ValueError("Use area, dna, cycle and roi rule objects.")
    n = len(df)
    fail, review = np.zeros(n, bool), np.zeros(n, bool)
    reasons = np.full(n, "", dtype=object)
    limits, result = {}, {}

    def flag(mask, reason, unknown=False):
        if not mask.any():
            return
        failed[mask] = True
        (review if unknown else fail)[mask] = True
        reasons[mask] = np.where(reasons[mask] == "", reason, reasons[mask] + " · " + reason)

    def positive(name):
        x = _numeric(df, name)
        flag(np.isnan(x), f"{name} missing", True)
        flag(x == 0, f"{name} zero", True)
        flag(x < 0, f"{name} negative", True)
        return np.where(x > 0, x, np.nan)

    for kind, output in (("roi", "QC_ROI"), ("area", "QC_Area"), ("dna", "QC_DNA"), ("cycle", "QC_Cycle")):
        rule = options.get(kind)
        result[output] = np.nan
        if not rule or (isinstance(rule, dict) and rule.get("enabled") is False):
            continue
        if not isinstance(rule, dict):
            raise ValueError(f"Expected a {kind} rule object.")
        failed = np.zeros(n, bool)
        if kind == "roi":
            inc, exc = rule.get("include", []), rule.get("exclude", [])
            if not isinstance(inc, list) or not isinstance(exc, list):
                raise ValueError("ROI include and exclude must be column lists.")
            if not (inc or exc):
                continue
            included = np.full(n, not inc, bool)
            excluded, missing = np.zeros(n, bool), np.zeros(n, bool)
            for name in inc:
                vals = _numeric(df, name, binary=True)
                missing |= np.isnan(vals)
                included |= vals == 1
            for name in exc:
                vals = _numeric(df, name, binary=True)
                missing |= np.isnan(vals)
                excluded |= vals == 1
                flag(vals == 1, f"Excluded ROI: {name}")
            flag(missing, "Missing ROI membership or centroid", True)
            flag(~missing & ~included & ~excluded, "Outside included ROIs")
        else:
            if kind == "cycle":
                ref, targets = rule.get("reference"), rule.get("targets")
                if not isinstance(targets, list) or not targets or ref in targets:
                    raise ValueError("Choose one or more cycle targets distinct from the reference.")
                a = positive(ref)
                columns = {}
                for name in dict.fromkeys(targets):
                    b = positive(name)
                    with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
                        values = np.log(a / b)
                        values = np.where(np.isfinite(values), values, np.log(a) - np.log(b))
                    if np.isfinite(values).any():
                        values -= np.nanmedian(values)
                    columns[f"{ref}/{name}"] = values
            else:
                name = rule.get("column")
                x = positive(name)
                columns = {name: x if kind == "area" else np.log(x)}
            lo, hi = _limits(kind, rule, np.concatenate(list(columns.values())))
            limits[kind] = {"lo": lo, "hi": hi}
            for name, x in columns.items():
                flag(x < lo, name + " low")
                flag(x > hi, name + " high")
        result[output] = (~failed).astype(int)

    result["QC_Pass"] = (~(fail | review)).astype(int)
    result["QC_Status"] = np.select([fail, review], ["Fail", "Review"], default="Pass")
    result["QC_Reason"] = reasons
    out = pd.DataFrame(result, index=df.index, columns=[
        "QC_Area", "QC_DNA", "QC_Cycle", "QC_ROI", "QC_Pass", "QC_Status", "QC_Reason"])
    out.attrs["limits"] = limits
    return out


def _csv_areas(raw):
    rows = _grid(_rows(raw, "rois.csv"))
    header = [s.lower() for s in next(rows)]
    key = "roi_id" if "roi_id" in header else "id"
    if len(set(header)) != len(header) or not {key, "x", "y"}.issubset(header):
        raise ValueError("Geometry CSV needs roi_id, x and y. Attach membership columns by cell ID.")
    groups = {}
    for values in rows:
        row = dict(zip(header, (v.strip() for v in values)))
        i = int(row.get("ring") or 0)
        if i < 0 or not row[key]:
            raise ValueError("Expected a nonempty ROI ID and nonnegative ring number.")
        props = (row.get("name", ""), row.get("shape", "").lower() or "polygon",
                 row.get("qc_role", "").lower() or "annotation", row.get("waypoint"))
        first, rings = groups.setdefault(row[key], (props, {}))
        if first != props:
            raise ValueError(f"Conflicting labels or roles for ROI {row[key]}.")
        vertices = rings.setdefault(i, {})
        v = int(row.get("vertex") or len(vertices))
        if v < 0 or v in vertices:
            raise ValueError("Use unique nonnegative vertex numbers within each ring.")
        vertices[v] = (float(row["x"]), float(row["y"]))
    for (name, shape, role, _), rings in groups.values():
        if shape in ("point", "line", "polyline"):
            continue
        if set(rings) != set(range(len(rings))):
            raise ValueError("Number the rings sequentially from zero.")
        parts = [[rings[i][v] for v in sorted(rings[i])] for i in range(len(rings))]
        if shape != "polygon" and (len(parts) != 1 or len(parts[0]) != 2):
            raise ValueError("Mosaic rectangles and ovals need two opposite corners.")
        yield name, shape, role, [parts]


def _geo_areas(raw):
    data = json.loads(_text(raw))
    if isinstance(data, dict):
        data = data.get("features") if data.get("type") == "FeatureCollection" else [data]
    if not isinstance(data, list):
        raise ValueError("Expected a GeoJSON feature collection.")
    for item in data:
        if not isinstance(item, dict):
            raise ValueError("Invalid GeoJSON feature.")
        geom = item.get("geometry", item) or {}
        props = item.get("properties") or {}
        kind = props.get("objectType", props.get("object_type", "annotation"))
        plane = geom.get("plane") or {}
        if (str(kind).lower() != "annotation" or plane.get("t") or plane.get("z")
                or geom.get("type") not in ("Polygon", "MultiPolygon")):
            continue
        classification = props.get("classification")
        if isinstance(classification, dict):
            classification = classification.get("name")
        name = props.get("name") or props.get("label") or classification or props.get("category")
        shape = "ellipse" if geom.get("isEllipse") else str(props.get("shape") or "polygon").lower()
        role = props.get("qcRole") or props.get("qc_role") or "annotation"
        coords = geom.get("coordinates")
        if not isinstance(coords, list) or not coords:
            raise ValueError("Missing coordinates for GeoJSON region.")
        yield name, shape, str(role).lower(), coords if geom["type"] == "MultiPolygon" else [coords]


def _vertices(points):
    a = np.asarray(points, dtype=float)
    if a.ndim != 2 or a.shape[1] < 2 or len(a) < 2 or not np.isfinite(a[:, :2]).all():
        raise ValueError("Every ROI vertex must have finite XY coordinates.")
    return a[:, :2]


def _ring(x, y, points):
    """Odd-even ray crossings with explicit inclusion of the ring boundary."""
    a = points - points[0]
    if len(a) < 3 or not np.sum(a[:-1, 0]*a[1:, 1] - a[:-1, 1]*a[1:, 0]):
        raise ValueError("A polygon needs at least three vertices and nonzero area.")
    inside, edge = np.zeros(len(x), bool), np.zeros(len(x), bool)
    x0, y0 = points[-1]
    for x1, y1 in points:
        dy, dx = y1 - y0, x1 - x0
        cross = (x - x0)*dy - (y - y0)*dx
        edge |= ((cross == 0) & (x >= min(x0, x1)) & (x <= max(x0, x1))
                 & (y >= min(y0, y1)) & (y <= max(y0, y1)))
        if dy:
            inside ^= ((y0 > y) != (y1 > y)) & ((cross < 0) if dy > 0 else (cross > 0))
        x0, y0 = x1, y1
    return inside | edge


def _part(x, y, rings, shape):
    if not isinstance(rings, list) or not rings:
        raise ValueError("Expected one or more rings in each polygon.")
    outer = _vertices(rings[0])
    x0, y0 = outer.min(axis=0)
    x1, y1 = outer.max(axis=0)
    if x0 >= x1 or y0 >= y1:
        raise ValueError("An area needs nonzero width and height.")
    keep = (x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)
    u, v = x[keep], y[keep]
    if len(rings) > 1 or shape == "polygon":
        selected = _ring(u, v, outer)
        for hole in rings[1:]:
            selected &= ~_ring(u, v, _vertices(hole))
        keep[keep] = selected
    elif shape in ("ellipse", "oval", "circle"):
        keep[keep] = ((2*u-x0-x1)/(x1-x0))**2 + ((2*v-y0-y1)/(y1-y0))**2 <= 1
    elif shape not in ("box", "rectangle", "rect"):
        raise ValueError(f"Unsupported area shape {shape}.")
    return keep


def roi_membership(df, meta, raw_bytes, filename):
    """Convert original-coordinate areas to one binary column per ROI.

    Pixel-centroid coordinates are shifted by +0.5 to match Mosaic Data. Set
    units='um' for geometries and centroids both expressed in micrometers.
    """
    xname = meta.get("x") or ("X_centroid" if "X_centroid" in df else "Xt")
    yname = meta.get("y") or ("Y_centroid" if "Y_centroid" in df else "Yt")
    units = str(meta.get("units", meta.get("unit", "px"))).lower()
    offset = 0.5 if units in ("px", "pixel", "pixels") else 0
    x, y = _numeric(df, xname) + offset, _numeric(df, yname) + offset
    missing = np.isnan(x) | np.isnan(y)
    shapes = _csv_areas(raw_bytes) if str(filename).lower().endswith(".csv") else _geo_areas(raw_bytes)
    values, roles = {}, {}
    for label, kind, role, parts in shapes:
        if role not in ("include", "exclude", "annotation"):
            raise ValueError(f"Invalid QC role {role}.")
        base = "ROI_" + (str(label).strip() if label else str(len(values) + 1))
        name, i = base, 2
        while name in values:
            name, i = f"{base}_{i}", i + 1
        selected = np.zeros(len(df), bool)
        for part in parts:
            selected |= _part(x, y, part, kind)
        values[name] = np.where(missing, np.nan, selected) if missing.any() else selected.astype("uint8")
        roles[name] = role
    if not values:
        raise ValueError("No area annotations found. Point and line annotations cannot define membership.")
    result = pd.DataFrame(values, index=df.index)
    result.attrs["roles"] = roles
    return result
