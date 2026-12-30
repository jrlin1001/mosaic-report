"""Cohort PDF and print figures, using the same result rows as the CSV export.

Only display labels, aggregate counts, derived measurements and curated narrative
belong in the renderer. The coded patient table and input manifests are never
embedded. Each page is drawn once, then saved to the PDF and the preview.
"""
from collections import defaultdict
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import matplotlib as mpl
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from matplotlib.textpath import TextToPath
import numpy as np

from figures import _LOCK


_INK, _MUTED, _GRID = '#122D41', '#415D6F', '#D3DFE2'
_TEAL, _PURPLE, _PALE = '#006E67', '#5750A1', '#F1F6F7'
_CMAP = mpl.colors.LinearSegmentedColormap.from_list('effect', [_PURPLE, '#F1F4F5', _TEAL])
_TITLES = {'gate': 'Marker positivity', 'double': 'Co-expression',
           'mean': 'Mean measurements', 'topic': 'Spatial topics',
           'ifm': 'Immune scores', 'pair': 'Directional proximity', 'graph': 'Graph enrichment'}
_SCOPES = {'Whole': 'Whole tissue', 'InsideROI': 'Inside ROI', 'OutsideROI': 'Outside ROI',
           'CT': 'Tumor center', 'IM': 'Invasive margin'}
_PCT = {'gate', 'double', 'topic'}
_WIDTH, _HEIGHT = 612, 792
_L, _R = 40, 572


def _chunks(seq, count):
    for i in range(0, len(seq), count):
        yield seq[i:i+count]


def _feature(r):
    return r['feature'].partition(':')[-1]


def _kind(r):
    return r['feature'].partition(':')[0]


def _scope(name):
    return _SCOPES.get(name, name)


def _num(x, *, percentage=False):
    if x is None:
        return '–'
    # A difference between two percentages can retain machine roundoff.
    # Keep original-scale measurements (and all exported values) untouched.
    if percentage and abs(x) < 1e-12:
        return '0.00'
    return f'{x:.2g}' if abs(x) >= 1e3 or 0 < abs(x) < .01 else f'{x:.2f}'


def _q(x):
    return ('–' if x is None else '<.001' if x < .001 else f'{x:.3f}')


def _limit(data):
    """Symmetric effect bound, shared by all panels in a family."""
    peak = max([abs(x) for x in data if x is not None] or [0]) or 1
    magnitude = 10.0 ** np.floor(np.log10(peak))
    return np.ceil(peak / magnitude * 2) * magnitude / 2


def _short(s, w, size, bold=False):
    # Mechanical truncation is only for plot labels. CSV rows keep the full key.
    s = ' '.join(str(s).split())
    if _measure(s, size, bold) <= w:
        return s
    left, right = 0, len(s)
    while left < right:
        mid = (left+right+1)//2
        if _measure(s[:mid]+'…', size, bold) < w:
            left = mid
        else:
            right = mid-1
    return s[:left]+'…'


@lru_cache(maxsize=2048)
def _measure(s, size, bold):
    font = FontProperties(family='DejaVu Sans',size=size, weight='bold' if bold else 'normal')
    return TextToPath().get_text_width_height_descent(s, font, ismath=False)[0]


def _wrap(s, w, size=10):
    line = ''
    for word in str(s).split():
        if line and _measure(line+' '+word, size, False) > w:
            yield line
            line = ''
        while _measure(word, size, False) > w:
            n = max(1, len(_short(word, w, size))-1)
            yield word[:n]
            word = word[n:]
        line = (line+' '+word).strip()
    if line:
        yield line


