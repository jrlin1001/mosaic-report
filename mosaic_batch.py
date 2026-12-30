"""Local, transactional import of single-cell matrices and Mosaic Data batches."""
import csv
from collections import Counter
import json
from pathlib import PurePosixPath
import re
import secrets
import shutil
import zipfile

import single_cell
import tables
from workspace import META, Section, blob

KINDS = ("qc", "membership", "geometry", "rules", "thresholds")
INPUTS = {".csv", ".tsv", ".xlsx", ".json", ".geojson"}
MAX_FILES = 10000
MAX_BATCH = 16 * 1024**3
MAX_FILE = 2 * 1024**3
# Recognize the same identity fields in optional section metadata. Legacy
# manifests use "group" as response, which takes precedence over cohort.
META_KEYS = {tables._normal(key):key for key in (*META,"id_column","aliases","path",*KINDS,"gate_slide")}
META_KEYS.update({name:key for key in single_cell.IDENTITY for name in single_cell.COLUMNS[key]})
META_KEYS["group"]="response"


def clean_path(value):
    name = str(value).replace("\\","/")
    p = PurePosixPath(name)
    if not p.name or p.is_absolute() or ".." in p.parts or ":" in name or "\0" in name:
        raise ValueError("Select files with relative paths inside the batch folder.")
    return str(p)


def metadata(row):
    out={}
    for k,v in row.items():
        key=META_KEYS.get(tables._normal(k))
        if key and v and str(v).strip():
            if key=="response" and tables._normal(k)=="group" and key in out:continue
            out[key]=str(v).strip()
    return out


def classify(path, stored, mapping=None):
    """Use file contents when possible. Never use the file listing order as a join key."""
    p=PurePosixPath(path)
    name=p.name.lower()
    if p.suffix.lower()==".xlsx":
        return "thresholds",{}
    if p.suffix.lower() in (".geojson",".json"):
        if name.endswith(".analysis.json") or stored.stat().st_size>32*1024**2:
            return "other",{}
        obj=json.loads(stored.read_text(encoding="utf-8-sig"))
        if isinstance(obj,dict) and obj.get("type")=="FeatureCollection":
            return "geometry",{}
        if (isinstance(obj,dict) and "gates" in obj) or (isinstance(obj,list) and obj and all(isinstance(v,dict) and ("marker" in v or "pair" in v) for v in obj)):
            return "rules",{}
        return "other",{}
    with stored.open("r",encoding="utf-8-sig",newline="") as f:
        first=f.readline(1048576)
        f.seek(0)
        rows=csv.reader(f,delimiter="\t" if name.endswith(".tsv") or "\t" in first else ",")
        names=[c.strip() for c in next((r for r in rows if any(v.strip() for v in r)),[])]
    cols=set(names)
    norm={tables._normal(k) for k in names}
    if name.startswith("mosaic-data-selection"):
        return "selection",{}
    if name in ("manifest.csv","manifest.tsv"):
        return "manifest",{}
    ids=set(single_cell.COLUMNS["id_column"])
    custom=(mapping or {}).get("id_column")
    if custom and custom in cols:
        ids.add(tables._normal(custom))
    if {"roi_id","x","y"}<=cols and not norm.intersection(ids):
        return "geometry",{}
    if not norm.intersection(ids):
        auto=single_cell.detect(names)
        if "slideName" in auto and ("path" in cols or {"patient","cohort","response"} & auto.keys()):
            return "manifest",names
        if "gatetable" in tables._normal(name) or (names and names[0]=="slideName" and "GroupCount" not in cols):
            return "thresholds",names
        return "other",names
    rest=[k for k in cols if tables._normal(k) not in ids|{"slidename","section","dataset"}]
    if rest and all(k.startswith("QC_") for k in rest):
        return "qc",{}
    if rest and all(k.startswith("ROI_") or k=="ROI" for k in rest):
        return "membership",{}
    return "cells",names


