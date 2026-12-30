"""Local report sessions. Only aggregate or explicitly coded products leave this module."""
from datetime import datetime, timezone
import base64
import csv
import hashlib
import json
import secrets

import numpy as np
import pandas as pd

from cohort_import import check_name, joint_gate, read_summaries, SCOPES, summary_archive
import cell_prepare
import cell_review
import mosaic_audit
import report_csv
import publication
from workspace import blob, jsonbytes, Section, VERSION

FAMILIES = ("gate","double","mean","topic","ifm","pair","graph")
CALLS = ["CD3ep","CD8ap","SMAp","CD45p","PD_L1p","CD4p"]


def example():
    """Independent synthetic specimens with explicit compartments and a held-out batch."""
    rng = np.random.default_rng(182)
    sections = []
    for i in range(12):
        arm = i % 2
        grid = np.indices((24, 24)).reshape(2,-1).T*13 + rng.uniform(-2,2,(576,2))
        x,y = (grid+3).T
        inside = np.hypot(x-150,y-150)<122
        center = np.hypot(x-150,y-150)<88
        margin = ~center & (np.hypot(x-150,y-150)<150)
        immune = (x+y/2 > 205)
        d = pd.DataFrame(dict(CellID=np.arange(len(x))+1, Xt=x, Yt=y,
                              Region=np.select([center,margin],[1,2],0), ROI=inside.astype(int),
                              QC_Pass=(rng.random(len(x))>.025).astype(int)))
        for j,marker in enumerate(CALLS):
            prob = .08 + rng.uniform(0,.14) + (.21*immune if j!=2 else .24*margin)
            prob += (.09 if arm==0 else -.04) * (1 if j!=2 else -1)
            d[marker] = (rng.random(len(x)) < prob).astype(int)
        d["CD3epCD8ap"] = d.CD3ep * d.CD8ap
        d["Phenotype"] = np.select([d.CD3ep.eq(1), d.SMAp.eq(1)],["T cells","Stroma"],"Other")
        sections.append(Section(d,dict(dataset="Synthetic",slideName=f"S{i+1}",patient=f"P{i+1}",
            sample=f"M{i+1}",cohort="A" if arm==0 else "B",source="First" if i<8 else "Added",
            batch=str(i//4+1),role="train" if i<8 else "apply", units="um")))
    return sections


def _meta(s):
    m = s.meta
    return dict(patient=m["patient"], slide=m["slideName"], sample=m.get("sample") or m["slideName"],
                source=m.get("source") or m["dataset"], batch=m.get("batch",""),
                timepoint=m["timepoint"], group=m.get("response") or m.get("cohort",""),
                n=len(s.df),scope="Whole")


def _maps(rows, registry):
    """Keep session codes stable when a newly added label sorts before an old one."""
    mapping = {}
    for k,title in (("group","Group"),("source","Source"),("batch","Batch"),("timepoint","Visit")):
        found = sorted(set(r[k] for r in rows if r[k]))
        codes = registry.setdefault(k, {})
        for v in found:
            if v not in codes:
                codes[v] = v if k=="group" and v in ("R","NR","A","B","C","D") else f"{title} {len(codes)+1}"
        mapping[k] = {v:codes[v] for v in found}
    return mapping


def _fingerprint(section):
    m={k:v for k,v in section.meta.items() if k!="id"}
    h=hashlib.sha256(jsonbytes([m,section.rules,list(section.df)]))
    h.update(pd.util.hash_pandas_object(section.df,index=False).values.tobytes())
    return h.hexdigest()


def _write_csv(path, records):
    if not records:
        return
    fields=list(dict.fromkeys(k for r in records for k in r))
    with path.open("w",encoding="utf-8-sig",newline="") as file:
        writer=csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for row in records:
            writer.writerow({k:"'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v
                             for k,v in row.items()})


def _scope_key(r):
    return [r["set"],r["scope"],r["feature"]]


def _change(previous, now):
    if not previous:
        return [], []
    before = {tuple(_scope_key(r)):r for r in previous}
    changed=[]
    for r in now:
        old=before.pop(tuple(_scope_key(r)),None)
        if old and all(r[k]==old[k] for k in ("na","nb","a","b","effect","low","high","q")):
            continue
        item={k:r[k] for k in ("set","scope","feature")}
        for k in ("na","nb","a","b","effect","low","high","q"):
            item["old_"+k]=old[k] if old else None
            item["new_"+k]=r[k]
        changed.append(item)
    changed.extend(dict(set=k[0],scope=k[1],feature=k[2],status="removed") for k in before)
    return [f"{len(changed)} results changed, appeared or disappeared since the selected run. See changes.csv." if changed
            else "No numerical changes versus the selected run."],changed


class Reports:
    def __init__(self, workspace):
        self.ws=workspace
        self.history={}
        self.codes={}
        self.labels={}
        self.area_codes={}
        self.study=None

    def _code(self,k,v):
        if (k,v) not in self.codes:
            self.codes[k,v]=k+secrets.token_hex(6)
        return self.codes[k,v]

    def inspect(self, request):
        kind=request["kind"]
        source=None
        if kind=="summary":
            files=[(f["name"],blob(f),f.get("scope")) for f in request.get("files",[])]
            if any(name.lower().endswith(".zip") for name,_,_ in files):
                if len(files)!=1:
                    raise ValueError("Select the coded ZIP alone, or select its individual tables.")
                files=summary_archive(files[0][1])
            source=read_summaries(files)
            meta=[r for r in source["rows"] if r["scope"]=="Whole"]
            features=sorted({f for row in source["rows"] for f in row["values"]})
            columns=[]; binary=[]; sections=[]
            hashes=[hashlib.sha256(data).hexdigest() for _,data,_ in files]
        elif kind in ("demo","cells"):
            sections=example() if kind=="demo" else list(self.ws.sections.values())
            if not sections:
                raise ValueError("Import cells or summaries before starting a report.")
            if any(s.meta["demo"] for s in sections) and not all(s.meta["demo"] for s in sections):
                raise ValueError("Remove the demo copies before analyzing imported patients.")
            meta=[_meta(s) for s in sections]
            if any(not r["patient"] for r in meta):
                raise ValueError("Set each patient ID in Data, or import a batch manifest.")
            columns=list(dict.fromkeys(k for s in sections for k in s.df))
            binary=[c for c in columns if c.endswith("p") and c not in ("ROI","Group")
                    and all(c not in s.df or s.df[c].isin([0,1]).all() for s in sections)]
            features=[];hashes=[_fingerprint(s) for s in sections]
        else:
            raise ValueError("Unknown study input.")
        maps=_maps(meta,self.labels.setdefault(kind,{}))
        native,roi_codes=mosaic_audit.inspect(sections,self.area_codes)
        if native:
            imported={g for section in sections for g in getattr(section,"mosaic",{}).get("gates",[])}
            binary=list(dict.fromkeys(native["gates"]+[c for c in binary if c not in imported
                        and not c.lower().startswith(("roi_","qc_")) and c.lower()!="group"]))
        review=cell_review.review(sections) if kind=="cells" else None
        simulation=any(getattr(s,"simulation",False) for s in sections)
        if simulation and not all(getattr(s,"simulation",False) for s in sections):
            raise ValueError("Remove the simulated study before adding real data.")
        token=secrets.token_hex(10)
        demo=any(s.meta["demo"] for s in sections)
        self.study=dict(kind=kind,source=source,sections=sections,hashes=hashes,maps=maps,token=token,demo=demo,
                        features=features,columns=columns,mosaic=native,rois=roi_codes,review=review,simulation=simulation)
        import regional
        areas = regional.inspect(self.study, self.area_codes, self) if kind == "cells" else None
        fields = set(columns)
        return dict(token=token,kind=kind,review=review,simulation=simulation,mosaic=native,fields=columns,gates=binary,features=features,
                    joint_gates=[g for g in binary if joint_gate(g, fields)],
                    regional=areas,
                    labels={key:[dict(value=v,label=k) for k,v in table.items()] for key,table in maps.items()},
                    patients=len(set(r["patient"] for r in meta)),slides=len(set((r["source"],r["slide"]) for r in meta)),
                    samples=len(set((r["patient"],r["sample"]) for r in meta)),sections=len(meta),
                    cells=sum(r["n"] for r in meta),copies=demo,
                    regions=sorted({r["scope"] for r in source["rows"]}) if source else [],
                    warnings=(source or native).get("warnings",[]))

    def _coded(self, rows):
        for row in rows:
            values={k:self.study["maps"][k].get(row[k],"") for k in self.study["maps"]}
            slide=(row["source"],row["slide"])
            yield {**row,**values,"patient":self._code("P",row["patient"]),
                   "slide":self._code("S",slide), "sample":self._code("M",(row["patient"],row["sample"])),
                   "section":self._code("F",(slide,row.get("section","")))}

    def _options(self,raw):
        s=self.study
        mode=raw.get("mode","groups")
        labels=s["maps"]["timepoint" if mode=="paired" else "group"].values()
        if mode!="descriptive" and any(raw.get(k) not in labels for k in ("a","b")):
            raise ValueError("Choose available groups or timepoints.")
        if s["demo"] and mode!="descriptive":
            raise ValueError("Exemplar copies can only be summarized descriptively.")
        if raw.get("primary") and raw["primary"] not in s["maps"]["source"].values():
            raise ValueError("Review the source selection for this cohort.")
        if raw.get("timepoint") and raw["timepoint"] not in s["maps"]["timepoint"].values():
            raise ValueError("Review the timepoint selection.")
        cfg=dict(mode=mode,a=raw.get("a") if mode!="descriptive" else "All",
                 b=raw.get("b") if mode!="descriptive" else "",timepoint=raw.get("timepoint","") if mode!="paired" else "",
                 primary=raw.get("primary",""),repeat=raw.get("repeat","equal"),
                 min_cells=int(raw.get("min_cells",1)), scopes=[k for k in SCOPES if k in raw.get("scopes",SCOPES)],
                 families=[k for k in FAMILIES if k in raw.get("families",FAMILIES)])
        if cfg["min_cells"]<1 or not cfg["scopes"] or not cfg["families"]:
            raise ValueError("Select regions and measurements, and a positive minimum cell count.")
        for k in ("sensitivity","volcano","figures"):
            cfg[k]=bool(raw.get(k))
        if s["kind"]!="summary":
            for k in ("lda","ifm","graph","qc"):
                cfg[k]=bool(raw.get(k))
            for k,d in (("markers",CALLS if s["kind"]=="demo" else []),("lda_markers",CALLS if s["kind"]=="demo" else [])):
                cfg[k]=[check_name(m) for m in raw.get(k,d)]
            if raw.get("preparation"):
                if s["kind"]!="cells":
                    raise ValueError("Only single-cell tables support report-time gating.")
                cfg["preparation"]=cell_prepare.validate(raw["preparation"],s)
            for k in ("roi","phenotype"):
                cfg[k]=check_name(raw[k]) if raw.get(k) else ""
            cfg.update(topics=int(raw.get("topics",3)),window=float(raw.get("window",100)),
                       permutations=int(raw.get("permutations",99)),distance=float(raw.get("distance",30)))
            if not (2<=cfg["topics"]<=64 and 1<=cfg["permutations"]<=9999 and 0<cfg["window"]<=1e6 and 0<cfg["distance"]<=1e6):
                raise ValueError("Check topic count, distances or permutation count.")
            if cfg["ifm"] and raw.get("ifm_config"):
                f=raw["ifm_config"]
                if f.get("model") not in ("IFM1","IFM2","both","custom") or f.get("method") not in ("orion","median","frozen","script"):
                    raise ValueError("Check the IFM model and threshold source.")
                conf={k:check_name(str(f[k])) for k in ("regions","column","ct","im","model","method","tumor") if f.get(k)!="" and k in f}
                conf["markers"]={check_name(k):check_name(v) for k,v in f.get("markers",{}).items() if v}
                if conf["model"]=="custom":
                    conf["terms"]=[dict(marker=check_name(t["marker"]),region=check_name(t["region"])) for t in f["terms"]]
                if conf["regions"]=="knn":
                    conf.update(k=int(f.get("k",25)), width=float(f.get("width",100)))
                if "reference" in f:
                    from immunoscore import models, region_method
                    frozen=f["reference"]
                    # Retain only the numerical reference and its component definitions.
                    if frozen.get("format")!="Mosaic-IFM-1" or frozen.get("region_method")!=region_method(conf):
                        raise ValueError("Incompatible IFM region definition.")
                    ref={}
                    for name,terms in models(conf).items():
                        item=frozen["models"][name]
                        if item["terms"]!=[list(t) for t in terms]:
                            raise ValueError("Mismatched IFM marker order.")
                        ref[name]=dict(terms=item["terms"],cutoffs=[float(v) for v in item["cutoffs"]],n_reference=int(item["n_reference"]) if item.get("n_reference") is not None else None)
                    conf["reference"]=dict(format="Mosaic-IFM-1",region_method=region_method(conf),models=ref)
                cfg["ifm_config"]=conf
        if raw.get("regional"):
            import regional
            regional.configure(s, cfg, raw["regional"])
        return cfg

    def run(self, req):
        from cohort_pdf import render
        from cohort_cells import from_cells
        from cohort_stats import compute
        ws=self.ws
        study=self.study
        if not study or req.get("token")!=study["token"]:
            raise ValueError("Refresh the cohort before running this study.")
        cfg=self._options(req["settings"])
        folder=ws.newdir()
        coded=folder/"coded";coded.mkdir()
        def step(i,text):
            ws.progress=dict(done=i,total=5,text=text)
        step(1,"Computing section measurements…")
        if study["kind"]=="cells":
            if [_fingerprint(s) for s in ws.sections.values()]!=study["hashes"]:
                raise ValueError("The workspace changed. Refresh the cohort to include the latest edits.")
        if study["source"]:
            source=study["source"]
        else:
            opts=dict(cfg)
            if req.get("lda_model"):
                opts["lda_model"]=req["lda_model"]
            def selected(s):
                m=_meta(s)
                def label(k):
                    return study["maps"][k].get(m[k],"")
                if cfg["primary"] and not cfg["sensitivity"] and label("source")!=cfg["primary"]:
                    return False
                if cfg["timepoint"] and label("timepoint")!=cfg["timepoint"]:
                    return False
                return cfg["mode"]=="descriptive" or label("group" if cfg["mode"]=="groups" else "timepoint") in (cfg["a"],cfg["b"])
            included=[s for s in study["sections"] if selected(s)]
            included=cell_prepare.prepare(included,cfg)
            if study["review"]:
                opts["continuous"]={m["name"] for m in study["review"]["markers"] if not m["binary"]}
            mosaic_audit.configure(study,included,opts)
            if cfg.get("regional"):
                import regional
                regional.resolve(study, opts)
            source=from_cells(included,opts,coded)
            mosaic_audit.audit(self,included,cfg,source,coded)
            rules=cfg.get("preparation",{}).get("gates",[])
            if rules:
                terms=[f"{r['marker']} {r['op']} {r['threshold']:g}" for r in rules]
                source["methods"].append("Raw marker cutoffs for this report only. "+", ".join(terms)+". Missing values remain uncalled.")
            if cfg["ifm"] and cfg["sensitivity"] and len(study["maps"]["source"])>1:
                source["methods"].append("All included sources use one IFM reference. Cohort medians include eligible specimens from all selected sources.")
        step(2,"Matching patients and estimating uncertainty…")
        rows=list(self._coded(source["rows"]))
        if study["demo"]:
            # The copies represent one patient and field, even in the descriptive report.
            for row in rows:
                row["patient"]=rows[0]["patient"]
                row["sample"]=rows[0]["sample"]
        mode=cfg["mode"]
        def arm(r):
            return r["group"] if mode=="groups" else r["timepoint"] if mode=="paired" else "All"
        def include(r):
            return (not cfg["timepoint"] or cfg["timepoint"]==r["timepoint"]) and arm(r) in (cfg["a"],cfg["b"]) and bool(arm(r))
        matched=[r for r in rows if include(r)]
        primary=[r for r in matched if not cfg["primary"] or r["source"]==cfg["primary"]]
        eligible=[r for r in matched if cfg["sensitivity"] or not cfg["primary"] or r["source"]==cfg["primary"]]
        for row in eligible:
            row["values"]={k:v for k,v in row["values"].items() if k.split(":",1)[0] in cfg["families"]}
        stats=compute([r for r in eligible if r["scope"] in cfg["scopes"]],cfg)
        results=stats["results"]
        warnings=list(source["warnings"])+stats["warnings"]
        if study["kind"]=="demo" or study["simulation"]:
            warnings.insert(0,"Simulated cohort. These data illustrate the reporting workflow only.")
        if study["demo"]:
            warnings.insert(0,"Exemplar copies duplicate one field. Counts include repeated cells. No patient tests were run.")
        whole=[r for r in primary if r["scope"]=="Whole"]
        counts=[]; batches=[]
        for label in [cfg["a"],cfg["b"]]:
            if not label: continue
            members=[r for r in whole if arm(r)==label]
            if not members: raise ValueError("An analysis group has no whole-section data for this source.")
            counts.append(dict(group=label,patients=len({r["patient"] for r in members}),
                          samples=len({r["sample"] for r in members}),slides=len({r["slide"] for r in members}),
                          cells=sum(r["n"] for r in members)))
            for batch in sorted(set(r["batch"] for r in members if r["batch"])):
                x=[r for r in members if r["batch"]==batch]
                batches.append(dict(batch=batch,group=label,slides=len({r["slide"] for r in x}),cells=sum(r["n"] for r in x)))
        regions=[]
        for scope in SCOPES:
            x=[r for r in primary if r["scope"]==scope]
            if x:
                regions.append(dict(scope=scope,slides=len({r["slide"] for r in x}),cells=sum(r["n"] for r in x)))
        if study["kind"]=="summary" and any(r["family"]=="topic" for r in results) and not source.get("weights"):
            warnings.append("Imported topic fractions require a shared fitted model. Its identity cannot be verified from fractions alone.")
        if len(whole)>sum(c["patients"] for c in counts):
            warnings.append("Some patients contribute multiple sections. The repeat rule applies within each patient.")
        if len(counts)>1 and min(c["patients"] for c in counts)<5:
            warnings.append("A group has fewer than five patients. Check disclosure risks before sharing.")
        if cfg["sensitivity"] and len(set(r["source"] for r in eligible))>1:
            warnings.append("Pooled and source-specific sets overlap. These are sensitivity comparisons.")
        if mode=="paired":
            warnings.append("Overview counts precede pairing. Each paired test uses complete patient pairs for that feature.")
        if any(len({r["group"] for r in whole if r["batch"]==b})==1 for b in {r["batch"] for r in whole if r["batch"]}) and mode=="groups":
            warnings.append("At least one batch contains only one comparison group. Review possible batch effects.")
        previous=self.history.get(req.get("previous"))
        compare=("kind","mode","a","b","timepoint","primary")
        recipe=dict(cfg,version=VERSION,kind=study["kind"])
        if req.get("previous") and previous is None:
            raise ValueError("That comparison run is unavailable in this session.")
        if previous and any(previous["recipe"].get(k)!=recipe.get(k) for k in compare):
            raise ValueError("Use the same input type, arms, visit and primary source to compare runs.")
        # Never reconcile topics across a refit just because topic numbers match.
        recipe["usesFrozenLDA"]=bool(cfg.get("lda") and req.get("lda_model"))
        basis=hashlib.sha256(jsonbytes([source.get("weights") or study["hashes"],cfg.get("window")])).hexdigest()
        if previous and any(r["family"]=="topic" for r in results) and previous["basis"]!=basis:
            raise ValueError("Topic model or unverified summary inputs changed. Reuse the same fitted LDA or start a separate run.")
        if previous and any(not codes.items() <= study["maps"][k].items()
                            for k,codes in previous["labels"].items()):
            raise ValueError("A previous group, visit, source or batch is missing or recoded. Review labels and start a separate run.")
        # Re-estimated cohort medians can change even when the IFM names do not.
        immune = {name:tuple((c["marker"],c["column"],c["region"],c["cutoff"]) for c in parts)
                  for row in eligible for name,parts in row.get("ifm_components",{}).items()}
        if previous and any(immune[k]!=previous["immune"][k] for k in immune.keys() & previous["immune"].keys()):
            raise ValueError("IFM markers or cutoffs changed. Reuse the earlier reference.json and gates, or start a separate run.")
        if previous and previous["graph"] and source.get("graph_basis") and previous["graph"]!=source["graph_basis"]:
            raise ValueError("Graph phenotype codes or edge settings changed. Review the definitions and start a separate run.")
        changes=[]
        methods=list(source["methods"])
        repeat_text={"equal":"Equal section means","weighted":"Cell-weighted means","reject":"Single specimen, equal section means"}
        methods.append(f'{repeat_text[cfg["repeat"]]} within patients. Minimum eligible cells per measurement: {cfg["min_cells"]}.')
        if mode!="descriptive":
            methods.append("Two-sided "+("Wilcoxon signed-rank" if mode=="paired" else "Mann-Whitney U")+" tests. 10,000 patient bootstrap draws (seed 42). BH within feature family, tissue scope and analysis set.")
        step(3,"Rendering the cohort report…")
        report=dict(mode=mode,primary=stats["primary"],a=cfg["a"],b=cfg["b"],results=results,counts=counts,
                    regions=regions,batches=batches,changes=changes,methods=methods,warnings=warnings,
                    weights=source.get("weights") if "topic" in cfg["families"] else {},volcano=cfg["volcano"])
        import studio
        # Base measurements remain immutable when the user edits a PDF outline.
        ids=[s.meta["id"] for s in included] if study["kind"]=="cells" else []
        if cfg.get("regional"):
            report["regional"] = regional.analyze(eligible, cfg, report, coded)
        def combined_results(value):
            extra = value.get("regional", {}).get("results", [])
            present = {tuple(_scope_key(r)) for r in value["results"]}
            return [*value["results"], *(r for r in extra if tuple(_scope_key(r)) not in present)]
        changes, deltas = _change(combined_results(previous["base"]) if previous else None, combined_results(report))
        report["changes"] = changes
        _write_csv(coded/"patients.csv",stats["patients"])
        _write_csv(coded/"results.csv",[{k:v for k,v in r.items() if k not in ("values_a","values_b")} for r in results])
        _write_csv(coded/"changes.csv",deltas)
        _write_csv(coded/"exclusions.csv",source.get("exclusions",[]))
        measurements=[];components=[]
        for r in eligible:
            if r["scope"] not in cfg["scopes"]:continue
            meta={k:r[k] for k in ("source","batch","slide","section","sample","patient","group","timepoint","scope")}
            for key,value in r["values"].items():
                measurement=dict(**meta,feature=key,value=value,denominator=r.get("denominators",{}).get(key,r["n"]),
                            numerator=r.get("numerators",{}).get(key),**r.get("graph_tests",{}).get(key,{}))
                measurements.append(measurement)
                for component in r.get("ifm_components",{}).get(key,[]):
                    components.append(dict(**meta,feature=key,**component))
        _write_csv(coded/"measurements.csv",measurements)
        _write_csv(coded/"ifm_components.csv",components)
        if "_update" in req:
            import update_report
            update_report.audit(self, req, previous, report, coded, recipe)
        report["_simulated"] = study["kind"]=="demo" or study["simulation"]
        base=dict(report)
        studio.attach(ws,req,report,coded,ids,study["kind"])
        publication.prepare(req,report,coded,recipe)
        pages=render(report,folder,figures=cfg["figures"])
        studio.record_layout(report,recipe)
        publication.export(report,coded)
        step(4,"Assembling coded exports…")
        run_id=secrets.token_hex(4)
        stamp=datetime.now(timezone.utc).isoformat(timespec="seconds")
        settings=coded/"recipe.json"
        settings.write_bytes(jsonbytes(recipe))
        provenance=dict(run=run_id,created=stamp,version=VERSION,inputs=study["hashes"],methods=methods,
                        warnings=warnings,counts=counts,regions=regions,changes=changes,previous=req.get("previous"))
        if "update" in report:
            provenance["update"] = report["update"]["summary"]
        if req.get("lda_model"):
            raw_model = req["lda_model"]
            if isinstance(raw_model, dict):
                raw_model = raw_model["data"]
            provenance["lda_sha256"]=hashlib.sha256(base64.b64decode(raw_model)).hexdigest()
        (coded/"run.json").write_bytes(jsonbytes(provenance))
        tables=report_csv.downloads(ws,coded,report)+studio.extra_tables(ws,coded)
        entry=dict(tables=tables,id=run_id,created=stamp,counts=counts,regions=regions,warnings=warnings,changes=changes,
                   recipe=recipe,pages=[ws.download(p)["download"] for p in pages],
                   report=ws.download(folder/"report.pdf"),settings=ws.download(settings),
                   data=ws.archive(coded,f"coded-{run_id}.zip"),tests=len(results))
        if cfg["figures"]:
            entry["figures"]=ws.archive(folder/"figures",f"figures-{run_id}.zip")
        entry.update(outline=report.get("_outline",[]),added=report.get("_added",[]))
        publication.register(ws,entry,report,coded)
        if report.get("update"):
            entry["update"] = report["update"]["summary"]
        self.history[run_id]=dict(coded=coded,results=results,recipe=recipe,basis=basis,labels=study["maps"],
                                  base=base,ids=ids,entry=entry,snapshot=studio._snapshot(ws,ids),
                                  immune=immune,graph=source.get("graph_basis"))
        step(5,"Report ready")
        return entry