class _Page:
    """Letter paper. All positions are points from the upper left."""
    def __init__(self, section, title, sub):
        self.heading=title
        self.fig = Figure(figsize=(_WIDTH/72, _HEIGHT/72), facecolor='white')
        FigureCanvasAgg(self.fig)
        self.box(40, 27, 6, 6, _INK)
        self.box(48, 27, 6, 6, _TEAL)
        self.box(40, 35, 6, 6, _PURPLE)
        self.box(48, 35, 6, 6, '#74CBB9')
        self.text(62, 38, 'Mosaic Report', 11, bold=True)
        self.text(_R, 38, section.upper(), 8, _TEAL, True, 'right', 350)
        self.line(_L, 52, _R, 52)
        self.text(_L, 91, title, 20, bold=True, width=532, family='DejaVu Serif')
        self.paragraph(115, sub, size=10.1)

    def text(self, x, y, s, size=10, col=_INK, bold=False, align='left', width=None,
             family='DejaVu Sans'):
        label = _short(s, width, size, bold) if width else str(s)
        self.fig.text(x/_WIDTH, 1-y/_HEIGHT, label, size=size, color=col, ha=align,
                      weight='bold' if bold else 'normal', family=family, parse_math=False)

    def paragraph(self, y, s, size=10, x=_L, w=532):
        for line in _wrap(s, w, size):
            self.text(x, y, line, size, _MUTED)
            y += size*1.43
        return y

    def line(self, x, y, x2, y2, color=_GRID, lw=.7):
        self.fig.add_artist(Line2D([x/_WIDTH, x2/_WIDTH], [1-y/_HEIGHT, 1-y2/_HEIGHT],
                                   color=color, lw=lw, transform=self.fig.transFigure, zorder=0))

    def box(self, x, y, w, h, color=_PALE):
        self.fig.add_artist(Rectangle((x/_WIDTH, 1-(y+h)/_HEIGHT), w/_WIDTH, h/_HEIGHT,
                                      facecolor=color, edgecolor='none', zorder=-1))

    def axes(self, x, y, w, h):
        ax = self.fig.add_axes([x/_WIDTH, 1-(y+h)/_HEIGHT, w/_WIDTH, h/_HEIGHT])
        ax.patch.set_alpha(0)
        ax.tick_params(labelsize=8, colors=_MUTED, length=0, pad=5)
        ax.spines[:].set_visible(False)
        return ax

    def table(self, top, headers, widths, rows, dy=24):
        self.box(_L, top, sum(widths), dy, _INK)
        for i, vals in enumerate([headers, *rows]):
            y = top+i*dy
            if i and i % 2 == 0:
                self.box(_L, y, sum(widths), dy)
            x = _L
            for j, (s, w) in enumerate(zip(vals, widths)):
                self.text(x+(8 if not j else w-8), y+dy/2+3.2, s, 9 if i else 8.5,
                          _INK if i else 'white', not i or not j, 'left' if not j else 'right', w-16)
                x += w
        self.line(_L, y+dy, _R, y+dy)
        return y+dy

    def footer(self, i, today, primary):
        self.line(_L, 742, _R, 742)
        y=760
        if getattr(self,'caption',''):
            for j,text in enumerate(_wrap(self.caption,532,8)):
                self.text(_L,754+j*10,text,8,_INK)
            y=780
        self.text(_L, y, f'Research use    /    {today}    /    Primary set    {primary}', 8,
                  _MUTED, width=458)
        self.text(_R, y, f'{i:02}', 9, _TEAL, True, 'right')