def key_name(name):
    stem=PurePosixPath(name).stem
    stem=re.sub(r"(?i)(?:^|[-._ ])(?:mosaic[-_ ]data[-_ ])?(?:roi[-_ ]membership|rois?(?:\.qupath)?|qc|gates?|gatetable|joined|cells|quantification|measurements)(?: \(\d+\))?$","",stem)
    return stem.strip("-_. ")


def _same_file(name, actual, parent):
    target=clean_path(name).casefold()
    return actual.casefold() in (target,str(parent/target).casefold())


def _match(row, choices, combined=False):
    p=PurePosixPath(row["file"])
    names={row["meta"]["slideName"].casefold()}
    if not combined:names.update(a.casefold() for a in (p.stem,key_name(p.name)) if a)
    same=[v for v in choices if PurePosixPath(v).parent==p.parent]
    matches=[v for v in same if key_name(v).casefold() in names]
    if len(matches)==1:return matches[0]
    return ""


class Batch:
    """Stage one browser selection in session storage using server-generated paths only."""
    def __init__(self,ws):
        self.root=ws.newdir()
        self.token=secrets.token_hex(16)
        self.items={}
        self.sizes={}
        self.total=0
        self.unpacked=False
        self.parts=self.root/"parts"
        self._reset_plan()

    def _reset_plan(self):
        self.scanned=False
        self.frames=[]
        self.rows=[]
        self.tables={}
        self.choices={k:[] for k in KINDS}
        self.ignored=[]
        self.partial=set()
        if self.parts.exists():shutil.rmtree(self.parts)

    def close(self):
        shutil.rmtree(self.root,ignore_errors=True)

    def append(self,name,data,offset):
        key=clean_path(name)
        if self.unpacked or offset!=self.sizes.get(key,0) or (offset==0 and key in self.items):
            raise ValueError("Duplicate or incomplete file. Select the parent folder to distinguish slides.")
        if (len(self.items)>=MAX_FILES and key not in self.items) or offset+len(data)>MAX_BATCH or self.total+len(data)>MAX_BATCH:
            raise ValueError("Batch exceeds the file count or size limit. Import fewer sections at a time.")
        p=self.items.setdefault(key,self.root/secrets.token_hex(12))
        with p.open('ab') as f:f.write(data)
        self.sizes[key]=offset+len(data)
        self.total+=len(data)

    def _unpack(self):
        n=0
        out={}
        seen=set()
        def destination(key,size):
            nonlocal n
            n+=size
            if n>MAX_BATCH or size>MAX_FILE or len(out)>=MAX_FILES:
                raise ValueError("Choose a smaller batch (2 GiB per table, 16 GiB total).")
            if key.casefold() in seen:
                raise ValueError("Duplicate file path in batch. Use separate subfolders.")
            seen.add(key.casefold())
        for name,stored in self.items.items():
            p=PurePosixPath(name)
            if p.suffix.lower()==".zip":
                with zipfile.ZipFile(stored) as z:
                    for info in z.infolist():
                        if info.is_dir():continue
                        member=PurePosixPath(clean_path(info.filename))
                        if member.suffix.lower() not in INPUTS or "__MACOSX" in member.parts or member.name.startswith("."):continue
                        # Each archive has its own namespace, including single-slide ZIPs.
                        key=str(p.with_suffix("")/member)
                        destination(key,info.file_size)
                        out[key]=self.root/secrets.token_hex(12)
                        with z.open(info) as src,out[key].open("xb") as dst:
                            shutil.copyfileobj(src,dst,1024*1024)
            elif p.suffix.lower() in INPUTS:
                destination(name,stored.stat().st_size)
                out[name]=stored
        self.items=out

    def _prepare(self):
        if not self.unpacked:
            try:
                self._unpack()
            except (zipfile.BadZipFile,RuntimeError,NotImplementedError) as exc:
                raise ValueError("Choose an intact, unencrypted ZIP with the Mosaic Data tables.") from exc
            self.unpacked=True

    def headers(self):
        """Preview column names only, including tables with a nonstandard cell key."""
        self._prepare()
        fallback=[]
        for name,stored in sorted(self.items.items()):
            if PurePosixPath(name).suffix.lower() not in (".csv",".tsv"):continue
            kind,names=classify(name,stored)
            if kind=="cells":
                return dict(headers=names,mapping=single_cell.detect(names))
            if names and len(names)>len(fallback):
                fallback=names
        return dict(headers=fallback,mapping=single_cell.detect(fallback))

    def _partition(self,name,mapping):
        try:
            frames=single_cell.partition(name,self.items[name],self.parts,mapping,MAX_FILES-len(self.frames))
        except csv.Error as exc:
            raise ValueError("Check quoting and separators in the cell table.") from exc
        self.frames.extend(frames)
        return frames

    def _manifest(self,manifests,cells,mapping):
        for m in manifests:
            parent=PurePosixPath(m).parent
            with self.items[m].open("r",encoding="utf-8-sig",newline="") as f:
                reader=csv.DictReader(f,delimiter="\t" if m.lower().endswith(".tsv") else ",")
                for r in reader:
                    if None in r or None in r.values():raise ValueError("Malformed manifest row.")
                    v=metadata(r)
                    if v.get("path"):
                        matches=[name for name in self.items if _same_file(v["path"],name,parent)]
                        if len(matches)!=1 or matches[0] in self.partial or (matches[0] not in cells and (matches[0] not in self.ignored or not v.get("id_column"))):
                            raise ValueError("Each manifest path must match one selected measurement table.")
                        name=matches[0]
                        if name not in cells:
                            cells[name]=self._partition(name,{**mapping,"id_column":v["id_column"]})
                            self.ignored.remove(name)
                        candidates=cells[name]
                    else:
                        candidates=[frame for frame in self.frames if v.get("slideName") and
                                    v["slideName"] in (frame.meta.get("slideName"),key_name(frame.name),PurePosixPath(frame.name).parent.name)]
                    # A path can contain many frames. Require one unambiguous
                    # match; never apply one patient's metadata to a whole matrix.
                    matches=[frame for frame in candidates if all(not v.get(k) or not frame.meta.get(k)
                             or v[k]==frame.meta[k] for k in single_cell.IDENTITY)]
                    if not matches and candidates:
                        raise ValueError("Conflicting section or patient metadata in manifest and cell table.")
                    if len(matches)!=1:
                        raise ValueError("Each metadata row must match one section. Check slide names and section IDs.")
                    frame=matches[0]
                    if frame.links is not None:raise ValueError("A section has multiple manifest rows.")
                    frame.meta.update({k:v[k] for k in v if k in (*META,"id_column","aliases","gate_slide")})
                    frame.links={}
                    for k in KINDS:
                        if k in v:
                            matches=[a for a in self.choices[k] if _same_file(v[k],a,parent)]
                            if len(matches)!=1:raise ValueError(f"Cannot resolve {k} file in manifest.")
                            frame.links[k]=matches[0]

    def scan(self,mapping=None):
        from mosaic_gates import threshold_slides
        self._prepare()
        # A corrected mapping can re-use the original upload, even after a failed scan.
        self._reset_plan()
        self.parts.mkdir()
        mapping=single_cell.overrides({} if mapping is None else mapping)
        cells={}
        manifests=[]
        for path,file in sorted(self.items.items()):
            k,_=classify(path,file,mapping)
            if k=="cells":cells[path]=self._partition(path,mapping)
            elif k=="selection":
                self.ignored.append(path)
                self.partial.add(path)
            elif k=="manifest":manifests.append(path)
            elif k in KINDS:self.choices[k].append(path)
            else:self.ignored.append(path)
        if manifests and not cells and not self.ignored:
            raise ValueError("Choose a cell ID column or include the cell table referenced by your manifest.")
        self._manifest(manifests,cells,mapping)
        if not cells:
            raise ValueError("Choose a single-cell CSV/TSV with a cell ID column, or Mosaic Data All cells or Export merged CSV. Sidecars and selections alone cannot define a cohort.")
        for path in self.choices["thresholds"]:
            self.tables[path]=threshold_slides(self.file(path))
        # Give each patient/visit without a declared slide a local, non-identifying
        # suffix. Keep sections from the same specimen on the same slide.
        for name,frames in cells.items():
            p=PurePosixPath(name)
            base=key_name(name) or p.parent.name or p.stem
            groups={}
            for frame in frames:
                v=frame.meta
                if not v.get("slideName"):
                    key=tuple(v.get(k,"") for k in ("dataset","source","patient","sample","timepoint"))
                    groups.setdefault(key,[]).append(v)
            for i,group in enumerate(groups.values(),1):
                for v in group:v["slideName"]=base if len(groups)==1 else f"{base}-{i:03d}"
        peers=Counter(PurePosixPath(frame.name).parent for frame in self.frames)
        for frame in self.frames:
            name,v=frame.name,frame.meta
            p=PurePosixPath(name)
            v.setdefault("section","1")
            if v.get("source"):v.setdefault("dataset",v["source"])
            row=dict(file=name,meta=v)
            for k,choices in self.choices.items():
                if not choices:
                    row[k]=""
                    continue
                match=(frame.links or {}).get(k) or _match(row,choices,frame.combined)
                same=[a for a in choices if PurePosixPath(a).parent==p.parent]
                if not match and len(same)==1 and not key_name(same[0]) and peers[p.parent]==1:
                    match=same[0]
                if k=="thresholds" and not match:
                    found=[a for a in choices if v.get("gate_slide",v["slideName"]) in self.tables[a]]
                    if len(found)==1:match=found[0]
                row[k]=match
            if row["thresholds"]:
                names=self.tables[row["thresholds"]]
                if v["slideName"] in names:v.setdefault("gate_slide",v["slideName"])
                elif len(names)==1 and len(self.frames)==1:v.setdefault("gate_slide",names[0])
            self.rows.append(row)
        # A repeated slide prefix cannot decide which field owns a QC/ROI export.
        for kind in KINDS:
            if kind=="thresholds":continue
            owners=Counter(row[kind] for row in self.rows if row[kind])
            for row,frame in zip(self.rows,self.frames):
                if owners.get(row[kind],0)>1 and kind not in (frame.links or {}):
                    row[kind]=""
        self.scanned=True
        return dict(token=self.token,rows=self.rows,choices=self.choices,slides=self.tables,ignored=self.ignored)

    def file(self,path):
        if not path:return None
        return (PurePosixPath(path).name,self.items[path].read_bytes())

    def load(self,ws,request):
        from mosaic_gates import apply_gates,read_thresholds
        from mosaic_regions import apply_regions
        records=request.get("rows",self.rows)
        if not self.scanned or not self.rows or len(records)!=len(self.rows):
            raise ValueError("Check the batch before importing.")
        used=set()
        inferred=set()
        fresh=[]
        cache={}
        scale=request.get("scale","cycif")
        for i,(original,r) in enumerate(zip(self.rows,records),1):
            ws.progress=dict(done=i-1,total=len(records),text=f"Checking Mosaic Data section {i} of {len(records)}")
            for k in KINDS:
                if not r.get(k):continue
                if r[k] not in self.choices[k] or (k!="thresholds" and r[k] in used):
                    raise ValueError(f"Check section {i}. Each {k} file must belong to its own section.")
                used.add(r[k])
            meta={**original["meta"],**{k:str(v).strip() for k,v in r["meta"].items() if k in (*META,"gate_slide")}}
            if not meta["slideName"] or not meta["section"]:
                raise ValueError(f"Name slide and section {i}.")
            if not meta.get("patient") and request.get("slide_patient"):
                meta["patient"]=meta["slideName"]
                inferred.add(meta["slideName"])
            if not meta.get("patient") and request.get("report",True):
                raise ValueError(f"Set the patient code for section {i}, or confirm one patient per slide.")
            if request.get("scale_um") and not meta.get("um_per_unit") and meta.get("units","px")=="px":
                meta["um_per_unit"]=request["scale_um"]
            frame=self.frames[i-1]
            df=tables.read_table(frame.path.read_bytes(),frame.name,meta.get("id_column") or "CellID")
            if meta.get("aliases"):
                for key,alias in json.loads(meta["aliases"]).items():
                    if key not in df or alias in df:raise ValueError("Check the manifest marker aliases.")
                    df[alias]=df[key]
            s=Section(df,meta)
            if s.meta["dataset"] == "MosaicSynthetic":
                s.simulation = True
            s.identity_columns=frame.identity_columns | {meta.get("id_column","CellID")}
            table=r.get("thresholds")
            try:
                if table and table not in cache:cache[table]=read_thresholds(self.file(table),scale)
                gates=apply_gates(s,self.file(r.get("rules")),cache.get(table),scale,meta.get("gate_slide") or meta["slideName"])
                regions=apply_regions(s,self.file(r.get("membership")),self.file(r.get("geometry")),self.file(r.get("qc")))
            except (ValueError,KeyError) as e:
                raise ValueError(f"Section {i} — {e}") from None
            s.mosaic=dict(gates=gates["gates"],roi=regions["roi"],qc=regions["qc"],
                          warnings=list(dict.fromkeys(gates["warnings"]+regions["warnings"])))
            s.logs.append(f"Mosaic Data · {len(gates['gates'])} gates · {len(regions['roi'])} ROIs · QC {'available' if regions['qc'] else 'absent'}")
            s.logs.extend(s.mosaic["warnings"])
            fresh.append(s)
        unused=[k for k in KINDS for path in self.choices[k] if path not in used]
        if unused and not request.get("allow_unused"):
            raise ValueError("Match the remaining auxiliary files to their sections, or explicitly skip unassigned files.")
        # Commit only after *every* section, join, gate and identity has passed.
        combined={} if request.get("replace",True) else dict(ws.sections)
        combined.update((s.meta["id"],s) for s in fresh)
        ws.check(combined)
        simulated = [getattr(s, "simulation", False) for s in combined.values()]
        if any(simulated) and not all(simulated):
            raise ValueError("Replace the simulated study before importing your own cells. Keep simulated and real cohorts separate.")
        if inferred:
            linked={}
            for s in combined.values():
                slide=s.meta["slideName"]
                if slide in inferred:
                    linkage=tuple(s.meta[k] for k in ("dataset","source","patient"))
                    if linked.setdefault(slide,linkage)!=linkage:
                        raise ValueError("Slide names repeat across sources or patient codes. Assign patient codes explicitly.")
        if request.get("report",True) and any(s.meta["demo"] or not s.meta["patient"] for s in combined.values()):
            raise ValueError("Replace Exemplar copies and set all patient IDs before reporting.")
        if request.get("replace",True):
            ws.analysis=ws.lda=None
            ws.reports={}
            ws.jobs=[];ws.advanced=[];ws.ifm=[]
        ws.sections=combined
        return ws.state(active=fresh[0].meta["id"])


def dispatch(ws,req):
    action=req["action"]
    old=getattr(ws,"mosaic_batch",None)
    if action=="mosaic_begin":
        if old:old.close()
        ws.mosaic_batch=Batch(ws)
        return {"token":ws.mosaic_batch.token}
    if not old or old.token!=req.get("token"):raise ValueError("Choose the Mosaic Data batch again.")
    if action=="mosaic_chunk":
        old.append(req["name"],blob(req),req["offset"])
        return {}
    if action=="mosaic_headers":return old.headers()
    if action=="mosaic_scan":return old.scan(req.get("mapping"))
    if action=="mosaic_load":result=old.load(ws,req)
    elif action=="mosaic_cancel":result={}
    else:raise ValueError("Unknown batch operation.")
    old.close()
    ws.mosaic_batch=None
    return result
