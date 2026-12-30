"""Editable regional report sections. Charts use coded patient estimates only."""
from collections import defaultdict
from itertools import combinations

import matplotlib as mpl
import numpy as np

from cohort_pdf import (_Page, _chunks, _feature, _scope, _num, _q, _short, _TITLES,
                        _PCT, _INK, _TEAL, _PURPLE, _MUTED, _GRID)
from regional import CENTER, MARGIN


_COLORS = (_TEAL, _PURPLE)
_ABBR = {CENTER: "Center", MARGIN: "Margin", "TLS / lymphoid": "Lymphoid",
         "Perivascular": "Perivasc.", "Whole": "Whole"}


def _series(report):
    data = report["regional"]
    name = data["focus"].partition(":")[2]
    pct = data["focus"].partition(":")[0] in _PCT
    arms = [a for a in (report["a"], report["b"]) if a]
    return data, name, pct, arms


def _difference(value, pct):
    # Prevent floating point noise in nominally identical patient percentages
    # from being printed as a scientific-notation effect. CSVs keep full precision.
    return _num(0 if pct and value is not None and abs(value) < 1e-12 else value)


def _points(report):
    data, name, pct, arms = _series(report)
    values = {(r["group"], r["scope"]): [] for r in data["matrix"]}
    for row in data["matrix"]:
        values[row["group"], row["scope"]].append(row["value"])
    results = {r["scope"]: r for r in data["results"]
               if r["set"] == report["primary"] and r["feature"] == data["focus"]}
    unit = "percentage points" if pct else "original units"
    label = ("Percentage of measured cells" if pct else "Mean in original units")
    for batch in _chunks(data["categories"], 6):
        scopes = ["Whole", *batch]
        subtitle = "Each dot represents one patient per region and arm. Diamonds show means."
        if len(arms) == 2:
            subtitle += f" Differences are {arms[0]} minus {arms[1]} in {unit}."
        page = _Page("Across slides    /    Regional comparisons", name + " by tissue region", subtitle)
        ax = page.axes(164, 170, 390, 236)
        ax.grid(axis="x", color=_GRID, lw=.6)
        ax.set_axisbelow(True)
        ax.set_yticks(range(len(scopes)), [_scope(x) for x in scopes])
        ax.set_ylim(len(scopes)-.5, -.5)
        ax.set_xlabel(label, fontsize=9, color=_MUTED, labelpad=6)
        for i, (arm, color) in enumerate(zip(arms, _COLORS)):
            offset = (i-.5)*.34 if len(arms)>1 else 0
            page.box(164+156*i, 145, 9, 9, color)
            page.text(180+156*i, 153, arm, 9, color, bold=True, width=132)
            for j, scope in enumerate(scopes):
                xs = sorted(values.get((arm, scope), []))
                if not xs:
                    continue
                y = j+offset
                jit = np.sin(np.arange(len(xs))*2.4)*.085
                ax.scatter(xs, jit+y, s=10, color=color, alpha=.42, edgecolor="none", rasterized=len(xs)>500)
                ax.scatter([np.mean(xs)], [y], s=46, color=color, marker="D", edgecolor="white", linewidth=.9)
        if pct:
            high = max(1, ax.get_xlim()[1])
            ax.set_xlim(-.02*high, high)
        page.text(40, 470, "Patient means" + (" (%)" if pct else ""), 12, bold=True)
        rows = []
        for scope in scopes:
            r = results[scope]
            if len(arms) == 2:
                rows.append([_scope(scope), str(r["na"]), _num(r["a"]), str(r["nb"]), _num(r["b"]),
                             _difference(r["effect"], pct), _q(r["q"])])
            else:
                rows.append([_scope(scope), str(r["na"]), _num(r["a"]), str(r["omitted_a"])])
        if len(arms) == 2:
            page.table(484, ["Tissue", "n", arms[0], "n", arms[1], "Difference", "BH q"],
                       [135, 46, 78, 46, 78, 87, 62], rows, 24)
            note = "BH adjustment is within each region and feature family. Counts reflect available patients"
            note += " with both visits." if report["mode"] == "paired" else "."
        else:
            page.table(484, ["Tissue", "Patients", "Mean", "Omitted"], [178, 120, 112, 122], rows, 24)
            note = "Counts reflect patients with measured cells. A dash means no eligible values."
        page.paragraph(704, note + " See regional_results.csv for all measurements.", size=9)
        yield page


def _profiles(data):
    profiles = defaultdict(dict)
    for row in data["matrix"]:
        profiles[row["group"], row["row"]][row["scope"]] = row["value"]
    return profiles