def _overview(report, rows):
    descriptive = report['mode']=='descriptive'
    counts = report.get('counts', [])
    groups = 'Descriptive summary' if descriptive else (
        'Matched visits' if report['mode']=='paired' else 'Independent groups')
    a, b = _labels(report)
    for ix, part in enumerate(_chunks(counts, 5) if counts else [[]]):
        page = _Page('Cohort overview', 'Cohort profile' if descriptive else 'Cohort comparison',
                     groups + ('.' if descriptive else f'    /    {a} versus {b}.') +
                     ' Each comparison uses the patients with eligible measurements for that feature.')
        y = page.table(161, ['Group or visit', 'Patients', 'Samples', 'Slides', 'Cells'],
                       [172, 81, 80, 76, 123],
                       [[c['group'], *[f'{c[k]:,}' for k in ('patients','samples','slides','cells')]]
                        for c in part])
        if not ix:
            page.text(_L, y+38, 'Selected measurements', 13, bold=True)
            y = page.paragraph(y+59, 'First eligible measurement in each family, in report order. '
                               'These examples are exploratory. See results.csv for all comparisons.'
                               if not descriptive else 'First available measurement in each family. Values are means '
                               'of patient summaries. See results.csv for all measurements.', size=9.6)
            selected = []
            for kind, title in _TITLES.items():
                candidates = [r for r in rows if _kind(r)==kind and
                              r.get('a' if descriptive else 'effect') is not None]
                if not candidates:
                    continue
                r = candidates[0]
                units = ('%' if descriptive else ' pp') if kind in _PCT else ''
                selected.append([title, _feature(r), _scope(r['scope']),
                                 _num(r['a' if descriptive else 'effect'], percentage=kind in _PCT)+units, _q(r.get('q'))])
            if selected:
                y = page.table(y+8, ['Family','Measurement','Region','Mean' if descriptive else 'Difference','BH q'],
                               [137,142,105,90,58],selected,22)
            else:
                y = page.paragraph(y+12, 'No estimates are available for this selection. Review eligibility and missing values.')
            if not descriptive:
                y = page.paragraph(y+23, f'Differences are {a} minus {b}. Fractions use percentage points (pp). '
                               'Other measurements retain their own units. BH q denotes the adjusted p value.', size=9.4)
            for label, messages in [('Change', report.get('changes')), ('Review', report.get('warnings'))]:
                if messages and y<624:
                    y += 17
                    page.text(_L, y, label, 9.4, _TEAL, True)
                    page.text(94, y, messages[0], 9.4, _MUTED, width=476)
                    y += 6
            page.line(_L, 657, _R, 657)
            page.text(_L, 678, 'Before sharing', 10.5, _TEAL, True)
            page.paragraph(696, 'Review small groups, feature names and unlabeled patient points for disclosure risk. '
                           'Keep detailed analytical tables separate from this report.', size=9.6)
        yield page


def _qc(report):
    regions = report.get('regions', [])
    batches = report.get('batches') or []
    warnings = report.get('warnings', [])
    tables = [('Region coverage', ['Region','Slides','Cells'], [305,98,129],
               [[_scope(r['scope']), f"{r['slides']:,}", f"{r['cells']:,}"] for r in regions]),
              ('Batch balance', ['Batch','Group','Slides','Cells'], [150,170,90,122],
               [[b['batch'], b['group'], f"{b['slides']:,}", f"{b['cells']:,}"] for b in batches])]
    def new():
        return _Page('Quality checks', 'Regions and eligibility',
                     'Counts describe coverage. Whole tissue can include the same cells as individual regions. '
                     'Do not add these totals together.')
    page = new()
    y = 162
    for title, headers, widths, body in tables:
        for chunk in _chunks(body, 19):
            if y+24*len(chunk)+56>720:
                yield page
                page, y = new(), 162
            page.text(_L, y, title, 12, bold=True)
            y = page.table(y+12, headers, widths, chunk)+37
    notes = list(warnings) or ['No automated eligibility warnings. Confirm that key specimens and gates were included.']
    selected = [r for r in report['results'] if r['set']==report['primary']]
    if selected:
        families = [_TITLES[k]+' ('+str(len(keys))+')' for k in _TITLES
                    if (keys := {r['feature'] for r in selected if _kind(r)==k})]
        notes.insert(0,'Distinct features in the selected panel by family. '+', '.join(families)+'.')
        field = 'a' if report['mode']=='descriptive' else 'effect'
        missing = sum(r.get(field) is None for r in selected)
        if missing:
            notes.insert(1, f'{missing:,} of {len(selected):,} feature and region combinations lack an estimate.')
    yield from _notes(page, y, 'Review before interpretation', notes, new)


def _notes(page, y, title, lines, new):
    if y>662:
        yield page
        page, y = new(), 162
    page.text(_L, y, title, 12, bold=True)
    y += 24
    for i, s in enumerate(lines, 1):
        for j, text in enumerate(_wrap(s, 494, 9.9)):
            if y>719:
                yield page
                page, y = new(), 162
                page.text(_L, y, title+' continued', 12, bold=True)
                y += 24
            if j == 0:
                page.text(_L, y, f'{i:02}', 9, _TEAL, True)
            page.text(72, y, text, 9.9, _MUTED)
            y += 14
        y += 9
    yield page


def _labels(report):
    return tuple(_short(report.get(k) or k.upper(), 95, 10) for k in ('a','b'))


