"""Read Mosaic Data v1 gate sidecars without changing supplied binary calls."""
import io
import json
import math
from zipfile import BadZipFile, ZipFile

import numpy as np
import pandas as pd

import tables


def _sheet(raw):
    """Bound workbook expansion and support a case-insensitive Gating tab."""
    from openpyxl import load_workbook
    try:
        with ZipFile(io.BytesIO(raw)) as z:
            parts = z.infolist()
            if (len(parts) > 1024 or sum(p.file_size for p in parts) > 32_000_000 or
                    any(p.file_size > 12_000_000 or p.filename.lower().endswith("vbaproject.bin")
                        for p in parts)):
                raise ValueError("Use a smaller, macro-free gate workbook.")
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)
        try:
            choices = [s for s in book.worksheets if s.title.lower() == "gating" or len(book.worksheets) == 1]
            if len(choices) != 1:
                raise ValueError("Choose a Gating sheet or single-sheet gate workbook.")
            sheet = choices[0]
            if (sheet.max_row or 0) * (sheet.max_column or 0) > 250_000:
                raise ValueError("The Gating sheet exceeds 250,000 cells.")
            width = size = 0
            for row in sheet.iter_rows():
                size += len(row)
                if size > 250_000 or any(c.data_type in ("f", "e", "b", "d") for c in row):
                    raise ValueError("Use a gate sheet of up to 250,000 cells with plain values only.")
                values = [c.value for c in row]
                while values and values[-1] in (None, ""):
                    values.pop()
                if values:
                    width = width or len(values)
                    yield values + [None] * (width - len(values))
        finally:
            book.close()
    except (BadZipFile, OSError, KeyError, RuntimeError, IndexError, TypeError) as e:
        raise ValueError("Invalid gate workbook.") from e


def _wide_rows(thresholds):
    """Read slide names before the user chooses a scale for the cutoffs."""
    filename, raw = thresholds
    excel = str(filename).lower().endswith(".xlsx")
    if len(raw) > (32_000_000 if excel else 8 * 1024**2):
        raise ValueError("The gate table exceeds the Mosaic Data size limit.")
    rows = tables._grid(_sheet(raw) if excel else tables._rows(raw, filename))
    header = next(rows)
    if len(header) < 2 or header[0].lower() != "slidename" or any(
            m.lower() == "slidename" for m in header[1:]):
        raise ValueError("Gate tables need slideName followed by marker names.")
    seen = set()
    for row in rows:
        slide = "" if row[0] is None else str(row[0]).strip()
        if not slide or slide in seen:
            raise ValueError("Use unique nonempty slide names in the gate table.")
        seen.add(slide)
        yield slide, zip(header[1:], row[1:])
    if not seen:
        raise ValueError("The gate table contains no slides.")


def threshold_slides(thresholds):
    return [slide for slide, _ in _wide_rows(thresholds)]


def read_thresholds(thresholds, scale="cycif"):
    """Parse once when the same wide table is shared across multiple slides."""
    if scale not in ("cycif", "ln", "raw"):
        raise ValueError("Select CyCIF, ln or raw cutoff units.")
    # Older direct-apply raw tables can contain zero and negative cutoffs.
    # Mosaic's Record only workflow instead encodes positive boundaries as logs.
    result = {}
    for slide, entries in _wide_rows(thresholds):
        gates = []
        for marker, value in entries:
            if value is None or str(value).strip().lower() in ("", "nan"):
                continue
            try:
                cut = float(value)
            except (TypeError, ValueError) as e:
                raise ValueError("Use finite numeric cutoffs or leave the cell blank.") from e
            if not math.isfinite(cut):
                raise ValueError("Use finite numeric gate cutoffs.")
            if scale == "cycif":
                tables._exp(cut)
                gates.append(dict(marker=marker, threshold=cut, scale="cycif", op=">"))
            else:
                if scale == "ln":
                    raw_cut = tables._exp(cut)
                    rounded = float(format(raw_cut, ".15g"))
                    cut = rounded if math.log(rounded) == cut else raw_cut
                gates.append(dict(marker=marker, threshold=cut))
        result[slide] = dict(version=1, gates=gates, locks=[], approved=[])
    return result