def _enrichment(page, top, categories, profiles, arms, unit, pct):
    page.text(40, top, f"Enrichment relative to whole tissue ({unit})", 11, bold=True)
    rows = []
    for cat in categories:
        row = [cat]
        for arm in arms:
            diffs = [p[cat]-p["Whole"] for (g, n), p in profiles.items()
                     if g == arm and cat in p and "Whole" in p]
            row += [str(len(diffs)), _difference(float(np.mean(diffs)) if diffs else None, pct)]
        rows.append(row)
    return page.table(top+16, ["Tissue", *(x for arm in arms for x in ("n", arm))],
                      [172, 62, 118, 62, 118] if len(arms) == 2 else [220, 112, 200], rows, 23)


def _paired(report):
    data, name, pct, arms = _series(report)
    profiles = _profiles(data)
    categories = data["categories"]
    unit = "pp" if pct else "original units"
    def coverage(pair):
        return sum(all(k in p for k in pair) for p in profiles.values())
    choice = (CENTER, MARGIN)
    if not coverage(choice):
        choice = max(combinations(categories, 2), key=coverage)
    paired = coverage(choice)
    additional = categories[7:] if paired else categories
    extra = None
    if additional:
        message = ("These rows continue the regional comparisons on the previous page." if paired else
                   "No patient has eligible measurements in two regional categories. Paired gradients are unavailable.")
        extra = _Page("Across slides    /    Within patients", name + " regional enrichment", message)
        bottom = _enrichment(extra, 168, additional, profiles, arms, unit, pct)
        extra.paragraph(bottom+30, "Estimates average patient differences from whole tissue in the same arm. "
                        "A dash means no patient has both measurements.", size=9)
    if not paired:
        yield extra
        return
    left, right = choice
    page = _Page("Across slides    /    Within patients", name + " regional gradients",
                 f"Lines connect two regions in the same patient. The gradient is {left.lower()} minus "
                 f"{right.lower()} in {unit}. Only patients with both regions enter these plots.")
    vals = [p[k] for p in profiles.values() if left in p and right in p for k in choice]
    pad = max((max(vals)-min(vals))*.12, .1)
    for i, (arm, color) in enumerate(zip(arms, _COLORS)):
        x = 56 + 264*i if len(arms) == 2 else 188
        pairs = [(p[left], p[right]) for (g, n), p in profiles.items() if g == arm and left in p and right in p]
        page.text(x, 165, f"{arm}    /    {len(pairs)} complete", 10, color, True, width=224)
        ax = page.axes(x+34, 183, 184, 158)
        ax.set_xticks([0, 1], [_ABBR.get(k, k) for k in choice])
        ax.set_xlim(-.3, 1.3)
        ax.set_ylim(min(vals)-pad, max(vals)+pad)
        ax.grid(axis="y", lw=.6, color=_GRID)
        ax.set_axisbelow(True)
        if pairs:
            ax.plot([0, 1], np.array(pairs).T, lw=.8, marker="o", ms=3, color=color,
                    alpha=.3, rasterized=len(pairs)>500)
            mean = np.mean(pairs, axis=0)
            ax.plot([0, 1], mean, color=_INK, lw=1.6, marker="D", ms=5)
            page.text(x, 381, f"Mean gradient    {mean[0]-mean[1]:+.2f} {unit}", 9, _INK, True, width=235)
            rich = [np.ptp([v for k, v in p.items() if k != "Whole"])
                    for (g, n), p in profiles.items() if g == arm and sum(k != "Whole" for k in p) >= 2]
            page.text(x, 398, f"Median regional range    {np.median(rich):.2f} {unit}", 9, _MUTED, width=235)
    _enrichment(page, 441, categories[:7], profiles, arms, unit, pct)
    page.paragraph(667, "Diamonds show means. The regional range spans each patient's highest and lowest values "
                    "across at least two measured regions. Enrichment averages patient differences from whole tissue. "
                    "See the CSVs for all region pairs, enrichment scores, ranges and standard deviations.", size=9)
    yield page
    if extra:
        yield extra