def _dots(page, report, examples, y, available):
    """Plot anonymous patient points. Do not link visits by array position."""
    if not examples:
        return
    names = _labels(report)
    descriptive = report['mode']=='descriptive'
    page.text(_L, y, 'Patient measurements', 11.5, bold=True)
    n = len(examples)
    width = 532/n
    for j, row in enumerate(examples):
        x = _L+j*width
        page.text(x, y+20, _feature(row).replace('|',' / '), 9.1, _INK, True, width=width-12)
        units = ' (%)' if _kind(row) in _PCT else ''
        page.text(x, y+34, _scope(row['scope'])+units, 8.4, _MUTED, width=width-12)
        h = min(115, available-62)
        ax = page.axes(x+42, y+44, width-54, h)
        for k, key in enumerate(['values_a'] if descriptive else ['values_a','values_b']):
            yy = 0 if descriptive else 1-k
            v = np.asarray(row.get(key) or [], dtype=float)
            if not v.size:
                continue
            spread = (np.arange(v.size)*.61803398875)%1-.5 if v.size>1 else np.zeros(1)
            ax.scatter(v, yy+spread*.34, color=[_TEAL, _PURPLE][k], s=16,
                       alpha=.66, linewidth=0, rasterized=v.size>300)
            ax.plot(np.repeat(np.mean(v),2), [yy-.29, yy+.29], color=_INK, linewidth=1.45)
        labels = [_short(name, 35, 8) for name in names]
        ax.set_yticks([0] if descriptive else [1,0],labels[:1] if descriptive else labels)
        ax.set_ylim(-.45,.45 if descriptive else 1.45)
        if _kind(row)=='ifm':
            ax.set_xticks(range(5))
            ax.set_xlim(-.25,4.25)
        else:
            ax.xaxis.set_major_locator(mpl.ticker.MaxNLocator(3))
            ax.margins(x=.12)
        ax.xaxis.set_major_formatter(mpl.ticker.StrMethodFormatter('{x:.3g}'))
        ax.grid(axis='x', color=_GRID, lw=.65)
        ax.set_axisbelow(True)