def _json_spec(file):
    if len(file[1]) > 8 * 1024**2:
        raise ValueError("Choose a gate JSON file of at most 8 MiB.")
    document = json.loads(file[1].decode("utf-8-sig"))
    if isinstance(document, list):
        document = {"gates": document}
    if (not isinstance(document, dict) or document.get("version", 1) != 1 or
            not isinstance(document.get("gates"), list)):
        raise ValueError("Choose a Mosaic Data v1 gate JSON file.")
    spec = dict(version=1, gates=[], locks=[], approved=[])
    keys = {}
    for item in document["gates"]:
        if not isinstance(item, dict) or not isinstance(item.get("replace", False), bool):
            raise ValueError("Invalid Mosaic Data gate definition.")
        rule = {k:v for k,v in item.items() if k != "replace"}
        pair = "pair" in rule
        if pair and len(rule) != 1:
            raise ValueError("A gate pair must only list two marker names.")
        names = rule["pair"] if pair else [rule.get("marker")]
        if (not isinstance(names, list) or len(names) != (2 if pair else 1) or
                any(not isinstance(m, str) or not m.strip() for m in names)):
            raise ValueError("A gate needs one marker or a pair of markers.")
        output = "".join(m + "p" for m in names)
        keys[output if pair else names[0]] = output
        spec["gates"].append(rule)
    # Mosaic Data stores review status by marker for single gates. Report
    # keys everything by output column, including locks on double positives.
    for field in ("locks", "approved"):
        entries = document.get(field, [])
        if not isinstance(entries, list) or any(not isinstance(k, str) for k in entries):
            raise ValueError("Invalid gate review metadata.")
        for key in entries:
            output = keys.get(key, key)
            if output not in keys.values():
                raise ValueError("A gate review entry has no corresponding rule.")
            if output not in spec[field]:
                spec[field].append(output)
    return spec


def _boundary(rule):
    strict = rule.get("scale") == "cycif"
    cutoff = rule["threshold"]
    return (rule.get("op", ">" if strict else ">="), tables._exp(cutoff) if strict else cutoff)


def _merge(spec, recorded):
    singles = {r["marker"]:r for r in spec["gates"] if "marker" in r}
    for rule in recorded["gates"]:
        old = singles.get(rule["marker"])
        if old is None:
            spec["gates"].append(rule)
        else:
            try:
                op, value = _boundary(old)
                other, expected = _boundary(rule)
                if op == other and math.isclose(value, expected, rel_tol=1e-14):
                    continue
            except (KeyError, TypeError, OverflowError):
                pass
            raise ValueError("Gate JSON and threshold table disagree. Check cutoff units or select one source.")


def _supplied(df, meta):
    """Accept binary gate columns in joined exports, including call-only panels."""
    ignored = {"group", "umap", "lookup", "subgroup", "timegroup", "treatmentgroup"}
    for k in df:
        if (len(k) < 2 or k[-1].lower() != "p" or tables._normal(k) in ignored or
                k in (meta.get("x"), meta.get("y")) or k.lower().startswith(("roi_", "qc_")) or
                (k.endswith("P") and k[:-1] not in df)):
            continue
        try:
            values = tables._numeric(df, k, binary=True)
        except ValueError:
            continue
        yield k, values


def apply_gates(section, rules=None, thresholds=None, scale="cycif", slide=None):
    """Validate a fresh section and publish its gate changes only after all checks."""
    spec = _json_spec(rules) if rules is not None else dict(version=1, gates=[], locks=[], approved=[])
    warnings = []
    if thresholds is not None:
        by_slide = thresholds if isinstance(thresholds, dict) else read_thresholds(thresholds, scale)
        key = str(section.meta["slideName"] if slide is None else slide).strip()
        if key not in by_slide:
            raise ValueError("No exact slideName match in the gate table. Check the section assignment.")
        recorded = by_slide[key]
        _merge(spec, recorded)
        if recorded["gates"]:
            warnings.append("Wide cutoffs may be recordings. Report applied them and checked existing calls.")
        else:
            warnings.append("This gate-table row had no cutoffs. Only supplied calls or JSON rules were used.")

    df = section.df
    existing = dict(_supplied(df, section.meta))
    pending = []
    for rule in spec["gates"]:
        markers = rule["pair"] if "pair" in rule else [rule["marker"]]
        if any(m in (section.meta.get("x"), section.meta.get("y")) or
               m.lower().startswith(("qc_", "roi_")) for m in markers):
            raise ValueError("Choose intensity markers instead of coordinates, QC or ROI columns.")
        name = "".join(m + "p" for m in markers)
        pending.append(dict(rule, replace=name in existing))

    # Never overwrite an imported call. Use replace=True only for evaluating
    # candidate values in an independent frame, including null propagation.
    calculated = tables.apply_gates(df, pending) if pending else {}
    changes = {k:v for k,v in existing.items() if not pd.api.types.is_numeric_dtype(df[k])}
    for name in calculated:
        if name in existing:
            if not np.array_equal(existing[name], calculated[name].to_numpy(), equal_nan=True):
                raise ValueError("Existing binary calls disagree with gate rules. Check slide assignment and cutoff units.")
        else:
            changes[name] = calculated[name]
    names = list(dict.fromkeys([*existing, *calculated]))
    if any(np.isnan(x).any() for x in existing.values()) or any(calculated[k].isna().any() for k in calculated):
        warnings.append("Some gate calls are missing. Missing calls were preserved as unknown.")
    if changes:
        updated = df.copy(deep=False)
        for k,v in changes.items():
            updated[k] = v
        section.df = updated
    section.rules = spec
    return dict(gates=names, warnings=warnings)
