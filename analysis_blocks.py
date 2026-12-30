"""Make immutable report sections from analysis workspace views.

Workspace IDs select sources locally. Only the small field allowlists below are
written to disk. Cell IDs, raw group labels, selection lists, free text, source
paths and file names do not belong in the report or accompanying CSV files.
"""
from collections import defaultdict
import json
from pathlib import Path
import re

import matplotlib as mpl
import numpy as np
import pandas as pd

import figures
from cohort_import import check_name, UNSAFE
from cohort_pdf import _Page, _chunks, _num, _TEAL, _PURPLE, _MUTED
from workspace import bubble_matrix, gate_name, records

_LABEL = {
    "map": "Cell map", "scatter": "Scatter plot", "density": "Density plot",
    "embedding": "Embedding", "hist": "Histogram", "heatmap": "Marker heatmap",
    "bar": "Bar chart", "box": "Box plot", "topics": "Spatial topic weights",
    "words": "Topic features", "forest": "Forest plot", "volcano": "Volcano plot",
    "bubble": "Bubble plot",
}


def _fmt(value):
    if value is None or pd.isna(value):
        return "–"
    if isinstance(value, (int, np.integer)):
        return f"{value:,}"
    if isinstance(value, (float, np.floating)):
        return _num(value)
    return str(value)


def _values(df, marker):
    if marker not in df:
        raise ValueError("The selected marker is unavailable. Refresh this analysis.")
    v = pd.to_numeric(df[marker], errors="coerce")
    return v[np.isfinite(v)].to_numpy(dtype=float)


def _select(section, ids):
    if ids is None:
        return section.df
    if not isinstance(ids, list):
        raise ValueError("Refresh the cell selection.")
    df = section.df.loc[section.mask(ids)]
    if len(df) != len(ids):
        raise ValueError("Some cell IDs changed. Refresh the cell selection.")
    return df


def _scope(df):
    result = f"{len(df):,} cells"
    if "QC_Pass" in df:
        result += f", {df.QC_Pass.eq(1).sum():,} marked QC pass"
    return result


def _cols(row, fields):
    return {k:row[k] for k in fields.split() if k in row}