def _forests(report, rows, kind):
    by = {(r['feature'],r['scope']):r for r in rows}
    features = list(dict.fromkeys(r['feature'] for r in rows))
    scopes = list(dict.fromkeys(r['scope'] for r in rows))
    descriptive = report['mode']=='descriptive'
    a,b = _labels(report)
    unit = ('percent' if descriptive else 'percentage points') if kind in _PCT else (
        'score units' if kind=='ifm' else 'measurement units')
    keys = ['a'] if descriptive else ['effect','low','high']
    bound = _limit(r.get(k) for r in rows for k in keys)
    limits = (0,bound) if descriptive and all((r.get('a') or 0)>=0 for r in rows) else (-bound,bound)
    for ss in _chunks(scopes, 3):
        relevant = [f for f in features if any((f,s) in by for s in ss)]
        for ff in _chunks(relevant, 17):
            desc = f'Patient mean in {unit}.' if descriptive else (
                f'{a} minus {b} in {unit}. Whiskers show 95% patient bootstrap intervals. '
                'The vertical reference marks zero.')
            page = _Page('Primary analysis' if kind not in ('ifm','topic') else 'Research prototype',
                         _TITLES[kind], desc)
            w = 410/len(ss)
            dy = min(35, 334/len(ff))
            top, bottom = 180, 180+len(ff)*dy
            for i, f in enumerate(ff):
                if i % 2:
                    page.box(_L, top+i*dy, 532, dy)
                page.text(_L+4, top+(i+.5)*dy+3, f.partition(':')[-1], 9.1, _INK, True, width=112)
            for j,s in enumerate(ss):
                x = 162+j*w
                page.text(x+w/2, 154, _scope(s), 10, _TEAL, True, 'center', w-5)
                numw = 38 if descriptive else (73 if len(ss)<3 else 37)
                axisw = w-numw-12
                page.text(x+axisw+6,170,'Mean' if descriptive else 'Effect',8,_MUTED)
                if numw>50:
                    page.text(x+w-7,170,'BH q',8,_MUTED,False,'right')
                ax = page.axes(x,top,axisw,bottom-top)
                ax.set(xlim=limits, ylim=(len(ff)-.5,-.5), yticks=[])
                ax.set_xticks(sorted(set([*limits,0])))
                ax.xaxis.set_major_formatter(mpl.ticker.StrMethodFormatter('{x:.3g}'))
                ax.axvline(0,color=_MUTED,lw=.8)
                for i,f in enumerate(ff):
                    row = by.get((f,s),{})
                    effect = row.get('a' if descriptive else 'effect')
                    low,high = row.get('low'),row.get('high')
                    if effect is not None:
                        col = _TEAL if effect>=0 else _PURPLE
                        if low is not None and high is not None and not descriptive:
                            ax.plot([low,high], [i,i], '|-', markersize=4, lw=1.2, color=col)
                        ax.plot([effect],[i],'o',ms=4.4,color=col,clip_on=False)
                    y = top+(i+.5)*dy+3
                    page.text(x+axisw+6,y,_num(effect, percentage=kind in _PCT),8.4,width=34)
                    if numw>50:
                        page.text(x+w-7,y,_q(row.get('q')),8.2,_MUTED,False,'right')
            page.line(_L,bottom,_R,bottom)
            candidates = [by[(f,s)] for s in ss for f in ff if (f,s) in by and
                          (by[(f,s)].get('values_a') or by[(f,s)].get('values_b'))]
            _dots(page,report,candidates[:3],bottom+45,687-bottom-45)
            caption = 'Dots show individual patient values. Black ticks show group means. ' if candidates else ''
            if kind=='ifm':
                if len(candidates) <= 3 and len(ss)==1 and bottom<300:
                    table = []
                    for r in candidates:
                        for key, name in [('a',a)] if descriptive else [('a',a),('b',b)]:
                            table.append([_feature(r),name,str(r['n'+key]),_num(r[key])])
                    if table:
                        page.text(_L, 498, 'Eligible patients and mean scores', 11.5, bold=True)
                        page.table(512,['Model','Group or visit','Patients','Mean'],[150,174,104,104],table,22)
                caption += 'Scores range from 0 to 4. Interpret as exploratory research features only.'
            elif kind=='double':
                caption += 'Both gates apply to the same cell. A joint fraction differs from a conditional frequency.'
            elif kind=='topic':
                caption += 'Fractions use assigned cells. Only compare topics from the same fitted model.'
            elif kind=='gate':
                caption += 'Fractions use eligible cells within the indicated region. See the table for sample sizes.'
            else:
                caption += 'A dash indicates an unavailable estimate. See the results table for sample sizes.'
            page.paragraph(703,caption,size=9)
            yield page


def _matrix(page, labels_x, labels_y):
    ax = page.axes(126, 209, 420, 292)
    ax.set_xlim(-.5, len(labels_x)-.5)
    ax.set_ylim(len(labels_y)-.5, -.5)
    ax.set_xticks(range(len(labels_x)), [_short(k, 53, 8) for k in labels_x], rotation=54, ha='left')
    ax.xaxis.tick_top()
    ax.set_yticks(range(len(labels_y)), [_short(k, 77, 8) for k in labels_y])
    return ax


def _color_key(page, cmap, left, right, middle=''):
    ax = page.axes(126,515,172,7)
    ax.imshow([np.linspace(0,1,100)], aspect='auto', cmap=cmap)
    ax.axis('off')
    for x, t in [(126,left),(212,middle),(298,right)]:
        page.text(x,536,t,8,_MUTED,align='center')


def _weights(weights):
    matrix = np.array(weights['matrix'], dtype=float)
    markers = weights['markers']
    if (matrix.ndim!=2 or len(markers)!=matrix.shape[0] or not matrix.size or
            not np.isfinite(matrix).all() or np.any(matrix<0)):
        raise ValueError('Use nonnegative weights with one row per marker.')
    cmap = mpl.colors.LinearSegmentedColormap.from_list('loading', ['#F3F8F8','#56B8AD','#12334B'])
    peak = matrix.max() or 1
    for yy in _chunks(list(range(len(markers))), 22):
        for xx in _chunks(list(range(matrix.shape[1])), 21):
            page = _Page('Research prototype    /    Spatial LDA','Topic weights',
                         'Each column describes one spatial topic. Darker squares mark larger weights. '
                         'A common scale is used for every block of the model.')
            ax = _matrix(page,[f'T{i+1}' for i in xx],[markers[i] for i in yy])
            ax.pcolormesh(np.arange(len(xx)+1)-.5, np.arange(len(yy)+1)-.5, matrix[np.ix_(yy,xx)],
                          cmap=cmap, vmin=0, vmax=peak, edgecolors='white', linewidth=.55)
            _color_key(page,cmap,'0',_num(peak))
            page.text(318,522,'Marker weight within topic',9,_MUTED)
            page.text(_L,582,'Reading the model',12,bold=True)
            page.paragraph(608,'Topic weights show the model’s marker composition. Topic abundance is measured '
                           'separately using cells assigned to each topic. Topic numbers only align between '
                           'sections scored with the same fitted model and ordered marker panel.')
            yield page


