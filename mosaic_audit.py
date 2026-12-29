"""Native batch coverage for the local review and coded report tables."""
import pandas as pd
from cohort_cells import _measurement

UNION = "Mosaic ROI union"


def inspect(sections, registry):
    """Only the local selector receives source ROI names. Recipes store neutral codes."""
    info=[s.mosaic for s in sections if hasattr(s,'mosaic')]
    if not info:return {},{}
    names=list(dict.fromkeys(r["column"] for entry in info for r in entry['roi']))
    for name in sorted(names):
        if name not in registry:registry[name]=f"Mosaic ROI {len(registry)+1}"
    codes={name:registry[name] for name in names}
    gates=list(dict.fromkeys(g for entry in info for g in entry["gates"]))
    valid=[]
    for gate in gates:
        try:
            valid.append(_measurement(gate,set()))
        except ValueError:
            pass
    qc=[s for s in sections if 'QC_Pass' in s.df]
    warnings=list(dict.fromkeys(t for entry in info for t in entry['warnings']))
    if len(valid)<len(gates):
        warnings.append("Some gate names are reserved or resemble identifiers. Those calls stay in the cell workspace.")
    if qc and len(qc)<len(sections):
        warnings.append("Only some sections have QC calls. Requiring QC excludes sections without a pass flag.")
    options=[dict(value=code,label=f"{name} · {code}") for name,code in codes.items()]
    if names:options.insert(0,dict(value=UNION,label="Union of imported ROIs"))
    return dict(rois=options,gates=valid,areas=len(names),sections=len(info),warnings=warnings,
                qc=len(qc),passed=sum(int(s.df.QC_Pass.eq(1).sum()) for s in qc),
                checked=sum(len(s.df) for s in qc)),codes


def configure(study,sections,opts):
    """Resolve coded area selections only for computation, never in public settings."""
    if not study.get("rois"):return
    key=opts["roi"]
    if key==UNION:
        opts["union"]={s.meta["id"]:[r["column"] for r in s.mosaic['roi']]
                       for s in sections if hasattr(s,"mosaic")}
    elif key:
        reverse={code:col for col,code in study["rois"].items()}
        if key not in reverse:raise ValueError("Check the imported ROI assignment for this recipe.")
        opts["roi"]=reverse[key]


def audit(reports,sections,cfg,source,coded):
    from cohort import _write_csv,_meta
    study=reports.study
    if not study.get("mosaic") and not cfg.get("preparation"):return
    added=[r["marker"]+"p" for r in cfg.get("preparation",{}).get("gates",[])]
    calls=study["mosaic"].get("gates",[])+added
    if study.get("review"):
        calls.extend(item["name"] for item in study["review"]["markers"] if item["binary"])
    qc=[];rois=[];gates=[]
    cells=passed=review=failed=checked=0
    for s in sections:
        r=next(reports._coded([{**_meta(s),"section":s.meta["section"]}]))
        meta={k:r[k] for k in ("source","batch","slide","section","sample","patient","group","timepoint")}
        frame=s.df
        n=len(frame)
        cells+=n
        flags=frame.QC_Pass.eq(1) if "QC_Pass" in frame else None
        eligible=flags if cfg['qc'] and flags is not None else pd.Series(not cfg["qc"],index=frame.index)
        counts=dict(meta,cells=n,eligible=int(eligible.sum()),qc_available=int(flags is not None))
        if flags is not None:
            checked+=n
            counts["pass"]=int(flags.sum())
            counts["nonpass"]=n-counts["pass"]
            passed+=counts["pass"]
            if "QC_Status" in frame:
                counts["review"]=int(frame.QC_Status.eq("Review").sum())
                counts["fail"]=int(frame.QC_Status.eq("Fail").sum())
                review+=counts["review"];failed+=counts["fail"]
            for key in ("QC_Area","QC_DNA","QC_Cycle","QC_ROI"):
                if key in frame and frame[key].notna().any():
                    counts[key+"_flagged"]=int(frame[key].eq(0).sum())
        qc.append(counts)
        rois_here=getattr(s,"mosaic",{}).get("roi",[])
        union=pd.Series(False,index=frame.index)
        def roi_row(label,role,mask):
            rois.append(dict(meta,roi=label,role=role,cells=n,members=int(mask.sum()),
                             qc_pass_members=int((mask&flags).sum()) if flags is not None else None,
                             eligible_members=int((mask&eligible).sum()),eligible_cells=int(eligible.sum())))
        for item in rois_here:
            col=item["column"]
            member=frame[col].eq(1)
            union|=member
            roi_row(study["rois"][col],item["role"],member)
        if rois_here:roi_row(UNION,"union",union)
        for g in dict.fromkeys(calls):
            if g not in frame or g not in cfg["markers"]:continue
            measured=frame[g].notna()
            use=eligible&measured
            pos=frame[g].eq(1)
            nvalid=int(use.sum());npositive=int((pos&use).sum())
            gates.append(dict(meta,gate=g,cells=n,called=int(measured.sum()),positive=int(pos.sum()),
                              eligible_called=nvalid,eligible_positive=npositive,
                              eligible_fraction=npositive/nvalid if nvalid else None,
                              locked=int(g in s.rules.get('locks',[])),approved=int(g in s.rules.get('approved',[]))))
    _write_csv(coded/"batch_qc.csv",qc)
    _write_csv(coded/"roi_summary.csv",rois)
    _write_csv(coded/"gate_summary.csv",gates)
    if checked:
        status=f"QC passed {passed:,} of {checked:,} assessed cells"
        if review+failed==checked-passed:status+=f" ({review:,} review, {failed:,} fail)"
        status+=". "+("Only passing cells entered analysis." if cfg["qc"] else "No QC filter was applied.")
        if checked<cells:status+=f" {cells-checked:,} cells lacked QC."
        source["methods"].append(status)
    if cfg.get("roi"):
        source["methods"].append(f"The analysis used {cfg['roi']}. The ROI table counts overlaps in each area and once in the union.")
    for warning in study["mosaic"].get("warnings",[]):
        if warning not in source["warnings"]:source["warnings"].append(warning)
