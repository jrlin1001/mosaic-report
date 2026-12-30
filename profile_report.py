"""One physical section, with optional overlapping regions. No patient inference.

The map is illustrative. All numerical products use the complete eligible rows.
Only coded region and phenotype labels enter the public pages and CSV files.
"""
import re

import matplotlib as mpl
import numpy as np
import pandas as pd

from cohort_cells import _columns
from cohort_pdf import (_INK, _MUTED, _PALE, _TEAL, _Page, _chunks, _notes,
                        _num, _short)
from immunoscore import _binary
from spatial import _numeric


_WHOLE, _UNION, _OUTSIDE = "Whole slide", "ROI union", "Outside union"
_PALETTE = [_TEAL, "#3A6BAD", "#8451A1", "#C37324", "#AE4668", "#56843A"]
_OVERLAP, _OTHER = "#9B3F16", "#B2C6CC"
_RAMP = mpl.colors.LinearSegmentedColormap.from_list("positive", ["#EFF7F6", _TEAL])


def _regions(df, cfg):
    """Resolve only exact category values or complete binary memberships."""
    whole = np.ones(len(df), dtype=bool)
    if cfg["mode"] == "slide":
        return {_WHOLE: whole}, np.zeros(len(df), dtype=bool)
    items = cfg.get("rois")
    if cfg["mode"] != "roi" or not isinstance(items, list) or len(items) < 2:
        raise ValueError("Choose two or more ROIs, or use a single-slide report.")
    masks, seen = {}, set()
    union, overlap = np.zeros_like(whole), np.zeros_like(whole)
    for item in items:
        col, value = item["column"], item.get("value")
        label = item.get("label", "")
        if (not isinstance(label, str) or not re.fullmatch(r"ROI [1-9][0-9]{0,5}", label)
                or label in masks):
            raise ValueError("Use distinct region codes such as ROI 1 and ROI 2.")
        if col not in df or df[col].isna().any():
            raise ValueError("Supply complete memberships for all selected ROIs.")
        if value is None:
            mask = _binary(df, col)
            value = 1
        else:
            series = df[col]
            if pd.api.types.is_numeric_dtype(series):
                value = float(value)
                if not np.isfinite(value):
                    raise ValueError("Select a finite ROI label.")
            else:
                series = series.astype(str)
                value = str(value)
            mask = series.eq(value).to_numpy(dtype=bool)
            if not mask.any():
                raise ValueError("A selected ROI category no longer exists. Refresh the regions.")
        if (col, value) in seen:
            raise ValueError("Choose distinct ROI memberships.")
        seen.add((col, value))
        masks[label] = mask
        overlap |= union & mask
        union |= mask
    return {**masks, _UNION: union, _OUTSIDE: ~union, _WHOLE: whole}, overlap


def _eligibility(df, cfg, masks, overlap, warnings):
    flags = None
    if "QC_Pass" in df:
        try:
            flags = _binary(df, "QC_Pass")
        except ValueError:
            warnings.append("Incomplete QC flags. No pass count is available.")
    if cfg.get("qc") and flags is None:
        raise ValueError("The selected section needs a complete binary QC_Pass column for filtering.")
    eligible = flags if cfg.get("qc") else masks[_WHOLE]
    if not eligible.any():
        raise ValueError("No cells pass the selected QC filter.")
    if flags is None:
        warnings.append("QC was unavailable. All cells entered the profile.")
    elif not cfg.get("qc"):
        warnings.append("The QC filter was off. All cells entered the profile.")
    if overlap.any():
        warnings.append(f"{int(overlap.sum()):,} cells belong to multiple ROIs. "
                        "Each region counts its own members. The union counts each cell once.")
    counts, regions = [], {}
    for key, mask in masks.items():
        use = mask & eligible
        n = int(use.sum())
        regions[key] = use
        counts.append(dict(region=key, cells=int(mask.sum()),
                           qc_pass=int((mask & flags).sum()) if flags is not None else None,
                           eligible=n, qc_excluded=int(mask.sum()) - n,
                           overlap_cells=int((mask & overlap).sum())))
        if key.startswith("ROI ") and key != _UNION and not n:
            warnings.append(f"{key} has no eligible cells. Its results are unavailable.")
    return counts, regions