def _interactions(report, rows, kind):
    directional = kind=='pair'
    title = _TITLES[kind]
    descriptive = report['mode']=='descriptive'
    field = 'a' if descriptive else 'effect'
    bound = _limit(r.get(field) for r in rows)
    a,b = _labels(report)
    desc = ('Rows are reference gates and columns are query gates. Reversing the pair can change the score.'
            if directional else 'Pairs are unordered. Enrichment of 1 matches the within-section permutation '
            'expectation. A group difference of 0 indicates equal means.')
    for scope in dict.fromkeys(r['scope'] for r in rows):
        pairs = {_feature(r):r for r in rows if r['scope']==scope}
        labels = sorted({k for pair in pairs for k in pair.split('|')})
        for yy in _chunks(labels, 21):
            for xx in _chunks(labels, 21):
                block = [(i,j,pairs[x+'|'+y]) for i,x in enumerate(yy) for j,y in enumerate(xx)
                         if x+'|'+y in pairs]
                if not block:
                    continue
                page = _Page('Cell interactions    /    '+_scope(scope), title, desc)
                ax = _matrix(page,xx,yy)
                ax.set_axisbelow(True)
                ax.grid(color=_GRID,linewidth=.4)
                colors = mpl.colormaps['BuGn'] if descriptive else _CMAP
                minimum = 0 if descriptive else -bound
                def size(q):
                    # Area reflects the transformed adjusted p with a small floor for q=1.
                    return 43 if descriptive else 8+30*min(-np.log10(max(q,1e-3)),3)
                vals = [(i,j,r) for i,j,r in block if r.get(field) is not None]
                if vals:
                    ax.scatter([j for i,j,r in vals],[i for i,j,r in vals],
                               s=[size(r.get('q')) if r.get('q') is not None or descriptive else 36
                                  for i,j,r in vals],
                               c=[r[field] for i,j,r in vals],cmap=colors,vmin=minimum,vmax=bound,
                               edgecolors=_MUTED,lw=.4)
                    for i,j,r in vals:
                        if not descriptive and r.get('q') is None:
                            ax.plot(j,i,'x',ms=4.3,color=_INK,mew=.7)
                _color_key(page,colors,_num(minimum),_num(bound),'' if descriptive else '0')
                if descriptive:
                    page.text(330,523,'Mean patient score',9.1,_INK,True)
                else:
                    legend = page.axes(346,509,204,26)
                    legend.set(xlim=(0,3),ylim=(-1,1))
                    legend.axis('off')
                    for j,q in enumerate([.5,.05,.001]):
                        legend.scatter(j+.16,0,s=size(q),c=_MUTED)
                        legend.text(j+.32,0,f'q={q:g}',va='center',fontsize=8,color=_INK)
                details = ('Color shows the mean score.' if descriptive else
                    f'Color shows {a} minus {b}. Area grows with −log10(q), capped at 3. A cross means '
                    'no patient test. Blank cells have no estimate.')
                page.paragraph(562,details,size=9.1)
                candidates = sorted((r for i,j,r in vals if r.get('values_a') or r.get('values_b')),
                                    key=lambda r: (r.get('q') is None,r.get('q'),-abs(r[field])))
                _dots(page,report,candidates[:3],607,113)
                if candidates:
                    page.text(_L,731,'Dots show individual patient scores. Black ticks show group means.',8.7,_MUTED)
                yield page


