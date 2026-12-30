"""Report drafts, immutable analysis attachments and one-section profiles."""
from copy import deepcopy
from datetime import datetime, timezone
import math
import json
import re
import secrets
import shutil

import pandas as pd

from workspace import VERSION, jsonbytes
import cell_prepare
import cell_review
import cohort_pdf
import publication
from cohort import _fingerprint
from figures import _LOCK


def _snapshot(ws, ids):
    by_id={s.meta["id"]:s for s in ws.sections.values()}
    return {sid:(list(by_id[sid].df),_fingerprint(by_id[sid])) for sid in ids}


def _fresh(ws, saved):
    by_id={s.meta["id"]:s for s in ws.sections.values()}
    return all(sid in by_id and ws._current_fingerprint(by_id[sid],cols)==value
               for sid,(cols,value) in saved.items())


def add(ws, payload):
    """Save an analysis as computed. Later page edits never refit a model."""
    from analysis_blocks import build
    spec=payload["spec"]
    if not isinstance(spec,dict):
        raise ValueError("Choose an analysis to add.")
    code=secrets.token_hex(6)
    folder=ws.newdir()
    with _LOCK:
        block=build(ws,spec,folder,"analysis_"+code)
        if not block["pages"]:
            raise ValueError("This analysis has no results to include.")
        path=folder.parent/(code+".png")
        block["pages"][0].fig.savefig(path,dpi=80,facecolor="white")
    ids=list(dict.fromkeys(block.get("sections",[])))
    if any(sid not in ws.sections for sid in ids):
        raise ValueError("Refresh this analysis from the current workspace.")
    ws.attachments[code]=dict(block=block,folder=folder,saved=_snapshot(ws,ids))
    return dict(id=code,title=block["title"],sections=ids,pages=len(block["pages"]),
                preview=ws.download(path)["download"])


def _layout(rows):
    if not isinstance(rows,list) or len(rows)>200:
        raise ValueError("Choose a valid report outline.")
    out={}
    for row in rows:
        if not isinstance(row,dict) or not re.fullmatch(r"[a-z0-9_]{1,64}",str(row.get("key",""))):
            raise ValueError("Invalid report section.")
        key=row["key"]
        caption=" ".join(str(row.get("caption","")).split())
        if len(caption)>140 or len(list(cohort_pdf._wrap(caption,532,8)))>2:
            raise ValueError("Shorten each report caption to two lines or less.")
        if key in out:raise ValueError("Each section can appear only once.")
        out[key]=dict(caption=caption,visible=bool(row.get("visible",True)),
                      auto=bool(row.get("auto","visible" not in row)))
    return out


def attach(ws, req, report, coded, ids, kind):
    layout=_layout(req.get("layout",[]))
    report.update(_layout=layout,_analyses=[],_added=[])
    selected=req.get("added",[])
    if not isinstance(selected,list) or len(set(selected))!=len(selected) or len(selected)>100:
        raise ValueError("Select up to 100 distinct saved analyses.")
    for code in selected:
        item=ws.attachments.get(code)
        if not item:
            raise ValueError("Add the requested analysis again in this session.")
        block=item["block"]
        key=block["key"]
        # An excluded attachment contributes neither a page nor a source file.
        if not layout.get(key,{}).get("visible",True):
            continue
        if kind in ("summary","demo") or not set(item["saved"]).issubset(ids):
            raise ValueError("This analysis belongs to different input sections. Remove it or choose matching input.")
        if not _fresh(ws,item["saved"]):
            raise ValueError("A saved analysis is out of date. Remove it and add the updated result.")
        shutil.copytree(item["folder"],coded/key)
        report["_analyses"].append(dict(block,pages=map(deepcopy,block["pages"])))
        report["_added"].append(code)


def record_layout(report,recipe):
    if report.get("_outline"):
        recipe["layout"]=[{k:r[k] for k in ("key","visible","caption","auto") if k in r}
                          for r in report["_outline"]]
    if report.get("_added"):
        recipe["saved_analyses"]=len(report["_added"])


def extra_tables(ws,coded):
    return [dict(ws.download(path),label="Added analysis · "+path.stem.split("_",2)[-1].replace("_"," "))
            for path in sorted(coded.glob("analysis_*/*.csv"))]


