"""Reproducible scientific figures drawn from full filtered cell tables."""
from collections import defaultdict
import json
import math
from pathlib import Path
import re
from threading import RLock

import matplotlib as mpl
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
import numpy as np
import pandas as pd

from maps import BASE, PALETTE, REGIONS, tumorview

_LOCK = RLock()  # Matplotlib's rendering context is process-wide.
_DEFAULTS = dict(cols=2, width_mm=180, height_mm=128, dpi=300, font_size=8,
                 letters=True, share_axes=True, shared_legend=True,
                 transparent=False, formats=['pdf', 'png', 'jpg'], source_data=True)
_CATEGORIES = {4, 5, 6, 9, 12}
_INK = '#192F43'


def _numbers(s):
    if not pd.api.types.is_numeric_dtype(s):
        s = s.astype('string').str.strip().replace({'true':'1', 'false':'0', 'True':'1', 'False':'0'})
        s = s.replace('', pd.NA)
    vals = pd.to_numeric(s, errors='coerce').to_numpy(dtype=float, na_value=np.nan)
    if (s.notna() & ~np.isfinite(vals)).any():
        raise ValueError(f'Expected numeric values for {s.name}.')
    return vals


def _categories(s):
    s = s.replace('', np.nan) if s.dtype == object else s
    # Recognize numeric ID columns read as strings while preserving text phenotype labels.
    numeric = pd.to_numeric(s, errors='coerce')
    if numeric.notna().sum() == s.notna().sum():
        return numeric.to_numpy(dtype=float, na_value=np.nan)
    return s.astype('string').to_numpy(dtype=object, na_value=np.nan)


def _label(c):
    return str(int(c)) if isinstance(c, (float, np.floating)) and c.is_integer() else str(c)


def _cmap(spec):
    name = str(spec.get('palette') or 'viridis')
    name = {'blue':'Blues','teal':'BuGn'}.get(name.lower(), name)
    return next((n for n in mpl.colormaps if n.lower() == name.lower()), 'viridis')


def _palette(values, spec, column):
    cats = sorted(pd.unique(values[~pd.isna(values)]))
    name = spec.get('palette')
    if isinstance(name, dict):
        return {c: name.get(_label(c), PALETTE[i % len(PALETTE)]) for i, c in enumerate(cats)}
    if str(name).lower() in ('', 'none', 'mosaic', 'default', 'categorical', 'viridis'):
        if column == 'Region' and all(c in REGIONS for c in cats):
            return REGIONS
        return {c: BASE if c == 0 else PALETTE[(int(c)-1 if isinstance(c, (float, np.floating))
                and c.is_integer() and c > 0 else i) % len(PALETTE)] for i, c in enumerate(cats)}
    cm = mpl.colormaps[_cmap(spec)]
    return {c: mpl.colors.to_hex(cm(x)) for c, x in zip(cats, np.linspace(.05, .88, len(cats)))}


def _weights(spec):
    if not spec.get('topic_weights'):
        raise ValueError('Fit a topic model before exporting topic plots.')
    matrix = pd.read_csv(spec['topic_weights'], index_col=0, keep_default_na=False).astype(float)
    if (matrix.empty or not np.isfinite(matrix.values).all() or (matrix.values < 0).any()
            or not np.allclose(matrix.sum(axis=0), 1)):
        raise ValueError('Expected normalized feature-by-topic probabilities.')
    return matrix


def _word_cloud(ax, weights, cmap):
    """Lay out the 20 highest weights with vector text in non-overlapping bands."""
    data = weights[weights > 0].nlargest(20)
    ax.set_axis_off()
    if data.empty:
        raise ValueError('No positive weights for this topic.')
    # Place longest bands around the centre. Fit fonts against measured text widths.
    bands = max(1, round(np.sqrt(len(data) * 1.7)))
    lines = [[] for _ in range(bands)]
    widths = np.zeros(bands)
    for word, p in data.items():
        ratio = np.sqrt(p / data.max())
        row = widths.argmin()
        label = ax.text(0, 0, str(word), transform=ax.transAxes, ha='center', va='center',
                        fontweight='bold', color=mpl.colormaps[cmap](.1 + .55 * (1 - ratio)))
        label.set_in_layout(False)
        size = 10 + 24 * ratio
        label.set_fontsize(size)
        w = label.get_window_extent().width
        lines[row].append((label, w, size))
        widths[row] += w + 15
    width, height = ax.bbox.width, ax.bbox.height
    zoom = min(.97 * width / max(widths), .9 * height / (bands * 62))
    order = sorted(range(bands), key=lambda i: abs(i - (bands - 1) / 2))
    for row, line in enumerate(lines):
        x = .5 - (widths[row] - 15) * zoom / (2 * width)
        for label, w, size in line:
            label.set_fontsize(size * zoom)
            label.set_position((x + w * zoom / (2 * width), 1 - (order[row] + .5) / bands))
            x += (w + 15) * zoom / width


