"""The first page of a publication report. Draw only the selected coded evidence."""
from math import isfinite

from cohort_pdf import (_Page, _GRID, _INK, _L, _MUTED, _PURPLE, _R, _TEAL,
                        _num, _q, _short, _wrap)


_FORMATS = {"executive": "Executive summary", "scientific": "Scientific report",
            "complete": "Comprehensive report"}


def _arms(finding):
    return ("a",) if finding.get("b") is None else ("a", "b")


def _scale_key(row):
    unit = row["unit"]
    return unit if unit in ("%", "score") else (unit, row["feature"])


def _scales(rows):
    """Keep related charts comparable. Raw marker units may differ by channel."""
    ranges = {}
    for row in rows:
        values = [row[arm] for arm in _arms(row)]
        if not all(isfinite(v) for v in values):
            raise ValueError("Only finite measurements can appear in a finding.")
        ranges.setdefault(_scale_key(row), []).extend(values)
    for row in rows:
        unit = row["unit"]
        values = ranges[_scale_key(row)]
        peak = max(map(abs, values))
        if unit == "%" and min(values) >= 0 and peak <= 100:
            peak = next(v for v in (1, 2, 5, 10, 20, 40, 60, 80, 100) if peak <= v)
        elif unit == "score" and min(values) >= 0 and peak <= 4:
            peak = 4
        yield peak or 1, min(values) < 0


def _chart(page, row, scale, top, height):
    """Draw zero-based lollipops with separate, directly labelled arms."""
    peak, signed = scale
    arms = _arms(row)
    x, width = 224, 249
    ax = page.axes(x, top, width, height)
    ax.set_axis_off()
    # Normalize before plotting, even for raw measurements near float limits.
    ax.set(xlim=(-1 if signed else 0, 1), ylim=(0, 1))
    pct = row["unit"] == "%"
    for tick in ((-1, 0, 1) if signed else (0, .5, 1)):
        at = (tick+1)/2 if signed else tick
        ax.axvline(tick, color=_MUTED if not tick else _GRID, lw=.7, clip_on=False)
        label = f"{tick * peak:.3g}" + ("%" if pct else "")
        page.text(x+at*width, top+height+10, label, 8, _MUTED, align="center")
    for i, arm in enumerate(arms):
        color = (_TEAL, _PURPLE)[i]
        y = (i+.5)/len(arms)
        val = row[arm]
        end = val/peak
        ax.plot([0, end], [1-y, 1-y], lw=2, color=color, solid_capstyle="butt")
        ax.plot([end], [1-y], marker=("o", "D")[i], ms=5.2, color=color, clip_on=False)
        baseline = top+y*height+3
        page.text(68, baseline, row["label_"+arm], 9, color, True, width=68)
        count = row.get("n"+arm)
        if count is not None:
            page.text(210, baseline, f"n = {count:,}", 8.3, _MUTED, align="right", width=71)
        page.text(_R, baseline, _num(val, percentage=pct)+("%" if pct else ""),
                  10, color, True, "right", 80)


def _statistics(row):
    effect = row.get("effect")
    if effect is None or row.get("b") is None:
        return ""
    pct = row["unit"] == "%"
    difference = _num(effect, percentage=pct) + (" percentage points" if pct else "")
    if effect > 0 and not difference.startswith("0.00"):
        difference = "+" + difference
    parts = ["Difference  " + difference]
    low, high = row.get("low"), row.get("high")
    if low is not None and high is not None:
        parts.append(f"95% CI  {_num(low, percentage=pct)} to {_num(high, percentage=pct)}")
    if row.get("q") is not None:
        parts.append("BH q  " + _q(row["q"]))
    return "     /     ".join(parts)