def _measure(section, cfg, regions, warnings):
    df, meta = section.df, section.meta
    reserved = {meta.get("x"), meta.get("y"), *getattr(section, "identity_columns", ())}
    markers = _columns(cfg.get("markers", []), reserved)
    if not markers:
        raise ValueError("Choose at least one measurement for the profile.")
    focus = cfg.get("focus") or markers[0]
    if focus not in markers:
        raise ValueError("Choose a focus from the included markers.")
    records, contrasts = {}, []
    focus_values = None
    for name in markers:
        if name not in df or name.lower().startswith(("roi_", "qc_")):
            raise ValueError("A selected marker is unavailable. Review the section and marker list.")
        present = df[name].notna().to_numpy()
        values = np.full(len(df), np.nan)
        values[present] = _numeric(df if present.all() else df.loc[present, [name]], name)
        # Classify on the full, unfiltered section. A particular ROI can be constant.
        binary = bool(present.any() and np.isin(values[present], [0, 1]).all())
        if not present.any():
            binary = name.endswith("p")
        if name in cfg.get("continuous", ()):
            binary = False
        if name == focus:
            focus_values = values
        if (regions[_WHOLE] & ~present).any():
            warnings.append(f"{name} has missing values. Only measured cells enter its denominator.")
        for label, mask in regions.items():
            v = values[present & mask]
            pos = int(v.sum()) if binary and len(v) else None
            value = (100 * pos / len(v) if binary else float(v.mean())) if len(v) else None
            if value is not None and not np.isfinite(value):
                raise ValueError("Marker means must be finite.")
            records[name, label] = dict(region=label, marker=name,
                                        metric="positivity" if binary else "mean",
                                        eligible=int(mask.sum()), measured=len(v),
                                        positive=pos, value=value, unit="%" if binary else "raw")
        if cfg["mode"] == "roi":
            left, right = list(regions)[:2]
            a, b = (records[name, label]["value"] for label in (left, right))
            contrasts.append(dict(marker=name, metric=records[name, left]["metric"],
                                  region_a=left, region_b=right, a=a, b=b,
                                  difference=None if None in (a, b) else a - b,
                                  unit="percentage points" if binary else "raw"))
    return records, contrasts, focus, focus_values


def _composition(df, cfg, regions, warnings):
    automatic = next((c for c in ("Phenotype", "phenotype", "Cluster") if c in df), None)
    col = cfg.get("phenotype", automatic)
    if not col:
        return []
    if col not in df:
        raise ValueError("Choose an available phenotype column.")
    series = df[col].astype("string").str.strip().replace("", pd.NA)
    levels = sorted(series.dropna().unique())
    if not levels or len(levels) > 64:
        warnings.append("Composition requires a categorical column with 1 to 64 classes.")
        return []
    if series[regions[_WHOLE]].isna().any():
        warnings.append("Unclassified cells were omitted from phenotype percentages.")
    entries = []
    for key, mask in regions.items():
        count = series[mask].value_counts()
        total = int(count.sum())
        for i, level in enumerate(levels, 1):
            n = int(count.get(level, 0))
            entries.append(dict(region=key, category=f"Class {i}", cells=n, classified=total,
                                percent=100*n/total if total else None))
    return entries


def _format(row):
    if row["value"] is None:
        return "–"
    if row["unit"] == "%":
        return f"{row['value']:.1f}%"
    if 1e3 <= abs(row["value"]) < 1e5:
        return f"{row['value']:,.1f}"
    return _num(row["value"])


