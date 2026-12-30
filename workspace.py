"""In-memory analysis workspace. Each table represents one physical coordinate frame."""
import base64
import csv
import io
import json
import shutil
import uuid
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import tables as cells
from spatial import run_spatial

BASE = Path(__file__).resolve().parent
VERSION = "2.4.0"
META = ("dataset", "slideName", "section", "patient", "sample", "timepoint", "cohort", "x", "y", "units", "role", "um_per_unit", "source", "batch", "response")
KEY = META[:3]


def blob(file):
    return base64.b64decode(file["data"], validate=True)


def jsonbytes(obj):
    def convert(v):
        if isinstance(v, np.generic):
            return v.item()
        if isinstance(v, Path):
            return v.name
        raise TypeError(type(v).__name__)
    return json.dumps(obj, allow_nan=False, default=convert, ensure_ascii=False).encode()


def records(path):
    if path and path.is_file() and path.stat().st_size:
        try:
            return json.loads(pd.read_csv(path, keep_default_na=False).to_json(orient="records"))
        except pd.errors.EmptyDataError:
            pass
    return []


def get_meta(raw, df):
    meta = {k: str(raw.get(k) or "").strip() for k in META}
    for k in META[:7]+META[12:]:
        if k in df and not meta[k] and df[k].nunique(dropna=True) == 1:
            meta[k] = str(df[k].dropna().iloc[0])
    def lookup(names):
        return next((n for n in names if n in df), "")
    meta["x"] = meta["x"] or lookup(["Xt", "X_centroid", "CentroidX", "X", "x"])
    meta["y"] = meta["y"] or lookup(["Yt", "Y_centroid", "CentroidY", "Y", "y"])
    if any(meta[k] and meta[k] not in df for k in ("x", "y")):
        raise ValueError("Check coordinate column names.")
    meta["units"] = meta["units"] or "px"
    if meta["units"] not in ("px","um"):
        raise ValueError("Choose px or um for coordinate units.")
    scale = float(meta["um_per_unit"] or 0)
    if not np.isfinite(scale) or scale < 0:
        raise ValueError("Use a positive calibration or leave the field empty.")
    meta["um_per_unit"] = 1.0 if meta["units"] == "um" else scale
    meta["dataset"] = meta["dataset"] or "Imported"
    meta["section"] = meta["section"] or "1"
    meta["role"] = meta["role"] or "train"
    if not meta["slideName"] or meta["role"] not in ("train", "apply"):
        raise ValueError("Name the slide and choose train or apply.")
    return meta


def gate_name(rule):
    return "".join(x+"p" for x in rule["pair"]) if "pair" in rule else rule["marker"]+"p"


def bubble_matrix(df, spec):
    group, markers = spec.get("group"), spec.get("markers")
    if (group not in df or not markers or group in markers or len(set(markers)) != len(markers)
            or any(m not in df for m in markers)):
        raise ValueError("Select distinct marker columns and a grouping column.")
    cutoff = float(spec.get("positive_cutoff",0))
    if not np.isfinite(cutoff):
        raise ValueError("Use a finite positivity threshold.")
    rows=[]
    for label, block in df.groupby(group,sort=False,observed=True):
        for marker in markers:
            measured = pd.to_numeric(block[marker].dropna(), errors="raise")
            if not np.isfinite(measured).all():
                raise ValueError(f"Non-finite values in {marker}.")
            n = len(measured)
            count = int((measured > cutoff).sum())
            rows.append(dict(marker=marker, group=str(label), n=n, positive=count,
                             fraction=count/n if n else np.nan,
                             mean=float(measured.mean()) if n else np.nan))
    return pd.DataFrame(rows)