def _scale_bar(ax, unit_label):
    """Reserve a strip under the tissue. The coordinates are already scaled."""
    left, right = ax.get_xlim()
    bottom, top = ax.get_ylim()
    target = (right - left) * .22
    unit = 10 ** math.floor(math.log10(target))
    size = max(unit * k for k in (1, 2, 5) if unit * k <= target)
    ax.set_ylim(bottom + .12 * (bottom - top), top)
    at = ax.get_xaxis_transform()
    ax.plot([left, left + size], [.04, .04], transform=at, lw=1.5, color=_INK)
    ax.text(left + size + .025 * (right - left), .04, f'{size:g} {unit_label}',
            va='center', transform=at, fontsize='small')
    return float(size)


class _Panel:
    def __init__(self, ax, df, meta, spec):
        self.ax, self.df, self.meta, self.spec = ax, df, meta, spec
        self.kind = spec.get('kind', 'scatter')
        self.mode = int(spec.get('mode') or 1)
        self.cmap = _cmap(spec)
        self.log = spec.get('log') or 'raw'
        self.dot = float(spec.get('dot_size') or 1.6)
        self.marker = spec.get('marker') or ''
        self.dot_color = spec.get('dot_color') or PALETTE[0]
        self.group = spec.get('group') or ''
        self.x, self.y = spec.get('x'), spec.get('y')
        self.legend = []
        self.artist = None
        self.color_key = None
        self.axis_key = None
        self.data = self.summary = self.words = None
        self.columns = [c for c in ['dataset', 'slideName', 'section', 'CellID'] if c in df]
        recipe = dict(spec)
        recipe.pop('summary_rows', None)  # Data, including unrelated columns, does not belong in style settings.
        if recipe.get('topic_weights'):
            recipe['topic_weights'] = Path(str(recipe['topic_weights']).replace('\\', '/')).name
        self.info = {'meta':meta, 'spec':recipe, 'input_rows':len(df)}
        self.title = ''
        self.subtitle = ''

    def col(self, name):
        if not name or name not in self.df:
            raise ValueError(f'{self.kind} requires a valid column. Check {name or "your selection"}.')
        if name not in self.columns:
            self.columns.append(name)
        return self.df[name]

    def transform(self, vals):
        if self.log == 'ln':
            if (vals <= 0).any():
                raise ValueError('The ln transform requires positive values. Use raw or asinh.')
            return np.log(vals)
        if self.log == 'asinh':
            cofactor = float(self.spec.get('cofactor') or 500)
            if cofactor <= 0:
                raise ValueError('Choose a positive asinh cofactor.')
            self.info['cofactor'] = cofactor
            return np.arcsinh(vals / cofactor)
        return vals

    def axis_label(self, name):
        if self.log == 'asinh':
            return f'asinh({name} / {self.info["cofactor"]:g})'
        return f'ln({name})' if self.log == 'ln' else name

    def draw(self):
        if self.df.empty and self.kind not in ('topics', 'words'):
            raise ValueError('The selected population is empty.')
        if self.kind == 'map':
            self.draw_map()
        elif self.kind in ('scatter', 'density', 'embedding'):
            self.draw_xy()
        elif self.kind in ('hist', 'bar', 'box', 'heatmap'):
            self.draw_grouped()
        elif self.kind in ('topics', 'words'):
            self.draw_topics()
        elif self.kind == 'volcano':
            self.draw_volcano()
        elif self.kind == 'forest':
            self.draw_forest()
        elif self.kind == 'bubble':
            self.draw_bubble()
        else:
            raise ValueError(f'Unknown plot type {self.kind}.')
        if self.data is None:
            if self.kind == 'bubble':
                # Keep denominators and numerators with derived summary fractions.
                for name in ('n','positive','fraction','mean') if self.spec.get('source_kind') == 'matrix' else ('n','positive'):
                    if name in self.df:
                        self.col(name)
            if self.kind in ('forest','volcano') and self.spec.get('source_kind') == 'patient':
                for name in ('marker','measure','n_a','n_b','omitted_a','omitted_b','mean_a','mean_b',
                             'effect','low','high','p','q'):
                    if name in self.df:
                        self.col(name)
            self.data = self.df.loc[:, self.columns]
        self.info['source_rows'] = len(self.data)
        self.info['title'] = self.spec.get('title') or self.title
        self.info['subtitle'] = self.subtitle

    def _complete(self, *columns):
        """Drop incomplete measurements from drawing only. Preserve rows in source tables."""
        valid = np.logical_and.reduce([pd.notna(c) for c in columns])
        if not valid.any():
            raise ValueError(f'No complete rows for {self.kind}.')
        self.info.update(plotted_rows=int(valid.sum()), omitted_rows=int((~valid).sum()))
        return valid

    def _axes(self, xlabel, ylabel):
        self.ax.set(xlabel=self.spec.get('xlabel') or xlabel, ylabel=self.spec.get('ylabel') or ylabel)
        self.info.update(xlabel=self.ax.get_xlabel(), ylabel=self.ax.get_ylabel())

    def draw_volcano(self):
        """Plot the supplied signed effect and probability. Never recompute or adjust p."""
        ax, s = self.ax, self.spec
        effect, prob = (_numbers(self.col(s.get(k))) for k in ('effect', 'p'))
        alpha = float(s.get('alpha', .05))
        threshold = float(s.get('threshold', 0))
        count = float(s.get('top_n', 8))
        if not 0 < alpha < 1 or not np.isfinite(threshold) or threshold < 0:
            raise ValueError('Volcano requires 0 < alpha < 1 and a nonnegative absolute effect cutoff.')
        if not count.is_integer() or not 0 <= count <= 50:
            raise ValueError('Choose 0 to 50 volcano labels.')
        if ((prob < 0) | (prob > 1)).any():
            raise ValueError('Volcano probabilities must lie between 0 and 1.')
        valid = self._complete(effect, prob)
        x, p = effect[valid], prob[valid]
        # Records reported as zero have no finite log value. Put triangles one
        # decade above the strongest finite result (or cutoff) for display only.
        positive = p > 0
        cutoff = -math.log10(alpha)
        y = np.empty_like(p)
        y[positive] = -np.log10(p[positive])
        ceiling = max(cutoff, y[positive].max(initial=0)) + 1
        y[~positive] = ceiling
        hit = (p <= alpha) & (np.abs(x) >= threshold) & (x != 0)
        down, up = hit & (x < 0), hit & (x > 0)
        self.info.update(alpha=alpha, threshold=threshold, lower=int(down.sum()), higher=int(up.sum()),
                         zero_p=int((~positive).sum()), zero_display_y=ceiling if not positive.all() else None)
        self.title = 'Volcano plot'
        self.subtitle = f'{s["p"]} ≤ {alpha:g}  ·  |effect| ≥ {threshold:g}'
        if not positive.all():
            self.subtitle += '  ·  Triangles indicate zeros'
        for v in sorted({threshold, -threshold}):
            ax.axvline(v, color='#8294A6', ls='--', lw=.7, zorder=1)
        ax.axhline(cutoff, color='#8294A6', ls='--', lw=.7, zorder=1)
        for mask, color in [(~hit, '#ADC0CC'), (down, '#2D689F'), (up, '#BD4829')]:
            for keep, shape in [(positive, 'o'), (~positive, '^')]:
                rows = mask & keep
                if rows.any():
                    ax.scatter(x[rows], y[rows], color=color, s=float(s.get('dot_size') or 10)
                               * (1.5 if shape == '^' else 1), marker=shape, alpha=.87,
                               linewidths=0, zorder=2, rasterized=rows.sum()>3000)
        extent = max(threshold, float(np.max(abs(x)))) or 1.
        height = max(cutoff, y.max())
        ax.set(xlim=(-1.12*extent, 1.12*extent), ylim=(-.02*height, 1.17*height))
        self._axes(s['effect'], f'−log10({s["p"]})')
        self.axis_key = ('volcano', s['effect'], s['p'])
        self.label_hits = []
        self.volcano_points = np.column_stack([x, y])
        if s.get('label'):
            labels = self.col(s['label']).astype('string').fillna('').str.strip().to_numpy()[valid]
            # Smallest p first, then greatest absolute effect, preserving input order on ties.
            order = np.lexsort((-np.abs(x), p))
            selected = order[hit[order] & (labels[order] != '')][:int(count)]
            self.label_hits = [(x[j], y[j], labels[j]) for j in selected]
        self.summary = pd.DataFrame(dict(source_row=np.flatnonzero(valid)+1, effect=x,
            probability=p, display_neg_log10=y, zero_reported=~positive,
            direction=np.select([up,down], ['higher','lower'], default='below cutoff')))

    def draw_forest(self):
        """Show externally supplied interval endpoints in source order."""
        ax, s = self.ax, self.spec
        log_ratio = bool(s.get('log_ratio', False))
        null = float(s.get('null', 1 if log_ratio else 0))
        if not np.isfinite(null):
            raise ValueError('A forest plot needs a finite no-effect value.')
        effect, low, high = (_numbers(self.col(s.get(k))) for k in ('effect','low','high'))
        labels = self.col(s.get('label')).astype('string').str.strip().replace('', pd.NA)
        if (low > high).any():
            raise ValueError('Forest intervals require lower bound ≤ upper bound.')
        if log_ratio and (null <= 0 or any((a <= 0).any() for a in (effect,low,high))):
            raise ValueError('Log ratio plots require positive estimates, bounds and reference value.')
        valid = self._complete(effect, low, high, labels)
        x, lo, hi = effect[valid], low[valid], high[valid]
        y = np.arange(len(x))
        names = labels.to_numpy()[valid]
        if log_ratio:
            ax.set_xscale('log')
            ax.xaxis.set_major_locator(mpl.ticker.LogLocator(base=10, subs=(1,2,5)))
            ax.xaxis.set_major_formatter(mpl.ticker.FuncFormatter(lambda v, _: f'{v:g}'))
            ax.xaxis.set_minor_formatter(mpl.ticker.NullFormatter())
        ax.axvline(null, lw=.9, color='#75899A', ls='--')
        # Percentile bootstrap intervals can exclude the estimate. Preserve the
        # supplied endpoints rather than forcing symmetrical errors around x.
        ax.hlines(y, lo, hi, color='#54748A', lw=1.1)
        ax.plot(np.r_[lo, hi], np.r_[y, y], '|', ms=5, color='#54748A')
        ax.plot(x, y, 'o', ms=4, color=self.dot_color)
        self.info['outside_interval'] = int(((x < lo) | (x > hi)).sum())
        ax.set_ylim(len(y)-.4, -.6)
        ax.margins(x=.1)
        if log_ratio and ax.get_xlim()[1] / ax.get_xlim()[0] < 3:
            ax.xaxis.set_major_locator(mpl.ticker.MaxNLocator(nbins=5))
        ax.set_yticks(y, names)
        ax.yaxis.set_tick_params(length=0, pad=5)
        ax.grid(axis='y', color='#E3EAEE', lw=.55)
        ax.set_axisbelow(True)
        self.title = 'Forest plot'
        self.subtitle = f'No effect = {null:g}' + ('  ·  Log scale' if log_ratio else '')
        self.info.update(null=null, log_ratio=log_ratio)
        self._axes(s['effect'], s['label'])
        self.axis_key = ('forest', s['effect'], tuple(names), null, log_ratio)

    def draw_bubble(self):
        ax, s = self.ax, self.spec
        size = _numbers(self.col(s.get('size')))
        if (size < 0).any():
            raise ValueError('Bubble area requires nonnegative sizes.')
        color = _numbers(self.col(s['color'])) if s.get('color') else None
        coords, categories = [], []
        for axis, name in (('x', self.x), ('y', self.y)):
            col = self.col(name)
            mode = s.get(axis+'_type', 'auto')
            if mode not in ('auto','numeric','categorical'):
                raise ValueError('Use auto, numeric or categorical for each bubble axis.')
            present = col.notna() & col.astype('string').str.strip().ne('')
            categorical = mode == 'categorical' or (mode == 'auto' and
                pd.to_numeric(col[present], errors='coerce').isna().any())
            values = (col.astype('string').str.strip().replace('', pd.NA).to_numpy()
                      if categorical else _numbers(col))
            coords.append(values)
            categories.append(categorical)
        valid = self._complete(*coords, size, *([] if color is None else [color]))
        size = size[valid]
        if not size.max():
            raise ValueError('Supply at least one positive bubble size.')
        order = []
        for j, (values, categorical) in enumerate(zip(coords, categories)):
            coords[j] = values[valid]
            if categorical:
                coords[j], labels = pd.factorize(coords[j], sort=False)
                ticks = np.arange(len(labels))
                if j == 0:
                    ax.set_xticks(ticks, labels, rotation=40, ha='right')
                    ax.set_xlim(-.5, len(labels)-.5)
                else:
                    ax.set_yticks(ticks, labels)
                    ax.set_ylim(len(labels)-.5, -.5)
                order.append(tuple(labels))
            else:
                order.append(None)
        diameter = float(s.get('dot_size') or 10)
        if not np.isfinite(diameter) or diameter <= 0:
            raise ValueError('Use a positive maximum bubble diameter.')
        self.bubble_size = size
        self.diameter = diameter
        # Normalize point areas as a group once all panels have been assembled.
        kw = dict(color=self.dot_color) if color is None else dict(c=color[valid], cmap=self.cmap)
        self.bubbles = ax.scatter(*coords, s=size/size.max()*diameter**2, linewidths=0,
                                  rasterized=len(size)>3000, **kw)
        if color is not None:
            self.artist = self.bubbles
            self.color_key = s['color']
        ax.margins(.10)
        ax.set_axisbelow(True)
        ax.grid(color='#DCE6EC', lw=.55)
        self.title = 'Bubble plot'
        self._axes(self.x, self.y)
        self.axis_key = ('bubble', self.x, self.y, tuple(order))
        self.info.update(size_field=s['size'], zero_size=int((size==0).sum()),
                         categorical_x=categories[0], categorical_y=categories[1])

    def draw_map(self):
        m, s = self.meta, self.spec
        self.marker = self.marker or s.get('color') or self.x
        coord = np.column_stack([_numbers(self.col(m[k])) for k in ('x', 'y')])
        factor = float(m.get('um_per_unit') or 0)
        self.units = 'µm' if factor or m.get('units') == 'um' else 'px'
        factor = factor or 1.
        if not np.isfinite(factor) or factor <= 0:
            raise ValueError('Set the spatial scale in µm per unit.')
        vals = self.col(self.marker)
        values = _categories(vals) if self.mode in _CATEGORIES else _numbers(vals)
        roi = _numbers(self.col(s.get('roi'))) if self.mode in (13, 14) else None
        palette = _palette(values, s, self.marker) if self.mode in _CATEGORIES else None
        self.artist, self.legend, self.subtitle = tumorview(
            self.ax, coord * factor, values, self.mode, roi=roi, point_size=self.dot,
            palette=palette, color=self.dot_color, cmap=self.cmap, rasterized=len(coord) > 3000)
        if self.mode in (13, 14):
            self.subtitle += '  ·  ROI ' + s['roi']
        if self.mode in (3, 11):
            self.color_key = 'Local density'
        elif self.mode in (1, 7):
            self.color_key = self.marker
        else:
            self.color_key = self.marker if self.legend else None
        self.title = self.marker
        self.axis_key = ('map', self.units)

    def draw_xy(self):
        ax, s = self.ax, self.spec
        if self.kind == 'embedding':
            self.x, self.y = self.x or 'UMAP1', self.y or 'UMAP2'
            self.log = 'raw'
        x, y = [self.transform(_numbers(self.col(c))) for c in (self.x, self.y)]
        valid = np.isfinite(x) & np.isfinite(y)
        if not valid.any():
            raise ValueError('No complete coordinate pairs.')
        self.info['valid_pairs'] = int(valid.sum())
        color = s.get('color')
        kw = dict(s=self.dot, linewidths=0, alpha=.82, rasterized=len(x) > 3000)
        if self.kind == 'density':
            self.artist = ax.hexbin(x[valid], y[valid], gridsize=64, cmap=self.cmap,
                                    mincnt=1, linewidths=0, rasterized=True)
            self.color_key = 'Cells per bin'
        elif color:
            c = _categories(self.col(color))
            unique = pd.unique(c[~pd.isna(c)])
            if not len(unique):
                raise ValueError(f'No valid {color} values.')
            if c.dtype.kind == 'f' and len(unique) > 20 and color not in ('ClusterID', 'final_topics', 'topics'):
                self.artist = ax.scatter(x, y, c=c, cmap=self.cmap, **kw)
            else:
                mapping = _palette(c, s, color)
                ax.scatter(x, y, c=pd.Series(c).map(mapping).fillna(BASE).to_numpy(), **kw)
                self.legend = [(_label(v), col) for v, col in mapping.items() if v in unique]
            self.color_key = color
        else:
            ax.scatter(x, y, color=self.dot_color, **kw)
        for field, method in [('gate_x', ax.axvline), ('gate_y', ax.axhline)]:
            if s.get(field) not in (None, ''):
                method(self.transform(np.asarray(float(s[field]))), color='#B94626', lw=.95, ls='--')
        ax.set(xlabel=self.axis_label(self.x), ylabel=self.axis_label(self.y))
        self.title = f'{self.x} × {self.y}'
        self.axis_key = ('xy', ax.get_xlabel(), ax.get_ylabel())

    def draw_grouped(self):
        ax, s, kind = self.ax, self.spec, self.kind
        g = self.col(self.group).replace('', np.nan).reset_index(drop=True) if self.group else pd.Series(['All'] * len(self.df))
        if not g.notna().any():
            raise ValueError('No group labels available.')
        if kind == 'heatmap':
            names = s.get('markers') or [self.marker]
            d = pd.DataFrame({c: self.transform(_numbers(self.col(c))) for c in names})
            self.summary = d.groupby(g, observed=True).mean()
            self.summary.index.name = self.group or 'group'
            self.title = 'Mean expression'
            self.matrix(self.summary, 'Mean ' + self.axis_label('x'))
            return
        marker = self.marker if 'marker' in s else (self.x if kind == 'hist' else self.y)
        d = pd.DataFrame({'group':g})
        d['value'] = self.transform(_numbers(self.col(marker))) if marker else 1.
        if not marker and kind != 'bar':
            raise ValueError('Choose a marker for the plot.')
        patient = s.get('patient') if kind in ('bar', 'box') else None
        if patient:
            d['patient'] = self.col(patient).replace('', np.nan).reset_index(drop=True)
            if d.patient.isna().any():
                raise ValueError('Fill all patient IDs before summarizing.')
        d = d.dropna()
        if d.empty:
            raise ValueError('No complete values for this plot.')
        if patient:
            d = d.groupby(['group', 'patient'], observed=True).value.agg('mean' if marker else 'sum').reset_index()
            self.summary = d
            self.subtitle = 'One point per patient within each group'
        grouped = d.groupby('group', observed=True).value
        groups = list(grouped.groups)
        names = [_label(c) for c in groups]
        colors = _palette(np.asarray(groups), s, self.group) if self.group else {'All':self.dot_color}
        vals = [column.to_numpy() for _, column in grouped]
        measure = self.axis_label(marker) if marker else 'Cells'
        if kind == 'hist':
            edges = np.histogram_bin_edges(d.value, bins=50)
            bins = pd.DataFrame({'lower':edges[:-1], 'upper':edges[1:]})
            for label, c, v in zip(names, groups, vals):
                counts = np.histogram(v, bins=edges)[0]
                bins['n_' + label] = counts
                ax.stairs(counts / len(v) * 100, edges, color=colors[c], lw=1.1)
                if self.group:
                    self.legend.append((label, colors[c]))
            self.summary = bins
            self.color_key = self.group
            ax.set(xlabel=measure, ylabel='Cells within group (%)')
            if s.get('gate_x') not in (None, ''):
                ax.axvline(self.transform(np.asarray(float(s['gate_x']))), color='#B94626', lw=.95, ls='--')
            self.axis_key = ('hist', measure)
        else:
            pos = np.arange(len(groups))
            if kind == 'bar':
                values = grouped.mean() if marker or patient else grouped.sum()
                ax.bar(pos, values, width=.68, color=[colors[c] for c in groups])
                if self.summary is None:
                    self.summary = values.reset_index()
                if marker or patient:
                    measure = 'Mean ' + measure
            else:
                result = ax.boxplot(vals, positions=pos, widths=.55, patch_artist=True,
                                    showfliers=not patient, medianprops={'color':_INK},
                                    flierprops={'markersize':1.5, 'rasterized':True})
                for patch, c in zip(result['boxes'], groups):
                    patch.set(facecolor=colors[c], alpha=.6)
            if patient:
                rng = np.random.default_rng(42)
                for i, v in enumerate(vals):
                    ax.scatter(i + rng.uniform(-.19, .19, len(v)), v, s=10, c=_INK,
                               edgecolors='white', linewidths=.35, zorder=4)
            ax.set_xticks(pos, names, rotation=40 if len(pos)>4 or max(map(len,names))>8 else 0)
            ax.set_ylabel(measure)
            self.axis_key = (kind, tuple(names), measure, bool(patient))
        self.title = (marker or 'Cell counts') + (' by ' + self.group if self.group else '')

    def matrix(self, matrix, legend):
        ax = self.ax
        self.artist = ax.imshow(matrix.values, cmap=self.cmap, aspect='auto', interpolation='nearest')
        ax.set_xticks(range(len(matrix.columns)), matrix.columns, rotation=45, ha='right')
        ax.set_yticks(range(len(matrix)), matrix.index)
        ax.tick_params(length=0)
        ax.spines[:].set_visible(False)
        self.color_key = legend

    def draw_topics(self):
        matrix = _weights(self.spec)
        self.data = matrix.reset_index()
        matrix.columns = [c.removeprefix('topic_') for c in matrix.columns]
        if self.kind == 'topics':
            self.title = 'Topic weights'
            self.matrix(matrix, 'Probability')
            self.ax.set_xlabel('Topic')
        else:
            key = str(self.spec.get('topic') or 1).removeprefix('topic_')
            if key not in matrix:
                raise ValueError('Select a valid topic number.')
            self.title = 'Topic ' + key
            self.words = matrix[key]
            self.subtitle = 'Leading features by probability'