def _heatmaps(report):
    data, name, pct, arms = _series(report)
    profiles = _profiles(data)
    keys = sorted(profiles, key=lambda k: (k[1], arms.index(k[0])))
    if report["mode"] != "paired":
        keys.sort(key=lambda k: arms.index(k[0]))
    values = [row["value"] for row in data["matrix"]]
    lo, hi = (0 if pct else min(values)), max(values)
    if hi == lo:
        hi = lo+1
    colors = mpl.colors.LinearSegmentedColormap.from_list("regional", ["#EFF8F7", "#70B4B6", "#155D75", "#173353"])
    colors.set_bad("#E2E5E9")
    for batch in _chunks(data["categories"], 6):
        scopes = ["Whole", *batch]
        for subset in _chunks(keys, 26):
            page = _Page("Across slides    /    Patient heatmap", name + " across patients",
                         "Rows show individual patients within each group or visit. Read the row number in "
                         "regional_patients.csv to find its coded patient ID. Gray cells lack an eligible value.")
            h = min(452, len(subset)*26)
            ax = page.axes(136, 186, 420, h)
            mat = np.asarray([[profiles[k].get(c, np.nan) for c in scopes] for k in subset])
            im = ax.imshow(mat, cmap=colors, vmin=lo, vmax=hi, aspect="auto", interpolation="nearest")
            ax.set_yticks(range(len(subset)), [f"{g}  /  {p:02d}" for g, p in subset])
            ax.set_xticks(range(len(scopes)), [_ABBR.get(c, c) for c in scopes])
            ax.xaxis.tick_top()
            ax.tick_params(axis="x", labelsize=7.5, pad=6)
            for j, line in enumerate(mat):
                for i, value in enumerate(line):
                    dark = (value-lo)/(hi-lo) > .54
                    ax.text(i, j, _num(value) if np.isfinite(value) else "–", va="center", ha="center",
                            fontsize=7.5, color="white" if dark else _INK)
            cax = page.axes(136, h+214, 294, 8)
            cb = page.fig.colorbar(im, cax=cax, orientation="horizontal")
            cb.outline.set_visible(False)
            page.text(447, h+221, "Measured cells (%)" if pct else "Original units", 8, _MUTED)
            page.paragraph(h+261, "The same color scale applies across heatmap pages for this measurement. "
                           "Regions may overlap and do not need to cover the whole section.", size=9)
            yield page


def _volcanoes(report):
    data, _, _, arms = _series(report)
    if len(arms) < 2:
        return
    by_kind = defaultdict(lambda: defaultdict(list))
    for row in data["results"]:
        if row["set"] == report["primary"] and row["scope"] != "Whole" and row["q"] is not None:
            by_kind[row["family"]][row["scope"]].append(row)
    for kind, panels in by_kind.items():
        points = [r for subset in panels.values() for r in subset]
        xmax = max(max(abs(r["effect"]) for r in points)*1.12, .01)
        ymax = max(1.7, max(-np.log10(max(1e-12, r["q"])) for r in points)*1.15)
        unit = "percentage points" if kind in _PCT else "original units"
        for batch in _chunks([k for k in data["categories"] if k in panels], 4):
            page = _Page("Across slides    /    Region-specific volcano plots", _TITLES[kind],
                         f"Horizontal axis shows {arms[0]} minus {arms[1]} in {unit}. Vertical axis shows "
                         "−log10(BH q), capped at 12. The dashed line marks q = 0.05.")
            for i, scope in enumerate(batch):
                x, y = 40+274*(i%2), 170+268*(i//2)
                rows = panels[scope]
                page.text(x, y, f"{scope}    /    n = {len(rows)} features", 10, _INK, True, width=256)
                ax = page.axes(x+35, y+14, 204, 151)
                ax.set_xlim(-xmax, xmax)
                ax.set_ylim(-.05*ymax, ymax)
                ax.set_axisbelow(True)
                ax.grid(color=_GRID, lw=.5)
                ax.axvline(0, color=_MUTED, lw=.7)
                ax.axhline(-np.log10(.05), color=_MUTED, lw=.7, linestyle="--")
                ax.scatter([r["effect"] for r in rows], [-np.log10(max(1e-12, r["q"])) for r in rows],
                           c=[_TEAL if r["effect"] >= 0 else _PURPLE for r in rows],
                           s=24, alpha=.7, lw=0, rasterized=len(rows)>500)
                best = min(rows, key=lambda r: r["q"])
                page.text(x, y+201, "Lowest q    " + _short(_feature(best), 147, 9), 9, _INK, True, width=250)
                difference = _difference(best["effect"], kind in _PCT)
                page.text(x, y+217, f"Difference {difference}    /    BH q {_q(best['q'])}", 9, _MUTED)
            page.paragraph(695, "Each panel shows one tissue category. Features without an eligible test are omitted. "
                           "P values are adjusted within each region and family.", size=9)
            yield page


def groups(report):
    yield "regional", "Cross-slide regional comparisons", _points(report)
    yield "regional_pairs", "Paired regions and enrichment", _paired(report)
    yield "regional_heatmap", "Patient-by-region heatmaps", _heatmaps(report)
    yield "regional_volcano", "Regional volcano plots", _volcanoes(report)