class _Block:
    def __init__(self, ws, req, output, prefix):
        self.ws, self.req = ws, req
        self.out, self.key = Path(output), prefix
        self.pages, self.ids = [], []
        self.labels = defaultdict(dict)
        self.title = ""
        self.settings = {}

    def code(self, category, value):
        if value is None or pd.isna(value) or value == "":
            return None
        d = self.labels[category]
        return d.setdefault(str(value), f"{category} {len(d)+1}")

    def feature(self, value):
        """Only scientific fields can retain a name in the PDF."""
        if not value:
            return ""
        if str(value).lower().startswith("roi"):
            return self.code("ROI", value)
        if any(value in s.populations for s in self.ws.sections.values()):
            return self.code("Population", value)
        try:
            if (re.search(r"(^id$|subject|barcode|accession|birth|email|caseid|mrn|donor|groupname|hospital|participant|sample|patient|slide|specimen|section|name|dataset|cohort|timepoint|source|batch|clinical|qc_reason|.*_id$)", str(value), re.I)
                or any(value in getattr(s,"identity_columns",()) for s in self.ws.sections.values())):
                raise ValueError
            return check_name(value)
        except ValueError:
            return self.code("Field", value)

    def section(self, sid):
        if sid not in self.ws.sections:
            raise ValueError("The source section is no longer loaded. Run the analysis again.")
        if sid not in self.ids:
            self.ids.append(sid)
        return self.ws.sections[sid]

    def chosen(self, metas):
        known = [m["id"] for m in metas]
        key = self.req.get("id")
        if key and key not in known:
            raise ValueError("Select a section from the analysis that produced this result.")
        return [self.section(sid) for sid in known if not key or sid == key]

    def csv(self, name, rows):
        from cohort import _write_csv
        _write_csv(self.out / f"{self.key}_{name}.csv", rows)

    def page(self, title, subtitle):
        if not self.title:
            self.title = title
        page = _Page("Saved analysis", title, subtitle)
        self.pages.append(page)
        return page

    def table(self, title, sub, rows, fields, note="", top=160, size=20):
        """Paginated tables for arbitrary batches. The optional chart sits above the first table."""
        if not rows:
            return None
        first = None
        for part in _chunks(rows, size):
            p = self.page(title, sub)
            y = p.table(top if first is None else 160, [c[1] for c in fields], [c[2] for c in fields],
                        [[_fmt(r.get(c[0])) for c in fields] for r in part])
            if note:
                p.paragraph(y+24, note, size=9.2)
            first = first or p
        return first

    def proportions(self,title,sub,rows,fields,note=""):
        if not rows or len(rows)>11:
            return self.table(title,sub,rows,fields,note)
        # Short tables leave room to compare percentages on a common scale.
        h = min(173,55+13*len(rows))
        p = self.table(title,sub,rows,fields,note,top=h+218)
        ax = p.axes(176,162,380,h)
        key = fields[0][0]
        positions = np.arange(len(rows))
        ax.barh(positions,[r.get("percent") or 0 for r in rows],height=.58,color=_TEAL)
        ax.set_yticks(positions,[str(r[key])[:24] for r in rows])
        ax.set_xticks([0,25,50,75,100],["0%","25%","50%","75%","100%"])
        ax.set(xlim=(0,100),ylim=(len(rows)-.5,-.5))
        ax.grid(axis="x",color="#D3DFE2",lw=.6)
        ax.set_axisbelow(True)
        return p

    def populations(self):
        s = self.section(self.req.get("id"))
        df = _select(s, self.req.get("ids"))
        rules = {gate_name(g):g for g in s.rules.get("gates",[])}
        columns = list(dict.fromkeys([*rules, *s.populations, *getattr(s,"mosaic",{}).get("gates",[]),
                                     *(k for k in df if k.endswith("p") and not k.startswith("QC_"))]))
        rows = []
        for k in columns:
            if k not in df or not df[k].dropna().isin([0,1]).all():
                continue
            rule, pop = rules.get(k), s.populations.get(k)
            desc = "Supplied call"
            if rule and "pair" in rule:
                desc = " AND ".join(self.feature(n+"p") for n in rule["pair"])
            elif rule:
                threshold = str(rule.get("threshold",""))
                if rule.get("scale")=="cycif":
                    threshold = "exp("+threshold+")"
                op = ">" if rule.get("scale")=="cycif" else rule.get("op",">=")
                desc = f"{self.feature(rule['marker'])} {op} {threshold}"
            elif pop:
                desc = "Saved selection" if pop.get("a",{}).get("ids") is not None else "Population rule"
                if pop.get("op") in ("AND","OR","EXCEPT"):
                    desc += " · "+pop["op"]
            n = int(df[k].notna().sum())
            yes = int(df[k].eq(1).sum())
            rows.append(dict(feature=self.feature(k), rule=desc, measured=n, positive=yes,
                        percent=100*yes/n if n else None, approved=int(k in s.rules.get("approved",[])),
                        locked=int(k in s.rules.get("locks",[]))))
        self.csv("populations", rows)
        self.proportions("Gates and populations", _scope(df)+". Positive percentages use measured cells per gate.",
                   rows, [("feature","Call",133),("rule","Definition",186),("measured","Measured",80),
                          ("positive","Positive",73),("percent","%",60)],
                   "Membership can overlap. The table preserves the original population scope.")

    def labels_table(self, df, field):
        if field not in df or df[field].nunique()>256:
            raise ValueError("Choose a categorical annotation with up to 256 classes.")
        rows = [dict(label=self.code("Class",v) or "Unlabeled", cells=int(n), percent=100*n/len(df))
                for v,n in df[field].value_counts(dropna=False).items() if n]
        self.csv("labels",rows)
        self.proportions("Cell classes", _scope(df)+". "+self.feature(field)+" labels are coded in descending count order.",
                   rows,[("label","Class",250),("cells","Cells",140),("percent","% of cells",142)])

    def annotations(self):
        s = self.section(self.req.get("id"))
        self.labels_table(_select(s,self.req.get("ids")),self.req.get("column"))

    def qc(self):
        df = _select(self.section(self.req.get("id")),self.req.get("ids"))
        rows = []
        for name in ("QC_Pass","QC_Area","QC_DNA","QC_Cycle","QC_ROI"):
            if name in df and df[name].notna().any():
                n = int(df[name].notna().sum())
                yes = int(df[name].eq(1).sum())
                rows.append(dict(check=name, assessed=n, passed=yes, flagged=n-yes, percent=100*yes/n))
        self.csv("qc",rows)
        self.proportions("Quality control", _scope(df)+". Each row summarizes one available quality check.",
                   rows, [("check","Check",184),("assessed","Assessed",90),("passed","Pass",82),
                          ("flagged","Nonpass",82),("percent","Pass %",94)],
                   "Cells can fail multiple checks. A review flag can also prevent a cell from passing.")

    def compare(self):
        s = self.section(self.req.get("id"))
        groups = [_select(s,self.req[k]) for k in ("a","b")]
        if any(g.empty for g in groups):
            raise ValueError("Choose two nonempty populations first.")
        markers = self.req["markers"]
        focus = self.req.get("marker") or markers[0]
        rows = []
        for name in markers:
            a,b = [np.sort(_values(g,name)) for g in groups]
            d = None
            if len(a) and len(b):
                z = np.concatenate([a,b])
                d = np.abs(np.searchsorted(a,z,"right")/len(a)-np.searchsorted(b,z,"right")/len(b)).max()
            rows.append(dict(marker=self.feature(name),measured_A=len(a),measured_B=len(b),
                             median_A=np.median(a) if len(a) else None,
                             median_B=np.median(b) if len(b) else None,KS_D=d))
        rows.sort(key=lambda r: -(r["KS_D"] if r["KS_D"] is not None else -1))
        self.csv("comparison",rows)
        shared = int(self.req.get("shared",0))
        self.settings.update(removed_shared=bool(self.req.get("remove")),shared=shared,marker=self.feature(focus))
        sub = "A · "+_scope(groups[0])+". B · "+_scope(groups[1])+f". {shared:,} shared cells "+(
                "removed." if self.settings["removed_shared"] else "retained.")
        p = self.table("Population comparison",sub,rows,
                [("marker","Marker",140),("measured_A","A cells",74),("measured_B","B cells",74),
                 ("median_A","A median",90),("median_B","B median",90),("KS_D","KS D",64)],
                "KS D is the largest gap between the cumulative distributions. Cell-level comparisons are descriptive.",
                top=398,size=10)
        arrays = [_values(g,focus) for g in groups]
        if all(len(x) for x in arrays):
            values = np.concatenate(arrays)
            edges = np.array([-.5,.5,1.5]) if np.isin(values,[0,1]).all() else np.histogram_bin_edges(values,bins=40)
            ax = p.axes(83,175,460,155)
            bins = pd.DataFrame({"lower":edges[:-1],"upper":edges[1:]})
            for v,label,col in zip(arrays,"AB",(_TEAL,_PURPLE)):
                counts = np.histogram(v,edges)[0]
                bins[label] = counts
                ax.stairs(counts*100/len(v),edges,color=col,label=label,lw=1.6)
            ax.legend(fontsize=9,frameon=False)
            ax.set_xlabel(self.feature(focus),size=9)
            ax.set_ylabel("Measured cells (%)",size=9)
            self.csv("distribution",bins.to_dict("records"))
        else:
            p.paragraph(190,"The selected marker is missing in at least one group.")

    def groups(self):
        s = self.section(self.req.get("id"))
        metric = self.req.get("metric","mean")
        if metric not in ("mean","median"):
            raise ValueError("Choose mean or median.")
        markers = self.req["markers"]
        rows, values = [], []
        for i,ids in enumerate(self.req["groups"],1):
            df = _select(s,ids)
            values.append([])
            for m in markers:
                v = _values(df,m)
                value = float(getattr(np,metric)(v)) if len(v) else None
                rows.append(dict(group=i,marker=self.feature(m),cells=len(df),measured=len(v),value=value,metric=metric))
                values[-1].append(value if value is not None else np.nan)
        self.csv("groups",rows)
        self.settings["metric"] = metric
        matrix = np.asarray(values,dtype=float)
        if not matrix.size or not np.isfinite(matrix).any():
            raise ValueError("No measured values to show for these groups.")
        # Match Compare's within-marker normalization and keep raw values in the table.
        lo = pd.DataFrame(matrix).min().to_numpy()
        hi = pd.DataFrame(matrix).max().to_numpy()
        delta = hi-lo
        norm = np.where(delta==0,.5,(matrix-lo)/np.where(delta==0,1,delta))
        norm[np.isnan(matrix)]=np.nan
        for i in range(0,len(values),24):
            for j in range(0,len(markers),16):
                part = norm[i:i+24,j:j+16]
                p = self.page("Group "+metric+"s", "Colors span each marker’s range across the selected groups. Group numbers follow Compare order. The CSV contains unscaled values and denominators.")
                ax = p.axes(96,165,432,392)
                im = ax.imshow(part,cmap="BuGn",aspect="auto",vmin=0,vmax=1)
                ax.set_yticks(range(len(part)),[f"Group {i+k+1}" for k in range(len(part))])
                ax.set_xticks(range(part.shape[1]),[self.feature(m)[:24] for m in markers[j:j+16]],rotation=55,ha="right")
                cb=p.fig.colorbar(im,cax=p.axes(540,165,7,392))
                cb.set_ticks([0,1],labels=["Low","High"])

    def across(self):
        name, key = self.req["marker"], self.req["group"]
        if key not in ("slideName","section","dataset","patient","timepoint","cohort","sample","source","batch","response"):
            raise ValueError("Choose a section grouping.")
        groups = defaultdict(list)
        for sid in self.ws.sections:
            s = self.section(sid)
            group = (s.meta["dataset"],s.meta["slideName"]) if key=="slideName" else s.meta.get(key)
            if group:
                groups[group].append(s)
        rows = []
        for i,sections in enumerate(groups.values(),1):
            total=n=0
            patients = defaultdict(list)
            for s in sections:
                v = _values(s.df,name) if name in s.df else np.array([])
                total += float(v.sum())
                n += len(v)
                if len(v):
                    patients[s.meta.get("patient","")].append((v.sum(),len(v)))
            means = [sum(t for t,m in parts)/sum(m for t,m in parts) for patient,parts in patients.items() if patient]
            rows.append(dict(group=i,sections=len(sections),cells=sum(len(s.df) for s in sections),measured=n,
                             cell_mean=total/n if n else None,patients=len(means),
                             patient_mean=np.mean(means) if means and "" not in patients else None))
        self.csv("groups",rows)
        self.settings.update(marker=self.feature(name),group=key)
        self.table("Section summary", self.feature(name)+" by "+key+". Coded groups follow Compare order. All measured cells contribute, independently of the sidebar filter.",
                   rows,[("group","Group",62),("sections","Sections",76),("cells","Cells",77),("measured","Measured",76),
                         ("cell_mean","Cell mean",80),("patients","Patients",72),("patient_mean","Patient mean",89)],
                   "Patient means pool measured cells within each patient, then give each patient equal weight.")

    def fresh(self, method):
        for sid, (columns, expected) in getattr(self.ws,"_analysis_versions",{}).get(method,{}).items():
            s = self.ws.sections.get(sid)
            if s is None or self.ws._current_fingerprint(s,columns) != expected:
                raise ValueError("Inputs changed since this analysis. Run it again before adding it.")

    def ifm(self):
        if not self.ws.ifm:
            raise ValueError("Run immune scoring first.")
        report = self.ws.ifm[-1]
        if self.req.get("run",report["run"]) != report["run"]:
            raise ValueError("Reopen the latest immune score run.")
        self.fresh("ifm")
        for meta in report["sections"]:
            self.section(meta["id"])
        cfg = report["settings"]
        self.settings.update(_cols(cfg,"method regions k width"))
        self.settings["filter"] = self.feature(cfg.get("filter"))
        scores = [dict(_cols(r,"specimen n_sections CT IM score group"),model=self.feature(r["model"]))
                  for r in report["scores"]]
        terms = [dict(_cols(r,"specimen region positive denominator fraction cutoff vote"),
                      model=self.feature(r["model"]),gate=self.feature(r["column"]))
                 for r in report["components"]]
        self.csv("scores",scores)
        self.csv("components",terms)
        self.table("Immune scores",f"Research prototype · {len(self.ids)} section(s). Each specimen pools cells across its sections. Reference method · {cfg['method']}.",
                   scores,[("specimen","Specimen",92),("model","Model",86),("n_sections","Sections",70),
                           ("CT","Center",63),("IM","Margin",64),("score","Score",55),("group","Class",102)],
                   "The score counts components strictly above their reference. Both tumor center and invasive margin are required.")
        self.table("Immune score components","CT denotes tumor center and IM denotes invasive margin. Fractions and cutoffs are expressed on a 0 to 1 scale.",
                   terms,[("specimen","Specimen",73),("model","Model",66),("gate","Gate",89),("region","Area",46),
                          ("positive","Positive",65),("denominator","Total",55),("fraction","Fraction",78),("cutoff","Cutoff",60)],
                   "The component table retains full precision and individual votes.")

    def advanced(self):
        if not self.ws.advanced:
            raise ValueError("Run an analysis in Explore first.")
        self.fresh("advanced")
        run = self.ws.advanced[-1]
        sections = self.chosen(run["sections"])
        cfg, cols = run["settings"], run["columns"]
        self.settings.update(_cols(cfg,"methods transform standardize k seed perplexity min_dist resolution cutoff_um permutations"))
        self.settings["features"] = [self.feature(v) for v in cfg.get("features",[])]
        self.settings["filter"] = self.feature(run.get("filter"))
        self.settings["phenotype"] = self.feature(cfg.get("phenotype"))
        frames = []
        for s in sections:
            df = s.df if not run.get("filter") else s.df.loc[s.df[run["filter"]].eq(1)]
            frames.append(df[list(cols.values())].rename(columns={v:k for k,v in cols.items()}))
        data = pd.concat(frames,ignore_index=True)
        sub = f"{len(data):,} cells from {len(sections)} section(s). The original fit used {len(run['sections'])} section(s). " + (
            f"Population filter · {self.settings['filter']}." if self.settings["filter"] else "All cells in the selected sections.")
        names = [name for name in ("PCA","tSNE","UMAP") if name+"1" in data]
        communities = "PhenoGraph" in data
        if names:
            p = self.page("Cell projections",sub)
            summary = []
            for i,name in enumerate(names):
                w,h = (434,405) if len(names)==1 else (204,204)
                x0,y0 = (93,178) if len(names)==1 else (78+(i%2)*267,170+(i//2)*259)
                ax = p.axes(x0,y0,w,h)
                x,y = name+"1", name+"2"
                ax.scatter(data[x],data[y],s=2,linewidths=0,alpha=.65,rasterized=True,
                           **(dict(c=data.PhenoGraph,cmap="tab20") if communities else dict(color=_TEAL)))
                ax.set(xlabel=x,ylabel=y)
                ax.set_title(name,loc="left",fontsize=10)
                for i_sec,part in enumerate(frames,1):
                    summary.append(dict(section=i_sec,projection=name,cells=len(part),x_mean=part[x].mean(),
                                        y_mean=part[y].mean(),x_sd=part[x].std(ddof=0),y_sd=part[y].std(ddof=0)))
            self.csv("projections",summary)
            p.paragraph(690,("Color shows PhenoGraph communities. " if communities else "")+
                            f"Projection inputs · {len(self.settings['features'])} features, {cfg['transform']} transform. See saved settings for the complete feature list.",size=9)
        if communities:
            rows = [dict(section=i,community=int(c),cells=int(n),percent=100*n/len(df))
                    for i,df in enumerate(frames,1) for c,n in df.PhenoGraph.value_counts().items()]
            self.csv("communities",rows)
            self.table("PhenoGraph communities",sub,rows[:18],
                       [("section","Section",127),("community","Community",145),("cells","Cells",120),("percent","% of section",140)],
                       "kNN graph with Jaccard weights and Louvain clustering. The CSV contains all communities. Up to 18 rows shown.")
        if run["pca"]:
            pca = [dict(_cols(r,"PCA1 PCA2 variance1 variance2"),feature=self.feature(r["feature"])) for r in run["pca"]]
            self.csv("pca",pca)
            self.table("Principal component loadings",
                       f"The pooled fit explains {pca[0]['variance1']:.1%} of variance on PC1 and {pca[0]['variance2']:.1%} on PC2.",
                       pca, [("feature","Feature",248),("PCA1","PC1",142),("PCA2","PC2",142)])
        graph = [dict(section=self.ids.index(r["id"])+1, **_cols(r,"cells edges cutoff_um mean_degree mean_edge_um isolated"))
                 for r in run["delaunay"] if r["id"] in self.ids]
        self.csv("graph",graph)
        self.table("Delaunay graph",sub,graph,
                   [("section","Section",72),("cells","Cells",70),("edges","Edges",77),("cutoff_um","Max µm",68),
                    ("mean_degree","Mean degree",92),("mean_edge_um","Mean µm",78),("isolated","Isolated",75)])
        interactions = [dict(section=self.ids.index(r["id"])+1, class_a=self.code("Class",r["phenotype_a"]),
                             class_b=self.code("Class",r["phenotype_b"]), **_cols(r,"observed expected difference p_value q_value permutations"))
                        for r in run["interaction"] if r["id"] in self.ids]
        if interactions:
            self.csv("interactions",interactions)
            self.table("Cell interactions",f"Observed versus expected edges on each section graph. {cfg['permutations']:,} label permutations per section.",
                      sorted(interactions,key=lambda r:-abs(r["difference"]))[:18],
                      [("section","Section",70),("class_a","Class A",75),("class_b","Class B",75),("observed","Observed",77),
                       ("expected","Expected",77),("difference","Difference",90),("q_value","BH q",68)],
                      "Up to 18 largest absolute deviations are shown for exploration. All pairs and permutation results are in the CSV. Class labels have been coded.")

    def spatial(self):
        if not self.ws.analysis or not self.ws.reports.get("summary"):
            raise ValueError("Run spatial analysis first.")
        self.fresh("spatial")
        folder = self.ws.analysis
        summary = self.ws.reports["summary"]
        selected = self.chosen(summary)
        cfg = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
        self.settings.update(_cols(cfg,"methods seed n_topics window_um"))
        self.settings["features"] = [self.feature(v) for v in cfg.get("features",[])]
        self.settings["filter"] = self.feature(cfg.get("filter"))
        if any(s.dirty and s.meta["id"] in self.ws.reports["ids"] for s in selected):
            raise ValueError("Inputs have changed. Rerun spatial analysis before adding it.")
        rows = []
        for item in summary:
            if item["id"] not in self.ids:
                continue
            row = _cols(item,"status cells k cutoff border_um area_cells border_cells other_cells link_um size_cutoff clusters clustered_cells gate_positive_cells radius_um neighbors_k effective_k source_cells target_cells valid_distances within_radius fraction_within median_distance_um window_um n_topics tied")
            for k in ("area_gate","cluster_gate","source","target","phenotype"):
                if item.get(k):
                    row[k] = self.feature(item[k])
            rows.append(dict(section=self.ids.index(item["id"])+1, **row))
        # Missing fields in the rectangular CSV are read as empty strings.
        for row in rows:
            for k in list(row):
                if row[k]=="":
                    del row[k]
        self.csv("spatial",rows)
        sub = ("Saved analysis filter · "+(self.settings["filter"] or "all cells")+
               ". Each section was analyzed independently. Scope follows the spatial run.")
        self.table("Spatial measurements", sub, rows,
                   [("section","Section",70),("status","Status",78),("cells","Cells",77),("area_cells","Area cells",85),
                    ("border_cells","Border cells",87),("clusters","Clusters",74),("tied","Tied",61)],
                   "Area and border are kNN classifications. Tied counts refer to spatial topic votes. A dash means unavailable. The CSV records gates and distance parameters.")
        neighbors = [r for r in rows if r.get("radius_um") is not None]
        self.table("Neighborhoods", "Distance uses each source cell’s nearest other target. The within-radius denominator includes only valid distances.",
                   neighbors,[("section","Section",67),("radius_um","Radius µm",77),("effective_k","k",48),
                              ("source_cells","Sources",76),("valid_distances","Valid",67),("within_radius","Within",67),
                              ("fraction_within","Fraction",65),("median_distance_um","Med µm",65)])
        for name, fields in [("clusters","ClusterID cells link_um size_cutoff"),
                             ("composition","neighborhood neighbors_k effective_k radius_um cells neighbors count fraction")]:
            values = []
            for row in records(folder/(name+".csv")):
                if row["id"] not in self.ids:
                    continue
                result = dict(section=self.ids.index(row["id"])+1,**_cols(row,fields))
                if "label" in row:
                    result["label"]=self.code("Class",row["label"])
                values.append(result)
            self.csv(name,values)
        if self.ws.reports.get("topic_weights") and any(r.get("n_topics") is not None for r in rows):
            weights = [dict(feature=self.feature(r["feature"]), **{k:v for k,v in r.items() if re.fullmatch("topic_[0-9]+",k)})
                       for r in self.ws.reports["topic_weights"]]
            self.csv("topic_weights",weights)
            topic_counts = []
            for i,s in enumerate(selected,1):
                if rows[i-1].get("n_topics") is None:
                    continue
                calls = s.df.final_topics.dropna()
                for topic,n in calls.value_counts().sort_index().items():
                    topic_counts.append(dict(section=i, topic=int(topic), cells=int(n), assigned=len(calls),
                                             percent=100*n/len(calls)))
            self.csv("topic_counts",topic_counts)
            leaders = []
            for topic in list(weights[0])[1:]:
                ordered = sorted(weights,key=lambda x:-x[topic])
                leaders.append(dict(topic=topic[6:],feature=ordered[0]["feature"],weight=ordered[0][topic],
                               others=", ".join(r["feature"] for r in ordered[1:4])))
            for leader in leaders:
                counts = [r for r in topic_counts if r["topic"]==int(leader["topic"])]
                leader["cells"] = sum(r["cells"] for r in counts)
            self.table("Spatial LDA topics","Profiles use a shared model. Cells count assignments across the selected sections. Features are ranked by probability within each topic.",
                       leaders,[("topic","Topic",58),("cells","Cells",70),("feature","Leading feature",142),("weight","Weight",72),("others","Next features",190)],
                       "The exported tables contain full topic weights and section-level cell counts by assigned topic.")

    def panel(self, spec):
        """Materialize the panel's original scope and remove metadata before plotting."""
        raw = spec["spec"]
        kind = raw.get("kind")
        if kind not in _LABEL:
            raise ValueError("Choose a supported figure.")
        cfg = _cols(raw,"kind mode palette dot_color dot_size log cofactor gate_x gate_y topic x_type y_type null log_ratio alpha threshold top_n positive_cutoff")
        if not isinstance(cfg.get("palette"),str):
            cfg.pop("palette",None)
        source = raw.get("source_kind")
        meta = {}
        use = {}
        if kind in ("words","topics"):
            if not self.ws.lda or self.ws.lda != self.ws.analysis:
                raise ValueError("Run spatial LDA first.")
            self.fresh("spatial")
            metas = json.loads((self.ws.lda/"sections.json").read_text(encoding="utf-8"))
            self.chosen(metas)
            matrix = pd.read_csv(self.ws.lda/"topic_weights.csv")
            matrix["feature"] = matrix.feature.map(self.feature)
            # Never pass a file path supplied by the client to the figure renderer.
            path = self.out/(self.key+"_weights.csv")
            matrix.to_csv(path,index=False)
            cfg["topic_weights"] = str(path)
            return pd.DataFrame(), meta, cfg, "Fitted spatial LDA model"
        if source in ("summary","patient"):
            if kind not in ("forest","volcano","bubble") or not raw.get("summary_rows"):
                raise ValueError("Choose a valid results table.")
            cfg["source_kind"] = source
            df = pd.DataFrame.from_records(raw["summary_rows"])
            if source == "patient":
                for sid in self.ws.sections:
                    self.section(sid)
                note = f"Patient tests · {len(df):,} measurements · A minus B"
                test = df.iloc[0].get("test")
                if test in ("Mann-Whitney U","Wilcoxon signed-rank"):
                    note += " · " + test
                    self.settings["patient_test"] = test
                if "n_a" in df and "n_b" in df:
                    note += f" · A up to {int(df.n_a.max())}, B up to {int(df.n_b.max())} patients"
            else:
                note = f"Saved summary table · {len(df):,} rows"
        else:
            s = self.section(spec["id"])
            if raw.get("cohort_view"):
                if spec.get("ids") is not None:
                    raise ValueError("Select full sections for a pooled figure.")
                frames = []
                for sid in self.ws.sections:
                    sec = self.section(sid)
                    frames.append(sec.df.assign(**_cols(sec.meta,"dataset slideName section patient sample timepoint cohort")))
                df = pd.concat(frames,ignore_index=True)
            else:
                df = _select(s, spec.get("ids")).reset_index(drop=True)
            note = _scope(df)
            if source == "matrix":
                df = bubble_matrix(df,raw)
                cfg["source_kind"] = source
            if kind == "map":
                meta = _cols(s.meta,"units um_per_unit")
                use.update(x=s.meta["x"],y=s.meta["y"])
        params = {
            "map":"marker roi", "hist":"marker x group", "scatter":"x y color", "embedding":"x y color",
            "density":"x y", "heatmap":"marker group", "bar":"marker group patient", "box":"marker group patient",
            "volcano":"effect label p", "forest":"effect label low high", "bubble":"x y size color"
        }
        refs = _cols(raw,params[kind])
        if kind=="map" and not refs.get("marker"):
            refs["marker"]=raw.get("color") or raw.get("x")
        if kind=="map" and cfg.get("mode") not in (13,14):
            refs.pop("roi",None)
        fields = (raw.get("markers",[]) if kind=="heatmap" else [])
        additional = ("n positive mean fraction" if source=="matrix" else "n positive" if source=="summary" and kind=="bubble"
                      else "marker measure n_a n_b omitted_a omitted_b mean_a mean_b effect low high p q" if source=="patient" else "")
        aliases = {}
        result = {}
        if source not in ("summary","patient","matrix"):
            affected = set(fields).union(refs.values())
            for sid in self.ids:
                sec = self.ws.sections[sid]
                if sec.dirty and affected.intersection(sec.spatial_cols):
                    raise ValueError("Rerun spatial analysis before adding this plot.")
                if self.ws.advanced and affected.intersection(self.ws.advanced[-1]["columns"].values()):
                    self.fresh("advanced")
                if self.ws.ifm and self.ws.ifm[-1]["settings"]["output_column"] in affected:
                    self.fresh("ifm")
        extra = [k for k in additional.split() if k in df]
        for key in [*use.values(),*refs.values(),*fields,*extra]:
            if not key or key in aliases:
                continue
            if key not in df:
                raise ValueError("A plotted field is no longer present. Refresh the plot.")
            name = self.feature(key)
            if name in result:
                raise ValueError("Choose distinct measurement names.")
            aliases[key] = name
            value = df[key]
            identity = (UNSAFE.search(key) or re.search(r"^(dataset|cohort|batch|timepoint|source|mrn|caseid|donor)$",key,re.I) or
                        any(key in getattr(s,"identity_columns",()) for s in self.ws.sections.values()) or
                        key == refs.get("patient"))
            if identity:
                value = value.map(lambda v:self.code("Code",v))
            elif key=="marker" and source in ("patient","matrix"):
                value = value.map(self.feature)
            elif key=="measure" and source=="patient":
                value = value.where(value.isin(["mean","fraction","Mean","Fraction"]), "Value")
            elif not pd.api.types.is_numeric_dtype(value):
                numeric = pd.to_numeric(value,errors="coerce")
                if (value.notna() & numeric.isna()).any() or key==refs.get("label"):
                    value = value.map(lambda v:self.code("Label",v))
            result[name] = value
        cfg.update({k:aliases.get(v,"") for k,v in refs.items()})
        if fields:
            cfg["markers"] = [aliases[k] for k in fields]
        meta.update({k:aliases[v] for k,v in use.items() if v})
        return pd.DataFrame(result,index=df.index),meta,cfg,note

    def figure(self):
        plans = self.req["panels"]
        if not 1 <= len(plans) <= 26:
            raise ValueError("Choose between one and 26 panels.")
        style = self.req.get("style",{})
        cols = min(int(style.get("cols",2)),3,len(plans))
        if cols<1:
            raise ValueError("Choose a positive column count.")
        font = max(7,min(10,float(style.get("font_size",9))))
        opts = dict(cols=cols, font_size=font, width_mm=185, letters=style.get("letters",len(plans)>1),
                    share_axes=style.get("share_axes",True), shared_legend=False)
        # The report page has a reserved header, caption and footer. Legends
        # attach to the individual axes so no text can cover the footer.
        self.settings.update(panels=[],cols=cols,share_axes=opts["share_axes"])
        scopes = []
        title = _LABEL.get(plans[0]["spec"].get("kind"),"Scientific figure") if len(plans)==1 else "Scientific figure"
        if all(p["spec"].get("source_kind")=="patient" for p in plans):
            title = "Patient comparison"
        for start in range(0,len(plans),cols*2):
            items = [self.panel(plan) for plan in plans[start:start+cols*2]]
            note = "Each panel keeps the original cell selection and filters. Report-wide QC and region changes do not alter saved plots."
            if title=="Patient comparison":
                note = "Complete patient observations contribute once per arm. Intervals use patient bootstrap draws. Binary differences are in fractions. BH q values cover the selected markers."
            p = self.page(title,note)
            p.fig.set_layout_engine("constrained",rect=(.065,.2,.87,.605))
            panels = []
            for ix,(df,meta,spec,note) in enumerate(items):
                panel_no = start+ix+1
                ax = p.fig.add_subplot((len(items)+cols-1)//cols,cols,ix+1)
                panel = figures._Panel(ax,df,meta,spec)
                panel.draw()
                panels.append(panel)
                self.settings["panels"].append({k:v for k,v in spec.items() if k!="topic_weights"})
                base = f"panel_{panel_no:02}"
                if panel.summary is not None:
                    data = panel.summary.reset_index() if panel.kind=="heatmap" else panel.summary
                    self.csv(base+"_summary",data.to_dict("records"))
                if spec.get("source_kind") in ("matrix","summary","patient"):
                    self.csv(base+"_results",panel.data.to_dict("records"))
                if panel.kind not in ("words","topics") and panel.summary is None and not spec.get("source_kind"):
                    descriptions = []
                    for k in panel.data:
                        v = _values(panel.data,k)
                        if len(v):
                            descriptions.append(dict(field=k,measured=len(v),mean=v.mean(),median=np.median(v),
                                                     minimum=v.min(),maximum=v.max()))
                        else:
                            descriptions.append(dict(field=k,measured=int(panel.data[k].notna().sum()),
                                                     classes=panel.data[k].nunique()))
                    self.csv(base+"_summary",descriptions)
                scopes.append(dict(panel=panel_no,kind=spec["kind"],input_rows=len(df),scope=note))
                p.text(40,648+ix*12,f"Panel {panel_no}   /   "+_LABEL[spec["kind"]]+"   /   "+note,8.6,_MUTED,width=530)
            figures._decorate(p.fig,panels,opts,cols)
            p.fig.set_layout_engine("none")
        self.csv("scope",scopes)


def build(ws, spec, coded, prefix):
    """Create plots, coded tables and enough context to interpret the saved result."""
    if not isinstance(prefix,str) or not re.fullmatch(r"[A-Za-z0-9_]{1,64}",prefix):
        raise ValueError("Use a safe report attachment key.")
    kind = spec.get("type",spec.get("kind"))
    handlers = {"figure":_Block.figure,"advanced":_Block.advanced,"ifm":_Block.ifm,"spatial":_Block.spatial,
                "populations":_Block.populations,"labels":_Block.annotations,"qc":_Block.qc,
                "compare":_Block.compare,"groups":_Block.groups,"across":_Block.across}
    if kind not in handlers:
        raise ValueError("Choose a supported analysis to add.")
    block = _Block(ws,spec,coded,prefix)
    block.out.mkdir(exist_ok=True,parents=True)
    with figures._LOCK, mpl.rc_context({"text.parse_math":False,"font.size":9,"font.family":"DejaVu Sans",
                                       "axes.spines.top":False,"axes.spines.right":False}):
        handlers[kind](block)
    if not block.pages:
        raise ValueError("There are no measurements to include. Run the analysis first.")
    info = dict(type=kind,sections=len(block.ids),pages=len(block.pages),settings=block.settings)
    (block.out/(prefix+"_settings.json")).write_text(json.dumps(info,ensure_ascii=False,allow_nan=False),encoding="utf-8")
    return dict(key=prefix,title=block.title,pages=block.pages,sections=block.ids)