def _map(page, section, regions, overlap, values, binary):
    df, meta = section.df, section.meta
    eligible = regions[_WHOLE]
    ids = np.flatnonzero(eligible)
    # Only the map is thinned. Deterministic sampling avoids acquisition-order bias.
    if len(ids) > 35000:
        ids = np.random.default_rng(42).choice(ids, size=35000, replace=False)
    try:
        if meta["x"] == meta["y"]:
            raise ValueError
        x, y = (_numeric(df, meta[k])[ids] for k in ("x", "y"))
    except ValueError:
        page.box(40, 270, 227, 191)
        page.text(52, 307, "Cell positions unavailable", 11, bold=True)
        page.paragraph(330, "Map X and Y to include a centroid map. Counts and marker summaries "
                       "are still available for this section.", 9.6, 52, 199)
        return False

    ax = page.axes(40, 259, 227, 193)
    ax.set_axis_off()
    ax.set_aspect("equal", adjustable="box")
    ax.invert_yaxis()
    ax.margins(.026)
    opt = dict(s=max(1.4, min(22, 18500 / len(ids))), edgecolors="none", rasterized=True)
    if _UNION in regions:
        names = list(regions)[:-3]
        colors = np.full(len(ids), _OTHER)
        for j, name in enumerate(names):
            colors[regions[name][ids]] = _PALETTE[j % len(_PALETTE)]
        colors[overlap[ids]] = _OVERLAP
        ax.scatter(x, y, c=colors, **opt)
    elif binary:
        colors = np.where(np.isnan(values[ids]), "#E7EAEB",
                          np.where(values[ids] > 0, _TEAL, _OTHER))
        ax.scatter(x, y, c=colors, **opt)
    else:
        ax.scatter(x, y, c=values[ids], cmap="viridis", plotnonfinite=True, **opt)
    note = "Cell centroids" if len(ids) == eligible.sum() else "Sample of 35,000 cell centroids"
    page.text(40, 473, note + "  /  Y down", 8.4, _MUTED)
    if _UNION in regions:
        page.box(40, 485, 8, 8, _OTHER)
        page.text(53, 492, "Outside union", 8.5, _MUTED)
        if overlap.any():
            page.box(139, 485, 8, 8, _OVERLAP)
            page.text(152, 492, "Overlap", 8.5, _MUTED)
        if len(names) > len(_PALETTE):
            page.text(40, 508, "Region colors repeat after six codes.", 8.3, _MUTED)
    elif binary:
        for x0, col, label in [(40, _TEAL, "Positive"), (104, _OTHER, "Negative"),
                               (170, "#E7EAEB", "Unmeasured")]:
            page.box(x0, 485, 8, 8, col)
            page.text(x0 + 12, 492, label, 8.3, _MUTED)
    else:
        scale = np.linspace(0, 1, 128).reshape(1, -1)
        bar = page.axes(95, 484, 105, 8)
        bar.imshow(scale, aspect="auto", cmap="viridis")
        bar.set_axis_off()
        present = values[ids][np.isfinite(values[ids])]
        if len(present):
            page.text(89, 492, _num(present.min()), 8.5, _MUTED, align="right", width=49)
            page.text(206, 492, _num(present.max()), 8.5, _MUTED, width=60)
    return True