def _regions(section, review):
    """Only the local selector sees region names or categorical labels."""
    cols=list(section.df)
    native=[r["column"] for r in getattr(section,"mosaic",{}).get("roi",[])]
    available=set(review["rois"]+review["compartments"]+review["ctMasks"]+review["imMasks"]+native)
    available.update(c for c in cols if c.lower() in ("region","roi","roi_id","compartment","area_label","tissue_region"))
    options=[]
    for col in cols:
        if col not in available:continue
        if section.dirty and col in section.spatial_cols:continue
        series=section.df[col]
        if series.hasnans:continue
        binary=series.isin([0,1]).all()
        if binary:
            options.append(dict(name=col,column=col,value=None,n=int(series.eq(1).sum()),default=col!="ROI"))
        elif series.nunique()<=256:
            for val,n in series.value_counts(sort=False).items():
                if isinstance(val,float) and not math.isfinite(val):continue
                options.append(dict(name=f"{col} · {val}",column=col,value=str(val),n=int(n),default=str(val) not in ("0","0.0")))
    # A single binary mask can be compared with its complement.
    if len(options)==1 and options[0]["value"] is None:
        item=options[0]
        item["default"]=True
        if item["n"]<len(section.df):
            options.append(dict(name="Outside "+item["column"],column=item["column"],value="0",
                                n=len(section.df)-item["n"],default=True))
    return options


def inspect(ws,req):
    s=ws.sections.get(req.get("id"))
    if s is None:raise ValueError("Load or select one section.")
    rev=cell_review.review([s])
    options=_regions(s,rev)
    return dict(id=s.meta["id"],fingerprint=_fingerprint(s),review=rev,columns=list(s.df),
                choices=[dict(index=i,name=o["name"],n=o["n"],selected=o["default"]) for i,o in enumerate(options)],
                simulation=bool(getattr(s,"simulation",False)))


def _profile_inputs(ws,req):
    info=inspect(ws,req)
    s=ws.sections[info["id"]]
    if (not req.get("fingerprint") or (req["fingerprint"]!=info["fingerprint"] and
            ws._current_fingerprint(s,req.get("columns",[]))!=req["fingerprint"])):
        raise ValueError("The cell data changed. Reopen the slide to review updated markers and regions.")
    r=info["review"]
    cfg=req["settings"]
    mode=cfg["mode"]
    if mode not in ("slide","roi"):raise ValueError("Choose a slide or ROI profile.")
    keys=cfg.get("regions",[]) if mode=="roi" else []
    options=_regions(s,r)
    if not isinstance(keys,list) or any(type(i) is not int or not 0<=i<len(options) for i in keys) or len(set(keys))!=len(keys):
        raise ValueError("Check the selected regions.")
    rois=[dict(column=options[i]["column"],value=options[i]["value"],label=f"ROI {j+1}") for j,i in enumerate(keys)]
    preparation=cell_prepare.validate(cfg.get("preparation",{"gates":[]}),info)
    valid={k["name"] for k in r["markers"]}|{g["marker"]+"p" for g in preparation["gates"]}
    markers=cfg.get("markers")
    if not isinstance(markers,list) or not markers or not set(markers)<=valid:
        raise ValueError("Select available marker measurements. Refresh your input if columns changed.")
    if cfg.get("phenotype") and cfg["phenotype"] not in r["phenotypes"]:
        raise ValueError("Choose an available classification column.")
    focus=cfg.get("focus") or markers[0]
    if focus not in markers:raise ValueError("Include the focus marker among your measurements.")
    recipe=dict(version=VERSION,kind=mode,mode=mode,markers=markers,focus=focus,qc=bool(cfg.get("qc")),
                phenotype=cfg.get("phenotype",""),regions=keys,preparation=preparation,figures=bool(cfg.get("figures")))
    working=dict(recipe,rois=rois,continuous=[m["name"] for m in r["markers"] if not m["binary"]])
    return cell_prepare.prepare([s],working)[0],working,recipe