class Section:
    def __init__(self, df, meta, demo=False):
        self.df = df.reset_index(drop=True)
        self.meta = dict(get_meta(meta, df), id=uuid.uuid4().hex[:12], demo=demo)
        self.source = set(df)
        self.rules = {"version":1, "gates":[], "locks":[], "approved":[]}
        self.populations = {}
        self.logs = []
        self.spatial_cols = set()
        self.dirty = False

    def describe(self):
        return dict(self.meta, n=len(self.df), simulation=getattr(self, "simulation", False), columns=list(self.df), rules=self.rules,
                    populations=list(self.populations), logs=self.logs[-12:], stale=self.dirty)

    def mask(self, ids):
        return self.df.CellID.isin(ids) if ids is not None else pd.Series(True, index=self.df.index)

    def add(self, columns, allow=False):
        overlap = self.source.intersection(columns)
        if "CellID" in columns or (overlap and not allow):
            raise ValueError("Protected source columns: " + ", ".join(sorted(overlap)))
        self.df = pd.concat([self.df.drop(columns=list(columns), errors="ignore"), columns],axis=1)
        self.dirty = bool(self.spatial_cols)

    def populate(self, definition, save=True):
        name = definition["name"].strip()
        if not name or (save and name in self.df and name not in self.populations):
            raise ValueError("Enter a new population name.")
        def membership(item):
            if item.get("ids") is not None:
                return self.mask(item["ids"])
            key = item.get("column")
            if not key:
                return self.mask(None)
            series = self.df[key]
            if pd.api.types.is_numeric_dtype(series):
                return series.eq(float(item["value"])).astype("boolean").mask(series.isna())
            return series.astype("string").eq(str(item["value"]))
        left = membership(definition["a"])
        if definition.get("b"):
            right = membership(definition["b"])
            op=definition["op"]
            left = (left | right) if op=="OR" else (left & (~right if op=="EXCEPT" else right))
        if save:
            if name in self.populations:
                raise ValueError("Use a unique name for a new population.")
            self.populations[name] = definition
        self.df[name]=left.astype("Int8")
        self.dirty = bool(self.spatial_cols)

    def gates(self, spec, overwrite):
        import copy
        rules=copy.deepcopy(self.rules)
        index={gate_name(r):r for r in rules["gates"]}
        for rule in spec["gates"]:
            name=gate_name(rule)
            locked = set(rules.get("locks", []))
            locked_pair = any(gate_name(r) in locked and rule.get("marker") in r.get("pair", []) for r in index.values())
            if (name in locked or locked_pair) and rule!=index.get(name):
                raise ValueError(f"{name} is locked.")
            index[name]=rule
        rules["gates"]=list(index.values())
        for key in ["locks","approved"]:
            if key in spec:
                rules[key]=list(dict.fromkeys(rules.get(key,[])+spec[key]))
        pending=copy.deepcopy(rules)
        for rule in pending["gates"]:
            name=gate_name(rule)
            if name in self.df and (overwrite or name not in self.source or rule in self.rules["gates"]):
                rule["replace"]=True
        cols=cells.apply_gates(self.df,pending)
        self.add(cols,allow=True)
        self.rules=rules
        for definition in self.populations.values():
            self.populate(definition,save=False)