def _align(panels):
    """Link limits only for panels using the same variables, units and transform."""
    families = defaultdict(list)
    for p in panels:
        if p.axis_key:
            families[p.axis_key].append(p.ax)
    for axes in families.values():
        if len(axes) > 1:
            for axis in ('x', 'y'):
                limits = np.array([getattr(ax, f'get_{axis}lim')() for ax in axes])
                ends = [limits.min(), limits.max()]
                if limits[0, 0] > limits[0, 1]:
                    ends.reverse()
                for ax in axes:
                    getattr(ax, f'set_{axis}lim')(ends)


def _legend(ax, entries, width_mm, font, shared=False):
    # Bound the number of entries in the key. The CSV retains the complete set.
    max_chars = max(9, round(width_mm * 2.83 / (.57 * font)))
    max_label = min(max_chars - 5, max(len(label) for label, _ in entries))
    cols = max(1, min(len(entries), max_chars // (max_label + 5)))
    cap = min(24, cols * 3)
    entries = list(entries)
    if len(entries) > cap:
        entries = entries[:cap-1] + [(f'+{len(entries) - cap + 1} more', '#A5B1BF')]
    handles = [Line2D([], [], color=c, lw=0, marker='o', markersize=4,
                      label=label if len(label)<=max_label or label.startswith('+') else label[:max_label-1]+'…')
               for label, c in entries]
    kwargs = _legend_position(ax, font, shared)
    ax.legend(handles=handles, ncols=cols, handletextpad=.25, handlelength=.8,
              frameon=False, fontsize='small', columnspacing=.9, borderaxespad=0, **kwargs)


def _legend_position(ax, font, shared=False):
    if shared:
        kwargs = {'loc':'outside lower center'}
    else:
        # Reserve a physical gap under the ticks and axis label, independent of panel height.
        gap = .75 * font
        if ax.axison:
            box = ax.xaxis.get_tightbbox(ax.figure.canvas.get_renderer())
            if box is not None:
                gap += max(0, ax.bbox.ymin - box.ymin) * 72 / ax.figure.dpi
        anchor = mpl.transforms.offset_copy(ax.transAxes, fig=ax.figure, y=-gap, units='points')
        kwargs = {'loc':'upper center', 'bbox_to_anchor':(.5, 0), 'bbox_transform':anchor}
    return kwargs


def _bubble_legends(fig, panels, opts):
    groups = defaultdict(list)
    for i, p in enumerate(panels):
        if p.kind == 'bubble':
            key = (p.spec['size'], p.diameter,
                   None if opts['share_axes'] or opts['shared_legend'] else i)
            groups[key].append(p)
    for (column, diameter, _), group in groups.items():
        maximum = max(p.bubble_size.max() for p in group)
        values = maximum * np.array([.25, .5, 1.])
        handles = [Line2D([], [], color='#597487', lw=0, marker='o', markeredgewidth=0,
                          markersize=diameter*np.sqrt(v/maximum), label=f'{v:.3g}') for v in values]
        shared = opts['shared_legend'] and len(group) == len(panels) and len(group)>1
        for i, p in enumerate(group):
            areas = p.bubble_size / maximum * diameter**2
            p.bubbles.set_sizes(areas)
            p.info.update(area_max_value=maximum, diameter_pt=diameter)
            if not shared or i==0:
                host = fig if shared else p.ax
                host.legend(handles=handles, ncols=3, title='Area by '+column, title_fontsize='small',
                            frameon=False, fontsize='small', handletextpad=.4, columnspacing=1.15,
                            borderaxespad=0, **_legend_position(host, opts['font_size'], shared))


def _volcano_labels(panel):
    """Place high-priority labels after limits and panel sizes are fixed."""
    ax = panel.ax
    occupied = []
    placed = []
    renderer = ax.figure.canvas.get_renderer()
    bounds = ax.bbox
    # Test labels against the actual plotted points in display coordinates.
    px, py = ax.transData.transform(panel.volcano_points).T
    for x, y, name in panel.label_hits:
        sign = -1 if x > 0 else 1
        # Prefer labels facing the plot centre, then try alternate offsets.
        candidates = [(sign*dx, dy) for dy in (6, -7, 17, -18, 28, -29)
                      for dx in (6, -6, 23, -23)]
        for dx, dy in candidates:
            text = ax.annotate(name, (x, y), xytext=(dx, dy), textcoords='offset points',
                               va='center', ha='left' if dx>0 else 'right', fontsize='small',
                               zorder=5, bbox=dict(facecolor='white', edgecolor='none', alpha=.86, pad=.45))
            text.set_in_layout(False)
            box = text.get_window_extent(renderer).padded(2)
            if (bounds.contains(box.x0, box.y0) and bounds.contains(box.x1, box.y1)
                    and not any(box.overlaps(b) for b in occupied)
                    and not ((px >= box.x0) & (px <= box.x1) &
                             (py >= box.y0) & (py <= box.y1)).any()):
                ax.annotate('', (x, y), xytext=(dx,dy), textcoords='offset points',
                            arrowprops=dict(arrowstyle='-', color='#627B90', lw=.55, shrinkB=2.5),
                            zorder=4).set_in_layout(False)
                occupied.append(box)
                placed.append(str(name))
                break
            text.remove()
    panel.info.update(labels=placed, omitted_labels=len(panel.label_hits)-len(placed))


def _decorate(fig, panels, opts, cols):
    if opts['share_axes']:
        _align(panels)
    width = opts['width_mm']
    font = opts['font_size']
    keys = defaultdict(list)
    colors = defaultdict(list)
    for i, p in enumerate(panels):
        ax = p.ax
        title = str(p.info['title'])
        if opts['letters']:
            title = chr(65+i) + '   ' + title
        if p.subtitle:
            title += '\n' + p.subtitle
        title_lines = max(map(len, title.splitlines()), default=1)
        fontsize = min(font * 1.08, width / cols * 4.2 / max(title_lines, 1))
        ax.set_title(title, loc='left', fontsize=max(.75 * font, fontsize), weight='bold', pad=7)
        if p.kind == 'map':
            p.info['bar_um' if p.units == 'µm' else 'bar_px'] = _scale_bar(ax, p.units)
        if p.legend:
            keys[(p.color_key, tuple(p.legend))].append(p)
            p.info['legend'] = p.legend
        if p.artist is not None:
            # Auto-transformed maps may use different transforms on different slides.
            unit = p.subtitle if p.kind=='map' and p.mode in (1, 7) else ''
            key = (p.kind, p.color_key, p.cmap, unit, i if p.kind == 'map' and
                   p.mode in (3,11) or not (opts['share_axes'] or opts['shared_legend']) else None)
            colors[key].append(p)
    for (_, entries), group in keys.items():
        if len(group) > 1 and len(keys) == 1 and opts['shared_legend']:
            _legend(fig, entries, width, font, True)
        else:
            for p in group:
                _legend(p.ax, entries, width / cols, font)
    _bubble_legends(fig, panels, opts)
    for group in colors.values():
        lo = min(p.artist.get_clim()[0] for p in group)
        hi = max(p.artist.get_clim()[1] for p in group)
        for p in group:
            p.artist.set_clim(lo, hi)
        for subset in ([group] if opts['shared_legend'] else [[p] for p in group]):
            p = subset[0]
            cb = fig.colorbar(p.artist, ax=[q.ax for q in subset], pad=.04,
                              shrink=.76, aspect=23, format='%.3g')
            cb.ax.tick_params(labelsize='x-small', length=2)
            cb.outline.set_visible(False)
            cb.set_label(p.color_key, fontsize='small')
    fig.canvas.draw()
    for p in panels:
        if p.kind == 'volcano':
            _volcano_labels(p)
        if p.words is not None:
            _word_cloud(p.ax, p.words, p.cmap)
        if p.artist is not None:
            p.info['color_range'] = list(p.artist.get_clim())
            p.info['colormap'] = p.cmap
        p.info['xlim'] = list(p.ax.get_xlim())
        p.info['ylim'] = list(p.ax.get_ylim())


def export_figure(panels, style, out_dir, stem='figure'):
    """Render (dataframe, section metadata, plot specification) tuples to files.

    The returned paths include the settings JSON and, if requested, a source
    CSV per panel plus any derived summary tables. Input tables are never edited.
    """
    panels = list(panels)
    if not 1 <= len(panels) <= 26:
        raise ValueError('A figure needs 1 to 26 panels.')
    if not re.fullmatch(r'[^/\\:*?"<>|\x00-\x1F]+', stem) or stem.strip('.') == '':
        raise ValueError('Use a plain filename for the figure.')
    opts = {**_DEFAULTS, **style}
    formats = list(dict.fromkeys(str(f).lower() for f in opts['formats']))
    if not formats or set(formats) - {'pdf', 'png', 'jpg'}:
        raise ValueError('Choose PDF, PNG or JPG.')
    width, height, font = (float(opts[k]) for k in ('width_mm', 'height_mm', 'font_size'))
    dpi, cols = int(opts['dpi']), min(len(panels), int(opts['cols']))
    if not (25 <= width <= 600 and 25 <= height <= 600 and 4 <= font <= 32
            and 1 <= cols and 72 <= dpi <= 600):
        raise ValueError('Check width, height, font size, columns and resolution.')
    if width * height * (dpi/25.4)**2 > 65_000_000:
        raise ValueError('Choose a smaller canvas or lower DPI for this figure.')
    opts.update(width_mm=width, height_mm=height, font_size=font, dpi=dpi, cols=cols, formats=formats)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    def target(suffix):
        path = out / (stem + suffix)
        paths.append(path)
        return path

    rc = {'font.size':font, 'pdf.fonttype':42, 'text.parse_math':False,
          'axes.spines.top':False, 'axes.spines.right':False, 'axes.edgecolor':'#748395',
          'axes.linewidth':.65, 'xtick.labelsize':'small', 'ytick.labelsize':'small',
          'xtick.color':_INK, 'ytick.color':_INK, 'savefig.bbox':None}
    with _LOCK, mpl.rc_context(rc):
        fig = Figure(figsize=(width/25.4, height/25.4), layout='constrained')
        FigureCanvasAgg(fig)
        rows = math.ceil(len(panels) / cols)
        rendered = []
        try:
            for i, (df, meta, spec) in enumerate(panels):
                ax = fig.add_subplot(rows, cols, i+1)
                p = _Panel(ax, df, meta, spec)
                p.draw()
                rendered.append(p)
            _decorate(fig, rendered, opts, cols)
            # Freeze the measured layout so every output format uses identical positions.
            fig.set_layout_engine('none')
            for fmt in formats:
                alpha = fmt != 'jpg' and bool(opts['transparent'])
                extra = {'pil_kwargs':dict(quality=96, subsampling=0)} if fmt == 'jpg' else {}
                fig.savefig(target('.'+fmt), format=fmt, dpi=dpi, transparent=alpha,
                            facecolor='none' if alpha else 'white', **extra)
            if opts['source_data']:
                for i, p in enumerate(rendered):
                    base = '-' + chr(65 + i)
                    path = target(base + '.csv')
                    p.info['source_file'] = path.name
                    p.data.to_csv(path, index=False)
                    if p.summary is not None:
                        path = target(base + '-summary.csv')
                        p.info['summary_file'] = path.name
                        p.summary.to_csv(path, index=p.kind == 'heatmap')
            doc = dict(version=1, style=opts, panels=[p.info for p in rendered],
                       matplotlib=mpl.__version__)
            target('.json').write_text(json.dumps(doc, indent=2, ensure_ascii=False, allow_nan=False,
                default=lambda v: v.item() if isinstance(v, np.generic) else str(v)), encoding='utf8')
        finally:
            fig.clear()
    return paths