def _finding(page, i, top, height, row, scale):
    page.line(_L, top, _R, top)
    page.text(_L, top+21, f"{i:02}", 9.5, _TEAL, True)
    page.text(68, top+21, row["label"], 12, _INK, True, width=315)
    source = f'{row["source"]}  ·  row {row["row"]:,}'
    page.text(_R, top+21, source, 8.4, _MUTED, align="right", width=181)

    # Preserve the full narrative, including reviewer edits. Never elide a
    # qualification to make it fit. The editor allows up to 220 characters.
    for size in (10.4, 10, 9.5, 9, 8.5):
        lines = list(_wrap(row["text"], 500, size))
        if len(lines)*size*1.3 <= 57:
            break
    if len(lines)*size*1.3 > 57:
        raise ValueError("Shorten the finding to fit the summary page.")
    for j, line in enumerate(lines):
        page.text(68, top+41+j*size*1.3, line, size)

    detail = _statistics(row)
    edited = row.get("edited")
    bottom = top+height-(42 if detail or edited else 29)
    start = top+42+len(lines)*size*1.3
    chart_height = min(bottom-start, 36*len(_arms(row)))
    _chart(page, row, scale, (start+bottom-chart_height)/2, chart_height)
    if detail:
        page.text(68, top+height-12, detail, 8.4, _MUTED, width=420 if edited else 504)
    if edited:
        page.text(_R, top+height-12, "Author edit", 8.5, "#88531B", True, "right")


def _notes(page, y, report, publication):
    rows = publication["findings"]
    profile = publication.get("template") in ("slide", "roi") or "_profile" in report
    paired = report.get("mode") == "paired"
    if profile:
        denominator = "Counts refer to measured cells. Regions may overlap."
    elif paired:
        denominator = "Counts refer to complete patient pairs."
    else:
        denominator = "Counts refer to eligible patients for each measurement."
    page.paragraph(y+18, denominator + " CSV rows exclude the header.", size=9.2)
    if publication.get("simulated"):
        note = "Simulated results illustrate the workflow only."
    elif publication.get("copies"):
        note = "Exemplar copies duplicate one field. Counts include repeated cells. No patient tests were run."
    elif not profile and any(n is not None and n < 5 for r in rows
                             for n in (r.get("na"), r.get("nb"))):
        note = "Fewer than five patients contribute to at least one estimate. Review small groups before sharing."
    else:
        note = "These observations are exploratory. Review eligibility and uncertainty before interpretation."
    page.paragraph(y+34, note, size=9.2)

    # One finding leaves room to distinguish the study population from each
    # measurement's eligible subset. In paired reports, do not sum visit counts.
    counts = report.get("counts")
    if len(rows) == 1 and not profile and counts and len(counts) <= 2:
        page.text(_L, y+93, "Whole-tissue coverage", 11, _TEAL, True)
        page.table(y+107, ["Visit" if paired else "Group", "Patients", "Samples", "Slides", "Cells"],
                   [172, 81, 80, 76, 123],
                   [[c["group"], *[f"{c[k]:,}" for k in ("patients", "samples", "slides", "cells")]]
                    for c in counts])
        note = ("Counts precede pairing. Each comparison uses patients with eligible measurements at both visits."
                if paired else "Counts cover the full study groups. Availability can differ by marker and region.")
        page.paragraph(y+199, note, size=9.2)


def summary(report, publication):
    """Return a single editable-outline page and leave the caption area free."""
    rows = publication["findings"]
    if len(rows) > 3:
        raise ValueError("Select up to three findings for the summary.")
    page = _Page(_FORMATS[publication["format"]], publication["title"],
                 _short(publication.get("context", ""), 523, 10.1))
    page.text(_L, 149, "Selected findings", 11, _TEAL, True)
    if publication.get("simulated"):
        page.text(_R, 149, "SIMULATED DATA", 8.7, _PURPLE, True, "right")
    elif publication.get("copies"):
        page.text(_R, 149, "REPEATED FIELD", 8.7, _PURPLE, True, "right")
    height = {0: 0, 1: 230, 2: 214, 3: 168}[len(rows)]
    for i, (row, scale) in enumerate(zip(rows, _scales(rows))):
        _finding(page, i+1, 161+i*height, height, row, scale)
    if not rows:
        page.line(_L, 161, _R, 161)
        page.text(_L, 196, "No findings selected", 14, bold=True)
        page.paragraph(221, "Review the included measurements and the eligibility of each region or group. "
                       "Unavailable measurements remain missing.")
    y = max(278, 161+height*len(rows))
    page.line(_L, y, _R, y)
    if rows:
        _notes(page, y, report, publication)
    return page