def _overview(section, cfg, counts, regions, overlap, records, contrasts, focus, values, warnings):
    roi = cfg["mode"] == "roi"
    whole = counts[-1]
    primary = records[focus, _WHOLE]
    binary = primary["metric"] == "positivity"
    top = "Regional comparison" if roi else "Single-slide profile"
    n, eligible = whole["cells"], whole["eligible"]
    qc = f"{whole['qc_pass']:,} pass QC" if whole["qc_pass"] is not None else "QC unavailable"
    page = _Page(top, "Differences across regions" if roi else "Slide overview",
                 f"One section    /    {n:,} cells    /    {qc}    /    {eligible:,} included")
    page.box(40, 140, 532, 71, "#E8F5F3")
    if roi:
        lead = next(c for c in contrasts if c["marker"] == focus)
        difference = lead["difference"]
        headline = ("Unavailable" if difference is None else
                    f"{difference:+.1f} percentage points" if binary else f"{difference:+.3g} raw units")
        label = f"{lead['region_a']} minus {lead['region_b']}"
        summary = [f"{k}    {_format(records[focus, k])}" for k in list(regions)[:2]]
    else:
        headline = _format(primary)
        label = "Whole slide"
        detail = "Mean of measured cells"
        if binary:
            detail = f"{primary['positive']:,} positive cells" if primary["positive"] is not None else "No measured calls"
        summary = [f"{primary['measured']:,} measured cells", detail]
    page.text(53, 160, f"{label}   /   {_short(focus, 166, 10, True)}", 10, _TEAL, True, width=332)
    page.text(53, 193, headline, 17, _TEAL, True, width=331)
    for i, s in enumerate(summary):
        page.text(398, 169+i*18, s, 10, bold=not i, width=162)
    has_map = _map(page, section, regions, overlap, values, binary)
    page.text(40, 242, "Selected regions" if roi else _short(focus, 226, 12, True), 12, bold=True)
    if roi:
        page.text(284, 242, "Region", 9.6, bold=True)
        page.text(501, 242, "Positive / measured" if binary else "Measured", 9, bold=True, align="right")
        page.text(565, 242, "Share" if binary else "Mean", 9, bold=True, align="right")
    else:
        page.text(283, 242, "Quality checks", 12, bold=True)
    if not has_map:
        warnings.append("The slide map requires complete X and Y coordinates.")
    if roi:
        table = counts[:6] if len(counts) > 9 else counts[:-3]
        table += counts[-3:]
        for j, item in enumerate(table):
            y = 275+j*24
            key = item["region"]
            if j % 2 == 0:
                page.box(281, y-15, 291, 23)
            if key not in (_WHOLE, _UNION, _OUTSIDE):
                page.box(287, y-7, 8, 8, _PALETTE[j])
            page.text(301, y, key, 9.3, bold=key == _WHOLE)
            metric = records[focus, key]
            pos = metric["positive"]
            numerator = ("– / " if pos is None else f"{pos:,} / ") if binary else ""
            page.text(501, y, numerator+f"{metric['measured']:,}", 9, align="right", width=118)
            page.text(565, y, _format(metric), 9.3, _TEAL, True, "right", 60)
        if len(counts)>9:
            page.text(283, 497, "First six regions shown. See matrix for all regions.", 8.6, _MUTED)
    else:
        rows = [("Total cells", n), ("Passed QC", whole["qc_pass"]), ("Excluded", n-eligible),
                ("Eligible", eligible), ("Measured for focus", primary["measured"])]
        for i, (label, v) in enumerate(rows):
            y = 276+i*30
            if i % 2 == 0:
                page.box(281, y-17, 291, 29)
            page.text(291, y, label, 10)
            page.text(562, y, "–" if v is None else f"{v:,}", 10, _TEAL, True, "right")
        page.paragraph(446, "The focus marker uses measured cells among those included after the QC choice.",
                       9.1, 282, 283)
    page.line(40, 522, 572, 522)
    page.text(40, 550, "Reading this comparison" if roi else "Reading this profile", 12, bold=True)
    notes = ["This is a descriptive summary of one section. No patient-level tests were performed."]
    if roi:
        notes.append("Each region uses cells with a measured value for the selected marker. "
                     "The outside group includes cells beyond every selected ROI.")
    if section.meta.get("demo"):
        notes.append("MCMICRO Exemplar-001 is a software demonstration.")
    if getattr(section, "simulation", False):
        notes.append("Simulated data for software demonstration only.")
    y = 574
    for text in notes + warnings:
        if y > 687:
            page.text(40, 715, "See the methods for additional checks.", 9, _MUTED)
            break
        y = page.paragraph(y, text, size=9.5) + 6
    return page