def profile(ws,req):
    import profile_report
    section,working,recipe=_profile_inputs(ws,req)
    folder=ws.newdir()
    coded=folder/"coded"
    coded.mkdir()
    sid=section.meta["id"]
    ws.progress=dict(text="Calculating regional measurements…",done=1,total=3)
    with _LOCK:
        blocks,warnings=profile_report.build(section,working,coded)
        report=dict(_profile=[(b["key"],b["title"],b["pages"]) for b in blocks],
                    _name="Slide profile" if recipe["kind"]=="slide" else "Region comparison",
                    primary="One section",warnings=warnings,_simulated=getattr(section,"simulation",False))
        attach(ws,req,report,coded,[sid],recipe["kind"])
        publication.prepare(req,report,coded,recipe)
        ws.progress=dict(text="Rendering pages…",done=2,total=3)
        pages=cohort_pdf.render(report,folder,recipe["figures"])
    record_layout(report,recipe)
    publication.export(report,coded)
    total=int(section.df.QC_Pass.eq(1).sum()) if recipe["qc"] else len(section.df)
    run=secrets.token_hex(4)
    stamp=datetime.now(timezone.utc).isoformat(timespec="seconds")
    (coded/"run.json").write_bytes(jsonbytes(dict(version=VERSION,run=run,created=stamp,
        inputs=[req["fingerprint"]],warnings=warnings,eligible=total,cells=len(section.df))))
    (coded/"recipe.json").write_bytes(jsonbytes(recipe))
    labels={"measurements":"Marker measurements","region_counts":"Region coverage",
            "roi_contrasts":"ROI contrasts","composition":"Cell composition"}
    tables=[dict(ws.download(p),label=labels[p.stem]) for p in sorted(coded.glob("*.csv")) if p.stem in labels]
    local=dict(regions=[],classes=[])
    if working["rois"]:
        options=_regions(ws.sections[sid],cell_review.review([ws.sections[sid]]))
        local["regions"]=[options[i]["name"] for i in recipe["regions"]]
    if recipe["phenotype"]:
        local["classes"]=sorted(section.df[recipe["phenotype"]].astype("string").str.strip().replace("",pd.NA).dropna().unique().tolist())
    entry=dict(local=local,tables=tables+extra_tables(ws,coded),id=run,created=stamp,counts=[],regions=len(recipe["regions"]),
               warnings=warnings,changes=[],recipe=recipe,outline=report["_outline"],added=report["_added"],
               eligible=total,total=len(section.df),section=sid,tests=len(recipe["markers"]),
               pages=[ws.download(p)["download"] for p in pages],report=ws.download(folder/"report.pdf"),
               settings=ws.download(coded/"recipe.json"),data=ws.archive(coded,"profile-"+run+".zip"))
    if recipe["figures"]:entry["figures"]=ws.archive(folder/"figures","figures-"+run+".zip")
    publication.register(ws,entry,report,coded)
    ws.profiles[run]=_snapshot(ws,[sid])
    ws.progress=dict(text="Report ready",done=3,total=3)
    return entry


def revise(ws,req):
    """Recompose an immutable cohort result. No repeated bootstrap, topic or IFM fit."""
    prev=ws.cohort.history.get(req["run"]) if ws.cohort else None
    if not prev:raise ValueError("Start a fresh comparison in this session.")
    entry=prev["entry"]
    recipe=dict(entry["recipe"])
    recipe.pop("saved_analyses",None)
    folder=ws.newdir()
    coded=folder/"coded"
    shutil.copytree(prev["coded"],coded,ignore=shutil.ignore_patterns("analysis_*"))
    report=dict(prev["base"])
    if req.get("added") and recipe["kind"]=="cells" and not _fresh(ws,prev["snapshot"]):
        raise ValueError("Refresh the cohort after an input change before adding analyses.")
    attach(ws,req,report,coded,prev["ids"],recipe["kind"])
    recipe["version"]=VERSION
    publication.prepare(req,report,coded,recipe)
    pages=cohort_pdf.render(report,folder,recipe["figures"])
    record_layout(report,recipe)
    publication.export(report,coded)
    run_id=secrets.token_hex(4)
    stamp=datetime.now(timezone.utc).isoformat(timespec="seconds")
    info=json.loads((coded/"run.json").read_text(encoding="utf-8"))
    info.update(run=run_id,created=stamp,revised_from=entry["id"])
    (coded/"run.json").write_bytes(jsonbytes(info))
    (coded/"recipe.json").write_bytes(jsonbytes(recipe))
    tables=[t for t in entry["tables"] if not t["label"].startswith("Added analysis")
            and t["name"] not in publication.TABLES]
    updated=dict(entry,id=run_id,created=stamp,recipe=recipe,report=ws.download(folder/"report.pdf"),
                 outline=report["_outline"],added=report["_added"],tables=tables+extra_tables(ws,coded),
                 pages=[ws.download(p)["download"] for p in pages],settings=ws.download(coded/"recipe.json"),
                 data=ws.archive(coded,"coded-"+run_id+".zip"))
    if recipe["figures"]:updated["figures"]=ws.archive(folder/"figures","figures-"+run_id+".zip")
    publication.register(ws,updated,report,coded)
    ws.cohort.history[run_id]=dict(prev,entry=updated,recipe=recipe,coded=coded)
    return updated


def dispatch(ws,req):
    action=req["action"]
    if action=="profile_inspect":return inspect(ws,req)
    if action=="profile_run":return profile(ws,req)
    if action=="report_revise":return revise(ws,req)
    if action=="report_add":return add(ws,req)
    if action=="report_status":
        return {k:_fresh(ws,item["saved"]) for k,item in ws.attachments.items() if k in req.get("ids",[])}
    raise ValueError("Unknown report operation.")