def _sensitivity(report):
    grouped = defaultdict(dict)
    for row in report['results']:
        grouped[row['scope'],row['feature']][row['set']] = row
    descriptive = report['mode']=='descriptive'
    key = 'a' if descriptive else 'effect'
    primary = report['primary']
    alternatives = list(dict.fromkeys(r['set'] for r in report['results'] if r['set']!=primary))
    for others in _chunks(alternatives, 3):
        sets = [primary, *others]
        differences = []
        for (scope,feature), data in grouped.items():
            values = [data.get(s,{}).get(key) for s in sets]
            measured = [v for v in values if v is not None]
            if len(measured)<2:
                continue
            flip = not descriptive and min(measured)<0<max(measured)
            differences.append((flip, scope, feature, values))
        differences.sort(key=lambda x: not x[0])
        page = _Page('Sensitivity', 'Source comparison',
                     'Pooled and source-specific summaries may share patients. These comparisons assess '
                     'stability across analysis sets. They are not independent validation.')
        page.text(_L,167,'Patient means by source' if descriptive else 'Patient differences by source',
                  12,bold=True)
        page.paragraph(189, f'{len(differences):,} measurements have estimates in at least two displayed sets. '
                       + ('' if descriptive else f'{sum(x[0] for x in differences):,} change sign. '
                          'An asterisk marks a change across zero.'), size=9.4)
        table = [[('* ' if flip else '')+feat.partition(':')[-1],_scope(scope),*map(_num,values)]
                 for flip,scope,feat,values in differences[:18]]
        page.table(223, ['Measurement','Region',*sets], [145,95,*([292/len(sets)]*len(sets))],table,23)
        page.paragraph(691, 'The primary set is first. The table displays up to 18 rows, with direction changes '
                       'first. See the complete source table for the remaining results.', size=9.5)
        yield page


def _volcano(rows, kind):
    eligible = [r for r in rows if r.get('q') is not None and r.get('effect') is not None]
    if not eligible:
        return
    page = _Page('Appendix    /    Volcano plot',_TITLES[kind],
                 'Each point is one feature within one region. The dashed line marks BH q = 0.05. '
                 'Values smaller than 10⁻¹² are drawn at 12.')
    ax = page.axes(95,177,455,318)
    ax.grid(color=_GRID,lw=.6)
    ax.set_axisbelow(True)
    ax.axvline(0,color=_MUTED,lw=1)
    ax.axhline(-np.log10(.05),color=_MUTED,lw=1,ls='--')
    ax.set_ylabel('−log10(BH q)',color=_INK,fontsize=9)
    ax.set_xlabel('Difference in percentage points' if kind in _PCT else 'Difference in original units',
                  color=_INK,fontsize=9,labelpad=8)
    for scope, color in zip(dict.fromkeys(r['scope'] for r in eligible),
                            [_TEAL,_PURPLE,'#A05D1D','#588397','#AB527C','#76963D']):
        subset = [r for r in eligible if r['scope']==scope]
        ax.scatter([r['effect'] for r in subset],[-np.log10(max(r['q'],1e-12)) for r in subset],
                   s=24,alpha=.72,c=color,label=_scope(scope),lw=0,rasterized=len(subset)>1000)
    ax.legend(loc='lower left',bbox_to_anchor=(0,1.01),ncol=4,fontsize=8,frameon=False)
    ax.set_ylim(bottom=-.07)
    page.text(_L,571,'Smallest adjusted p values',11,bold=True)
    page.table(586,['Measurement','Region','Difference','Raw p','BH q'],[162,122,98,75,75],
               [[_feature(r),_scope(r['scope']),_num(r['effect'], percentage=_kind(r) in _PCT),_q(r['p']),_q(r['q'])]
                for r in sorted(eligible,key=lambda r:r['q'])[:5]],22)
    yield page