class Workspace:
    def __init__(self, folder):
        self.root=Path(folder)
        self.sections={}
        self.analysis=None
        self.reports={}
        self.jobs=[]
        self.advanced=[]
        self.ifm=[]
        self.lda=None
        self.progress={}
        self.files={}
        self.cohort=None
        self.tutorial=None
        self.attachments={}
        self.profiles={}
        self._analysis_versions={}

    def newdir(self):
        folder=self.root/uuid.uuid4().hex
        folder.mkdir(parents=True)
        return folder

    def download(self,path):
        key=uuid.uuid4().hex
        self.files[key]=path
        return {"download": key, "name":path.name}

    def archive(self,folder,name):
        zpath=self.newdir()/name
        with zipfile.ZipFile(zpath,"w",zipfile.ZIP_DEFLATED,compresslevel=3) as z:
            for f in folder.rglob("*"):
                if f.is_file():
                    z.write(f,f.relative_to(folder))
        return self.download(zpath)

    def state(self,**extra):
        return dict(sections=[sec.describe() for sec in self.sections.values()],reports=self.reports,advanced=self.advanced[-1] if self.advanced else None,**extra)

    def load(self,p):
        fresh=[]
        if "copies" in p:
            src=BASE/"demo"
            d=cells.read_table((src/"Exemplar-001.csv").read_bytes(),"demo.csv")
            rois=cells.roi_membership(d,dict(x="X_centroid",y="Y_centroid",units="px"),(src/"Exemplar-001-rois.csv").read_bytes(),"regions.csv")
            d=pd.concat([d,rois],axis=1)
            d["ROI"]=rois.any(axis=1).astype(int)
            d["Quadrant"]=np.array([3,4,2,1])[(d.CD45p+2*d.ECADp).astype(int)]
            for i in range(max(1,min(30,int(p["copies"])))):
                slide="Exemplar-001" if not i else f"Copy-{i:02d}"
                sec=Section(d.copy(),dict(slideName=slide, dataset="MCMICRO" if not i else "Replicas",
                             section="F01",patient="Demo-001",sample="Exemplar-001",um_per_unit=0.65,
                             role="train" if not i else "apply"),True)
                sec.source-={"CD45p","ECADp"}
                sec.gates(json.loads((src/"Exemplar-001.gates.json").read_text()),True)
                fresh.append(sec)
        else:
            for file in p["files"]:
                meta=file.get("meta",{})
                df=cells.read_table(blob(file),file["name"],meta.get("id_column") or "CellID")
                aliases=meta.get("aliases") or {}
                if isinstance(aliases,str):
                    aliases=json.loads(aliases)
                if not isinstance(aliases,dict):raise ValueError("Use a JSON object for aliases.")
                for source,alias in aliases.items():
                    if (source not in df or not isinstance(alias,str) or not alias.strip() or alias in df):
                        raise ValueError(f"Check column mapping {source} to {alias}. Use a new name.")
                    df[alias]=df[source]
                for k in KEY:
                    if k in df and df[k].nunique()>1:
                        raise ValueError("Split the table by dataset, slide and section before importing.")
                if not meta.get("slideName") and "slideName" not in df:
                    meta["slideName"]=Path(file["name"]).stem
                fresh.append(Section(df,meta))
        if not fresh:
            raise ValueError("No cell tables selected.")
        collection={} if p.get("replace") else dict(self.sections)
        for sec in fresh:
            collection[sec.meta["id"]]=sec
        self.check(collection)
        if p.get("replace"):
            self.analysis=self.lda=None
            self.reports={}
            self.jobs=[]
            self.advanced=[]
            self.ifm=[]
        self.sections=collection
        return self.state(active=fresh[0].meta["id"])

    @staticmethod
    def check(sections):
        keys=[tuple(s.meta[k] for k in KEY) for s in sections.values()]
        if len(set(keys))!=len(keys):
            raise ValueError("Duplicate dataset, slide and section. Use a distinct name or section ID.")

    def edit(self,p):
        section=self.sections[p["id"]]
        old=section.meta
        section.meta={**old,**get_meta({**old,**p["meta"]},section.df)}
        try:
            self.check(self.sections)
        except Exception:
            section.meta=old
            raise
        if any(old[k]!=section.meta[k] for k in ("x","y","units","um_per_unit","role")):
            section.dirty=bool(section.spatial_cols)
        return self.state()

    @staticmethod
    def _current_fingerprint(section,columns):
        from copy import copy
        from cohort import _fingerprint
        if not columns or not set(columns).issubset(section.df.columns):
            return None
        part=copy(section)
        part.df=section.df.loc[:,columns]
        return _fingerprint(part)

    def record_analysis(self,name,sections):
        from cohort import _fingerprint
        self._analysis_versions[name]={s.meta["id"]:(list(s.df),_fingerprint(s)) for s in sections}

    def run(self,p,sections):
        out=self.newdir()
        conf=dict(p["settings"])
        conf.pop("model_path",None)
        if p.get("model"):
            model=self.newdir()/"fitted.npz"
            model.write_bytes(blob(p["model"]))
            conf["model_path"]=model
        def progress(now,total,text):
            self.progress=dict(done=int(now),total=int(total),text=str(text))
        parts=[]
        for s in sections:
            df=s.df
            if p.get("filter"):
                key=p["filter"]
                df=df.loc[df[key].eq(1)]
            parts.append((s.meta,df))
        calculated=run_spatial(parts,conf,out,progress)
        for sid,cols in calculated.items():
            s=self.sections[sid]
            overlap=set(cols).intersection(s.df)-s.spatial_cols
            if overlap or "CellID" in cols:
                raise ValueError("Choose unused result names. Already present: "+", ".join(sorted(overlap)))
        for sid,cols in calculated.items():
            s=self.sections[sid]
            stale=s.dirty and bool(s.spatial_cols-set(cols))
            s.spatial_cols.update(cols)
            s.add(cols.reindex(s.df.index))
            s.dirty=stale
            for definition in s.populations.values():
                s.populate(definition,save=False)
            s.dirty=stale
            s.logs.append("Spatial · "+", ".join(conf["methods"]))
        self.reports={k:records(out/(k+".csv")) for k in ["summary","skipped","neighbors","topic_weights"]}
        self.reports["ids"]=list(calculated)
        self.analysis=out
        self.jobs.append(out)
        self.record_analysis("spatial",sections)
        if (out/"fitted.npz").exists():self.lda=out
        conf["filter"]=p.get("filter") or None
        (out/"settings.json").write_bytes(jsonbytes(conf))
        (out/"sections.json").write_bytes(jsonbytes([s.meta for s in sections]))
        return self.state()

    def analyze(self,p,sections):
        from advanced import analyze
        def progress(now,total,text):
            self.progress=dict(done=int(now),total=int(total),text=str(text))
        parts=[(s.meta,s.df if not p.get("filter") else s.df.loc[s.df[p["filter"]].eq(1)])
               for s in sections]
        tables,stats=analyze(parts,p["settings"],progress)
        # Use the same fresh names in each table, even for precomputed UMAPs.
        taken=set().union(*(s.df.columns for s in sections))
        columns=list(next(iter(tables.values())))
        suffix=""
        n=1
        while any(c+suffix in taken for c in columns):
            n+=1
            suffix="_"+str(n)
        names={c:c+suffix for c in columns}
        stats.update(columns=names,sections=[s.meta for s in sections],filter=p.get("filter"))
        jsonbytes(stats)
        for s in sections:
            frame=tables[s.meta["id"]].rename(columns=names).reindex(s.df.index)
            s.df=pd.concat([s.df,frame],axis=1,verify_integrity=True)
            s.logs.append("Analysis · "+", ".join(names.values()))
        self.advanced.append(stats)
        self.record_analysis("advanced",sections)
        return self.state(note="Added "+", ".join(names.values()))

    def mutate(self,p,sections):
        from copy import copy
        replace={}
        a=p["action"]
        specs={}
        if a=="gates" and p.get("file"):
            f=p["file"]
            if f["name"].lower().endswith(".json"):
                p["spec"]=json.loads(blob(f))
            else:
                specs=cells.gate_table(blob(f),f["name"],p["units"])
        for orig in sections:
            s=copy(orig)
            s.df=orig.df.copy()
            s.logs=list(orig.logs)
            s.populations=dict(orig.populations)
            if a=="gates":
                spec=specs.get(s.meta["slideName"]) if specs else p.get("spec")
                if not spec: raise ValueError(f"No thresholds for {s.meta['slideName']}.")
                s.gates(spec,p.get("overwrite",False))
                note=f'{len(spec["gates"])} gate rules'
            elif a=="qc":
                result=cells.qc(s.df,p["options"])
                note="QC · "+str(result.QC_Status.value_counts().to_dict())
                s.add(result)
            elif a=="pop":
                s.populate(p["definition"])
                note="Saved "+p["definition"]["name"]
            elif a=="phenotype":
                name=p["name"].strip()
                if not name or name in s.df:raise ValueError("Choose a new output column.")
                conditions=[];labels=[];miss=[]
                for rule in p["rules"]:
                    req=rule["positive"]+rule["negative"]
                    if not req:raise ValueError("Select at least one marker per phenotype.")
                    cond=s.mask(None)
                    for c in req:
                        cond &= s.df[c].eq(int(c in rule["positive"])).fillna(False)
                    conditions.append(cond.to_numpy(bool));labels.append(rule["label"])
                    miss.append(s.df[req].isna().any(axis=1))
                if not conditions:raise ValueError("Add at least one rule.")
                out=np.select(conditions,labels,default="Unassigned").astype(object)
                out[np.logical_or.reduce(miss) & (np.sum(conditions,0)==0)]="Unknown"
                out[np.sum(conditions,0)>1]="Ambiguous"
                s.df[name]=out
                note="Phenotypes · "+name
            elif a=="label":
                name=p["name"].strip()
                if not name or name in s.df:raise ValueError("Choose a new output column.")
                s.df[name]=s.df[p["column"]].astype("string").replace(p["labels"])
                note="Annotated "+name
            elif a=="join":
                file=p["file"]
                add=cells.read_table(blob(file),file["name"],p.get("key") or "CellID")
                for k in KEY:
                    if k in add and not add[k].astype(str).eq(s.meta[k]).all():
                        raise ValueError(f"Check {k} in the attachment. Join one section at a time.")
                if p.get("columns"):add=add[["CellID",*p["columns"]]]
                s.df,stats=cells.join_table(s.df,add)
                s.source=orig.source.union(add.columns)
                note=f'Joined {stats["matched"]:,} · {stats["missing"]:,} missing · {stats["extra"]:,} extra'
            elif a=="roi":
                f=p["file"]
                result=cells.roi_membership(s.df,s.meta,blob(f),f["name"])
                if set(result).intersection(s.df):raise ValueError("Region names must be unique.")
                s.add(result)
                note=f"Imported {len(result.columns)} regions"
            else: raise ValueError("Unknown action.")
            s.logs.append(note)
            replace[s.meta["id"]]=s
        self.sections.update(replace)
        return self.state(note=note)

    def immunoscore(self,p,sections):
        from immunoscore import analyze
        def progress(i,total,text):
            self.progress = dict(done=i,total=total,text=text)
        settings = dict(p["settings"])
        if p.get("reference"):
            settings["reference"] = json.loads(blob(p["reference"]))
        report, annotations = analyze(sections, settings, progress)
        name = "IFM_Region"
        n = 1
        while any(name in s.df for s in sections):
            n += 1
            name = "IFM_Region_" + str(n)
        report["settings"]["output_column"] = name
        report["run"] = len(self.ifm) + 1
        jsonbytes(report)
        for s in sections:
            s.df[name] = annotations[s.meta["id"]]
            s.logs.append(f"Immune scores · run {report['run']} · {name}")
        self.ifm.append(report)
        self.record_analysis("ifm",sections)
        return self.state(ifm=report)

    def figure(self,p,sections):
        from figures import export_figure
        folder=self.newdir()
        plans=p["panels"]
        if not plans:raise ValueError("Pin at least one plot.")
        jobs=sections if p.get("batch") else [None]
        for n,override in enumerate(jobs):
            self.progress=dict(done=n,total=len(jobs),text=f"Rendering figure {n+1} of {len(jobs)}")
            panels=[]
            for plan in plans:
                s=override or self.sections[plan["id"]]
                spec=plan["spec"].copy()
                spec.pop("topic_weights",None)
                if spec["kind"] in ("topics","words"):
                    if not self.lda or not (self.lda/"topic_weights.csv").exists():
                        raise ValueError("Run spatial LDA before adding topic panels.")
                    spec["topic_weights"]=str(self.lda/"topic_weights.csv")
                if override and plan.get("ids") is not None:
                    raise ValueError("Batch figures require whole sections. Remove selection-specific panels.")
                data=s.df.loc[s.mask(plan.get("ids"))]
                if spec.pop("cohort_view",False):
                    parts=[]
                    for part in sections:
                        d=part.df.copy()
                        for k in META[:7]:d[k]=part.meta[k]
                        parts.append(d)
                    data=pd.concat(parts,ignore_index=True)
                source=spec.get("source_kind")
                meta=s.meta
                summary_rows=spec.pop("summary_rows",None)
                if source in ("patient","summary"):
                    if override or not summary_rows or spec["kind"] not in ("bubble","volcano","forest"):
                        raise ValueError("A fixed results table requires a single figure.")
                    data=pd.DataFrame.from_records(summary_rows)
                    meta={"source":spec.get("summary_name") or source}
                elif source=="matrix":
                    data=bubble_matrix(data,spec)
                panels.append((data,meta,spec))
            export_figure(panels,p["style"],folder,stem=f"figure-{n+1:03}" if override else "figure")
            if p.get("preview"):return self.download(folder / "figure.png")
        plans=[{**plan,"spec":{k:v for k,v in plan["spec"].items() if k!="summary_rows"}} for plan in plans]
        (folder/"recipe.json").write_bytes(jsonbytes({"version":VERSION,"panels":plans,"style":p["style"],
             "sections":[{"meta":s.meta,"rules":s.rules,"populations":s.populations} for s in self.sections.values()]}))
        return self.archive(folder,"Mosaic-figures.zip")

    def export(self,p,sections):
        out=self.newdir()
        mode=p.get("mode","all")
        if mode=="ifm":
            from immunoscore import write_report
            i=int(p["run"])-1
            if not 0<=i<len(self.ifm):
                raise ValueError("Run immune scoring first.")
            write_report(out,self.ifm[i])
            return self.archive(out,"Mosaic-IFM.zip")
        if mode=="gates":
            path=out/"Mosaic.gates.json"
            path.write_bytes(jsonbytes(sections[0].rules))
            return self.download(path)
        if mode=="model":
            if not self.lda or not (self.lda/"fitted.npz").exists():raise ValueError("Fit LDA first.")
            return self.download(self.lda/"fitted.npz")
        if mode=="cells":
            s=sections[0]
            path=out/"Mosaic-cells.csv"
            s.df.loc[s.mask(p.get("ids"))].to_csv(path,index=False)
            return self.download(path)
        manifest=[]
        for i,s in enumerate(sections,1):
            self.progress=dict(done=i-1,total=len(sections),text=f"Writing table {i} of {len(sections)}")
            path=f"section-{i:03}"
            s.df.to_csv(out/(path+".csv"),index=False)
            (out/(path+".gates.json")).write_bytes(jsonbytes(s.rules))
            (out/(path+".analysis.json")).write_bytes(jsonbytes(dict(populations=s.populations,log=s.logs,
                    stale=s.dirty,metadata=s.meta)))
            manifest.append({**{k:s.meta[k] for k in META},"path":path+".csv"})
        pd.DataFrame(manifest).to_csv(out/"manifest.csv",index=False)
        if self.analysis:
            shutil.copytree(self.analysis,out/"spatial")
            for i,folder in enumerate(self.jobs[:-1],1):
                shutil.copytree(folder,out/"previous-runs"/str(i))
        if self.ifm:
            from immunoscore import write_report
            for report in self.ifm:
                write_report(out/"immunoscore"/str(report["run"]),report)
        for i,stats in enumerate(self.advanced,1):
            folder=out/"advanced"/str(i)
            folder.mkdir(parents=True)
            (folder/"analysis.json").write_bytes(jsonbytes(stats))
            for key in ("pca","delaunay","interaction"):
                if stats[key]:pd.DataFrame(stats[key]).to_csv(folder/(key+".csv"),index=False)
        return self.archive(out,"Mosaic-batch.zip")

    def dispatch(self,p):
        a=p["action"]
        if a.startswith("update_"):
            import incremental
            return incremental.dispatch(self,p)
        if a.startswith("project_"):
            import projects
            return projects.dispatch(self,p)
        if a.startswith("demo_"):
            import tutorial_demo
            return tutorial_demo.dispatch(self,p)
        if a in ("profile_inspect","profile_run","report_add","report_revise","report_status"):
            import studio
            return studio.dispatch(self,p)
        if a.startswith("mosaic_"):
            import mosaic_batch
            return mosaic_batch.dispatch(self,p)
        if a == "cell_example":
            from cell_prepare import example
            return example(self)
        if a == "cell_example_csv":
            return self.download(BASE / "demo" / "Single-cell-study.csv")
        if a == "cohort_trace":
            from patient_trace import trace
            run = self.cohort.history.get(p.get("run")) if self.cohort else None
            if not run:
                raise ValueError("Select a report from this session.")
            return trace(run["coded"], p)
        if a in ("cohort_inspect","cohort_run"):
            from cohort import Reports
            if self.cohort is None:
                self.cohort=Reports(self)
            return self.cohort.inspect(p) if a=="cohort_inspect" else self.cohort.run(p)
        if a=="state":return self.state()
        if a=="load":return self.load(p)
        if a=="edit":return self.edit(p)
        if a=="summary":
            f=p["file"]
            rows=cells._grid(cells._rows(blob(f),f["name"]))
            names=next(rows)
            data=[dict(zip(names,(v.strip() or None for v in row))) for row in rows]
            if not data:
                raise ValueError("Provide at least one row of plot data.")
            return {"columns":names,"rows":data}
        if a=="manifest":
            return {"rows":list(csv.DictReader(io.StringIO(blob(p["file"]).decode("utf-8-sig"))))}
        if a=="data":
            return self.sections[p["id"]].df.to_json(orient="split",index=False,double_precision=14).encode()
        sections=[self.sections[i] for i in p.get("ids_sections",list(self.sections))]
        if not sections: raise ValueError("Select at least one section.")
        if a=="remove":
            for sec in sections:self.sections.pop(sec.meta["id"])
            self.reports={};self.analysis=self.lda=None;self.jobs=[];self.advanced=[];self.ifm=[]
            return self.state()
        if a=="ifm":return self.immunoscore(p,sections)
        if a=="patients":
            from patient import compare
            return compare(sections,p)
        if a=="advanced":return self.analyze(p,sections)
        if a=="run":return self.run(p,sections)
        if a=="figure":return self.figure(p,sections)
        if a=="export":return self.export(p,sections)
        return self.mutate(p,sections)