def _proportions(page, y, records, rows, labels, classes):
    """Absolute percentages on one axis for the two focal ROIs or the whole slide."""
    page.line(40, y-22, 572, y-22)
    page.text(40, y, "Class composition" if classes else "Positive fractions", 12, bold=True)
    for j, label in enumerate(labels):
        x = 401+j*90
        page.box(x, y-8, 8, 8, _PALETTE[j])
        page.text(x+14, y, label, 9, _MUTED, width=72)
    ax = page.axes(182, y+17, 380, 20*len(rows))
    ax.set_xlim(0,100)
    ax.set_ylim(len(rows)-.5,-.5)
    ax.set_xticks([0,25,50,75,100], ["0%", "25%", "50%", "75%", "100%"])
    ax.set_yticks(range(len(rows)), [_short(m, 132, 8) for m in rows])
    ax.grid(axis="x", color="#D5E1E3", lw=.7)
    ax.set_axisbelow(True)
    for j, label in enumerate(labels):
        for i, m in enumerate(rows):
            value = records[m, label]["value"]
            if value is None:
                continue
            pos = i + ((j - .5)*.34 if len(labels) > 1 else 0)
            ax.barh(pos, value, .27 if len(labels) > 1 else .48, color=_PALETTE[j])
            ax.plot([value], [pos], marker="o", ms=2.5, color=_PALETTE[j], clip_on=False)


def _matrix_pages(records, classes=False):
    """Split long marker lists and wide region matrices without refitting the scales."""
    markers = list(dict.fromkeys(name for name, _ in records))
    regions = list(dict.fromkeys(key for _, key in records))
    slide = len(regions) == 1
    top = "Cell composition" if classes else "Measurements"
    heading = "Class frequencies" if classes else "Marker profile"
    sub = ("Each column uses the classified cells in that region. Class codes follow the sorted "
           "labels in the original section." if classes else
           "Positive fractions use measured cells for each gate. Mean values use the raw units of the "
           "corresponding marker.")
    short = {_WHOLE:"Whole", _UNION:"Union", _OUTSIDE:"Outside"}
    for panel in _chunks(regions, 7):
        for rows in _chunks(markers, 15):
            page = _Page(top, heading, sub)
            if slide:
                table = []
                for marker in rows:
                    r = records[marker, _WHOLE]
                    table.append([marker, r["metric"].capitalize(), f"{r['measured']:,}",
                                  "–" if r["positive"] is None else f"{r['positive']:,}", _format(r)])
                headers = (["Class", "Metric", "Classified", "Members", "Share"] if classes else
                           ["Marker", "Metric", "Measured", "Positive", "Value"])
                y = page.table(157, headers, [186, 92, 86, 82, 86], table, dy=28)
                bottom = page.paragraph(y+25, "The source table retains every count and unrounded value. "
                               "Dashes indicate unavailable or inapplicable quantities.", 9.5)
            else:
                left, dx = 183, 389 / len(panel)
                page.text(40, 170, "Class" if classes else "Measurement", 9.5, bold=True)
                for j, key in enumerate(panel):
                    page.text(left + dx*(j+.5), 170, short.get(key, key), 8.5, bold=True,
                              align="center", width=dx-1)
                for i, marker in enumerate(rows):
                    y = 183+i*29
                    pct = records[marker, _WHOLE]["unit"] == "%"
                    page.text(40, y+17, marker, 9.3, bold=True, width=111)
                    page.text(178, y+17, "%" if pct else "mean", 8.4, _MUTED, align="right")
                    values = [records[marker, key]["value"] for key in regions
                              if records[marker, key]["value"] is not None]
                    lo, hi = (0, 100) if pct else (min(values), max(values)) if values else (0, 0)
                    for j, key in enumerate(panel):
                        r = records[marker, key]
                        x = left + dx*j
                        if r["value"] is None:
                            page.box(x, y, dx-2, 27, "#F3F3F3")
                            page.text(x+dx/2, y+17, "–", 9, _MUTED, align="center")
                        else:
                            ratio = (r["value"]-lo)/(hi-lo) if hi > lo else .5
                            page.box(x, y, dx-2, 27, _RAMP(ratio))
                            page.text(x+dx/2, y+17, _format(r), 9,
                                      "white" if ratio > .56 else _INK, align="center", width=dx-4)
                foot = "Darker cells indicate larger values. Percentages use a fixed 0–100% scale."
                if not classes:
                    foot += " Means use the range across regions for each marker separately."
                bottom = page.paragraph(y+52, foot+" A dash indicates no measurement.", 9.4)
            pct_rows = [m for m in rows if records[m, _WHOLE]["unit"] == "%"]
            if panel[0] == regions[0] and pct_rows and bottom + 80 + len(pct_rows)*20 < 717:
                _proportions(page, bottom+30, records, pct_rows, regions[:1 if slide else 2], classes)
            yield page