def _groups(report):
    from itertools import chain
    rows=[r for r in report["results"] if r["set"]==report["primary"]]
    yield "overview","Cohort overview",_overview(report,rows)
    if report.get("update"):
        import update_report
        yield "update", "Cohort update", update_report.pages(report)
    yield "qc","Regions and QC",_qc(report)
    if report.get("regional"):
        import regional_pdf
        yield from regional_pdf.groups(report)
    for kind,title in _TITLES.items():
        subset=[r for r in rows if _kind(r)==kind]
        weights=_weights(report["weights"]) if kind=="topic" and report.get("weights") else ()
        charts=(_interactions if kind in ("graph","pair") else _forests)(report,subset,kind)
        # A short report needs patient estimates before model loadings.
        abbreviated=report.get("_publication", {}).get("format") in ("executive","scientific")
        yield kind,title,chain(charts,weights) if abbreviated else chain(weights,charts)
    yield "sources","Source comparison",_sensitivity(report)
    if report.get("volcano"):
        yield "volcano","Volcano plots",chain.from_iterable(
            _volcano([r for r in rows if _kind(r)==kind],kind) for kind in _TITLES)
    if report.get("changes") or report.get("methods"):
        def new():
            return _Page("Appendix","Analysis methods",
                         "Keep the study settings and analytical tables with this run to reproduce the comparisons.")
        changes=["Since the previous run. "+s for s in report.get("changes",[])]
        yield "methods","Analysis methods",_notes(new(),162,"Run details",changes+report.get("methods",[]),new)


def _pages(report):
    """Apply the same section order, captions and exclusions to PDF and previews."""
    groups=report.get("_profile") or _groups(report)
    parts={k:(name,pages) for k,name,pages in groups}
    end=parts.pop("methods",None)
    for block in report.get("_analyses",[]):
        parts[block["key"]]=(block["title"],block["pages"])
    if end:parts["methods"]=end
    if report.get("_publication"):
        from publication import compose
        yield from compose(report, parts)
        return
    layout=report.get("_layout",{})
    order=list(dict.fromkeys([*layout,*parts]))
    # An update may introduce panels that did not exist when the outline
    # was saved. Keep every explicitly positioned section in its prior order.
    for key, after in (("update","overview"), ("regional_volcano","regional_heatmap")):
        if key in parts and key not in layout and after in order:
            order.remove(key)
            order.insert(order.index(after)+1, key)
    outline=report["_outline"]=[]
    count=0
    for key in order:
        if key not in parts:continue
        title,pages=parts[key]
        rule=layout.get(key,{})
        caption=rule.get("caption","")
        visible=rule.get("visible",True)
        start=count
        exists=False
        for page in pages:
            exists=True
            if not visible:
                page.fig.clear()
                continue
            page.caption=caption if start==count else ""
            count+=1
            yield page
        if exists:
            outline.append(dict(key=key,title=title,visible=visible,caption=caption,start=start,pages=count-start))
    if not count:raise ValueError("Include at least one section in the report.")


def render(report, folder, figures=False):
    """Write report.pdf, numbered PNG previews, and optional standalone plates."""
    folder = Path(folder)
    folder.mkdir(exist_ok=True,parents=True)
    if figures:
        (folder/'figures').mkdir(exist_ok=True)
    pub = report.get("_publication")
    title = pub["title"] if pub else report.get('_name','Cohort analysis')
    metadata = dict(Title='Mosaic Report | '+title, Creator='Mosaic Report')
    if pub:
        metadata['Subject'] = pub["format"].title() + ' report for research use'
    today = datetime.now(timezone.utc).strftime('%Y-%m-%d UTC')
    style = {'pdf.fonttype':42, 'font.family':'DejaVu Sans', 'text.parse_math':False,
             'axes.unicode_minus':True, 'savefig.facecolor':'white'}
    previews = []
    with _LOCK, mpl.rc_context(style), PdfPages(folder/'report.pdf',metadata=metadata) as pdf:
        for i,page in enumerate(_pages(report),1):
            try:
                if figures and (pub or page.fig.axes or report.get("_profile")):
                    base = folder/'figures'/f'plate-{i:02}'
                    page.fig.savefig(base.with_suffix('.pdf'),metadata=metadata)
                    page.fig.savefig(base.with_suffix('.png'),dpi=300)
                    page.fig.savefig(base.with_suffix('.jpg'),dpi=300,pil_kwargs={'quality':95})
                page.footer(i,today,report['primary'])
                pdf.savefig(page.fig)
                preview = folder/f'preview-{i}.png'
                page.fig.savefig(preview,dpi=105)
                previews.append(preview)
            finally:
                page.fig.clear()
    return previews
