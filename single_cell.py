"""Identify physical sections without inferring numeric types for patient or slide codes."""
from collections import OrderedDict
import csv
from dataclasses import dataclass
from pathlib import Path
import secrets

import tables


# Ordered by preference. Match ignoring spaces, punctuation and case as in read_table.
COLUMNS = {
    "id_column": ("cellid", "objectnumber", "label", "objectid", "id", "cellnumber", "celllabel"),
    "x": ("xt", "xcentroid", "centroidx", "x", "locationcenterx", "centerx", "positionx", "xposition"),
    "y": ("yt", "ycentroid", "centroidy", "y", "locationcentery", "centery", "positiony", "yposition"),
    "patient": ("patient", "patientid", "patientproviderlabel", "patientcode", "patientnumber",
                "caseid", "case", "subjectid", "subject", "participantid", "donorid"),
    "sample": ("sample", "sampleid", "samplename", "specimen", "specimenid", "specimenname"),
    "slideName": ("slidename", "slideid", "slide", "imageid", "imagename", "imagenumber"),
    "section": ("section", "sectionid", "field", "fieldid", "fov", "fovid", "fieldofview",
                "core", "coreid", "tileid"),
    "dataset": ("dataset", "datasetid"),
    "source": ("source", "sourceid", "site", "siteid"),
    "batch": ("batch", "batchid"),
    "cohort": ("cohort", "group", "outcome", "arm", "treatmentgroup"),
    "response": ("response",),
    "timepoint": ("timepoint", "visit", "visitid", "timepointid"),
}
IDENTITY = tuple(k for k in COLUMNS if k not in ("id_column", "x", "y"))


def overrides(mapping):
    if not isinstance(mapping, dict) or any(k not in COLUMNS or not isinstance(v, (str, type(None)))
                                           for k, v in mapping.items()):
        raise ValueError("Choose valid cell table fields for column mapping.")
    chosen = {k: v.strip() for k, v in mapping.items() if v and v.strip()}
    if len(set(chosen.values())) != len(chosen):
        raise ValueError("Use a different column for each field.")
    return chosen


def detect(headers, chosen=None):
    result = dict(chosen or {})
    available = {}
    for col in headers:
        if col not in result.values():
            available.setdefault(tables._normal(col), col)
    for field, aliases in COLUMNS.items():
        if field not in result:
            for alias in aliases:
                if alias in available:
                    result[field] = available[alias]
                    break
    return result


@dataclass
class Frame:
    name: str
    path: Path
    meta: dict
    identity_columns: set
    links: dict | None = None
    combined: bool = False


def _key(meta):
    # A declared slide and section determine a physical frame. Splitting on a
    # changed patient, group or visit here would hide a contradictory annotation.
    prefix = tuple(meta.get(k, "") for k in ("dataset", "source", "section"))
    if meta.get("slideName"):
        return prefix + (meta["slideName"],)
    # In a patient-only matrix, visits or specimens can restart local CellIDs.
    return prefix + tuple(meta.get(k, "") for k in ("patient", "sample", "timepoint"))


def partition(name, stored, folder, chosen, limit):
    """Stream rows into section-local staging tables. Keep handles bounded for large cohorts."""
    if limit < 1:
        raise ValueError("Too many sections. Split the study into smaller batches.")
    with stored.open(encoding="utf-8-sig", newline="") as src:
        first = src.readline(1048576)
        src.seek(0)
        delim = "\t" if name.lower().endswith(".tsv") or "\t" in first else ","
        rows = tables._grid(r for r in csv.reader(src, delimiter=delim, strict=True) if any(v.strip() for v in r))
        headers = next(rows)
        for key, col in chosen.items():
            if col not in headers:
                raise ValueError(f"The mapped {key} column is missing from a cell table. Check the mapping.")
        columns = detect(headers, chosen)
        if "id_column" not in columns:
            raise ValueError("Choose a cell ID column.")
        fields = {k: headers.index(columns[k]) for k in IDENTITY if k in columns}
        hints = {k: v for k, v in columns.items() if k not in fields}
        private = {columns[k] for k in fields} | {columns["id_column"]}
        if not fields:
            return [Frame(name, stored, hints, private)]

        # Keep the local metadata in Section.meta, outside the marker/gate matrix.
        keep = [i for i in range(len(headers)) if i not in fields.values()]
        frames, handles = {}, OrderedDict()
        required = None
        try:
            for number, row in enumerate(rows, 2):
                meta = {k: row[i].strip() for k, i in fields.items()}
                if required is None:
                    keys = ["dataset", "source", "slideName", "section"]
                    if not meta.get("slideName"):
                        keys += ["patient", "sample", "timepoint"]
                    required = {k: bool(meta[k]) for k in keys if k in meta}
                for k, present in required.items():
                    if present != bool(meta[k]):
                        raise ValueError(f"Missing {k} in part of the table. Check row {number}.")
                key = _key(meta)
                frame = frames.get(key)
                if frame is None:
                    if len(frames) >= limit:
                        raise ValueError("Too many sections. Check the section mapping or use a smaller batch.")
                    path = folder / secrets.token_hex(12)
                    frame = Frame(name, path, {**hints, **{k: v for k, v in meta.items() if v}}, private)
                    frames[key] = frame
                else:
                    for k, value in meta.items():
                        if frame.meta.get(k, "") != value:
                            raise ValueError(f"Conflicting {k} within a section at row {number}. Check slide and section columns.")
                if key not in handles:
                    if len(handles) >= 32:
                        handles.popitem(last=False)[1][0].close()
                    new = not frame.path.exists()
                    handle = frame.path.open("a", encoding="utf-8", newline="")
                    writer = csv.writer(handle, delimiter=delim)
                    handles[key] = (handle, writer)
                    if new:
                        writer.writerow([headers[i] for i in keep])
                else:
                    handles.move_to_end(key)
                handles[key][1].writerow([row[i] for i in keep])
        finally:
            for handle, _ in handles.values():
                handle.close()
        if not frames:
            raise ValueError("The measurement table has no cells.")
        if len(frames) > 1:
            for frame in frames.values():
                frame.combined = True
        return list(frames.values())