def _method_pages(section, cfg, warnings, records):
    def new():
        return _Page("Methods", "Measurement details",
                     "Reproduce these values using the same region assignments, selected markers and QC rules.")
    notes = ["Only rows with QC_Pass equal to 1 were included." if cfg.get("qc") else
             "The report used all input cells without additional filtering.",
             "Positive fractions are percentages among cells with measured binary calls. "
             "Means use arithmetic averages of measured values. Missing measurements stay missing.",
             "Cell counts have no tissue-area denominator. Cell density is unavailable."]
    if cfg["mode"] == "roi":
        notes.append("The main difference subtracts the second selected ROI from the first. "
                     "Each region includes its own members. Outside means outside every selected ROI.")
    if section.meta.get("demo"):
        notes.append("This profile covers one field of MCMICRO Exemplar-001.")
    if getattr(section, "simulation", False):
        notes.append("This report uses synthetic data.")
    from mosaic_gates import _boundary
    gates = []
    for rule in section.rules.get("gates", []) + (cfg.get("preparation") or {}).get("gates", []):
        if "marker" in rule:
            name = rule["marker"]+"p"
            if (name, _WHOLE) in records:
                op, cut = _boundary(rule)
                gates.append(f"{name} uses {rule['marker']} {op} {cut:.8g}")
        elif "pair" in rule:
            parts = [m+"p" for m in rule["pair"]]
            name = "".join(parts)
            if (name, _WHOLE) in records:
                gates.append(f"{name} requires both {parts[0]} and {parts[1]}")
    if gates:
        notes.append("Recorded gate definitions. "+". ".join(gates)+".")
    yield from _notes(new(), 162, "Eligibility and calculation", notes+warnings, new)


def build(section, cfg, coded):
    """Build reorderable report blocks and their coded, full-precision source tables."""
    from cohort import _write_csv
    if section.df.empty:
        raise ValueError("Choose a nonempty section.")
    warnings = []
    masks, overlap = _regions(section.df, cfg)
    counts, regions = _eligibility(section.df, cfg, masks, overlap, warnings)
    records, contrasts, focus, values = _measure(section, cfg, regions, warnings)
    composition = _composition(section.df, cfg, regions, warnings)
    page = _overview(section, cfg, counts, regions, overlap, records, contrasts, focus, values, warnings)
    blocks = [dict(key="overview", title="ROI comparison" if contrasts else "Slide overview", pages=[page]),
              dict(key="markers", title="Marker profile", pages=list(_matrix_pages(records)))]
    if composition:
        matrix = {(r["category"],r["region"]): dict(metric="fraction", unit="%", value=r["percent"],
                  measured=r["classified"], positive=r["cells"]) for r in composition}
        blocks.append(dict(key="composition", title="Cell composition",
                           pages=list(_matrix_pages(matrix, classes=True))))
    blocks.append(dict(key="methods", title="Methods and QC",
                       pages=list(_method_pages(section, cfg, warnings, records))))
    _write_csv(coded/"region_counts.csv", counts)
    _write_csv(coded/"measurements.csv", list(records.values()))
    _write_csv(coded/"roi_contrasts.csv", contrasts)
    _write_csv(coded/"composition.csv", composition)
    return blocks, warnings
