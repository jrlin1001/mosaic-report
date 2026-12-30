"""Portable, data-only Mosaic Report projects. An archive never supplies filesystem paths.

A temporary workspace is populated and checked in full before replacing the live one.
Persist numeric columns losslessly, retain the original outputs, and store presentation
state separately from the inputs used to decide whether an analysis is still current.
"""
import base64
import hashlib
import io
import json
from pathlib import Path, PureWindowsPath
import re
import secrets
import shutil
import zipfile

import numpy as np
import pandas as pd

from workspace import BASE, VERSION, Section, Workspace, jsonbytes
from cohort import Reports, _fingerprint
import studio

FORMAT = 1
MAX_FILE = 2 * 1024**3
MAX_TOTAL = 8 * 1024**3
MAX_ITEMS = 100000
EXT = ".mosaic-report"
WORK = ("reports", "advanced", "ifm", "_analysis_versions", "profiles")
EXTRA = ("identity_columns", "mosaic", "simulation")
TYPES = {"bool", "boolean", "string", "object", "float32", "float64", "Float32", "Float64"}
TYPES.update(prefix + bits for prefix in ("int", "Int", "uint", "UInt") for bits in ("8", "16", "32", "64"))
EXPORTS = {".png", ".jpg", ".pdf", ".csv", ".json", ".zip", ".npz", ".txt", ".tsv", ".svg"}


def _require(condition, message="The project is incomplete or damaged."):
    if not condition:
        raise ValueError(message)


def _hex(value, length):
    _require(isinstance(value, str) and re.fullmatch("[0-9a-f]{%d}" % length, value))
    return value


def _filename(name):
    _require(isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_. -]{0,179}", name)
             and name[-1] not in " ." and not PureWindowsPath(name).is_reserved())
    return name


def _name(value):
    text = re.sub(r"[^A-Za-z0-9_. -]", "_", str(value or ""))
    text = re.sub(r"(?i)\.mosaic-report$", "", text).strip(" .")[:80].rstrip(" .") or "Mosaic Report"
    return "Project " + text if PureWindowsPath(text).is_reserved() else text


def _encode(obj):
    # Codes and mappings can contain tuples as keys. Keep those separate from
    # untyped JSON objects and retain map order (part of the input fingerprint).
    if isinstance(obj, dict):
        if all(isinstance(k, str) and k != "$type" for k in obj):
            return {k: _encode(v) for k, v in obj.items()}
        return {"$type": "map", "items": [[_encode(k), _encode(v)] for k, v in obj.items()]}
    if isinstance(obj, (set, tuple)):
        return {"$type": type(obj).__name__, "items": [_encode(v) for v in obj]}
    if isinstance(obj, list):
        return [_encode(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return _encode(obj.tolist())
    if isinstance(obj, np.generic):
        return _encode(obj.item())
    if isinstance(obj, float) and not np.isfinite(obj):
        return {"$type": "float", "items": str(obj)}
    if obj is pd.NA:
        return None
    _require(obj is None or isinstance(obj, (bool, str, int, float)), "Unsupported project value: " + type(obj).__name__)
    return obj


def _decode(obj):
    if isinstance(obj, list):
        return [_decode(v) for v in obj]
    if not isinstance(obj, dict):
        return obj
    if "$type" not in obj:
        return {k: _decode(v) for k, v in obj.items()}
    items = obj["items"]
    if obj["$type"] == "map":
        return {_decode(k): _decode(v) for k, v in items}
    if obj["$type"] == "float":
        _require(items in ("nan", "inf", "-inf"))
        return float(items)
    return {"tuple": tuple, "set": set}[obj["$type"]](_decode(v) for v in items)


def _references(data):
    if isinstance(data, dict):
        for value in data.values():
            yield from _references(value)
    elif isinstance(data, (tuple, list)):
        for item in data:
            yield from _references(item)
    elif isinstance(data, str) and len(data) == 32 and re.fullmatch("[0-9a-f]{32}", data):
        yield data


def _ui(data):
    _require(isinstance(data, dict) and data.get("version") == 1,
             "This project uses a different editor version. Open it in a compatible Mosaic Report.")
    def check(obj):
        if isinstance(obj, dict):
            _require(not set(obj).intersection(("__proto__", "prototype", "constructor")))
            for v in obj.values():
                check(v)
        elif isinstance(obj, list):
            for v in obj:
                check(v)
    check(data)
    for key in ("cohort", "studio", "figures", "demo", "spatialForm", "lastRun"):
        _require(data.get(key) is None or isinstance(data[key], dict))
    cohort, studio_ui = data.get("cohort", {}), data.get("studio", {})
    _require(isinstance(cohort, dict) and isinstance(studio_ui, dict))
    step = cohort.get("step", 0)
    _require(type(step) is int and 0 <= step <= 5)
    for obj, keys in ((data, ("selected", "panels")), (studio_ui, ("archive", "added")), (cohort, ("history",))):
        for key in keys:
            _require(isinstance(obj.get(key, []), list))
    for key in ("draft", "editor"):
        _require(studio_ui.get(key) is None or isinstance(studio_ui[key], dict))
    if studio_ui.get("editor"):
        _require(isinstance(studio_ui["editor"].get("rows"), list))
    if studio_ui.get("draft"):
        _require(all(isinstance(studio_ui["draft"].get(k), dict) for k in ("info", "q")))
    return data


class Writer:
    def __init__(self, archive):
        self.archive = archive
        self.hashes = {}
        self.total = 0

    def put(self, data):
        key = hashlib.sha256(data).hexdigest()
        self.total += len(data)
        _require(self.total <= MAX_TOTAL and len(self.hashes) < MAX_ITEMS,
                 "The project exceeds the 8 GiB expanded size or file count limit.")
        if key not in self.hashes:
            self.archive.writestr("data/" + key, data)
            self.hashes[key] = len(data)
        return key

    def section(self, sec):
        columns = []
        for name, series in sec.df.items():
            dtype = str(series.dtype)
            _require(dtype in TYPES, "Unsupported column type: " + dtype)
            if isinstance(series.dtype, np.dtype) and series.dtype.kind in "biuf":
                data = series.to_numpy(dtype=series.dtype.newbyteorder("<")).tobytes()
            else:
                data = jsonbytes([None if pd.isna(x) else x for x in series])
            columns.append([name, dtype, self.put(data)])
        return dict(columns=columns, rows=len(sec.df), fingerprint=_fingerprint(sec),
                    attrs=_encode({k: v for k, v in vars(sec).items() if k != "df"}))

    def folder(self, path):
        _require(path.is_dir(), "A report folder is no longer available.")
        return [[[_filename(part) for part in f.relative_to(path).parts], self.put(f.read_bytes())]
                for f in sorted(path.rglob("*")) if f.is_file()]

    def files(self, workspace, refs):
        out = {}
        for key in set(_references(refs)).intersection(workspace.files):
            path = workspace.files[key]
            if path.suffix.lower() in EXPORTS:
                out[key] = [_filename(path.name), self.put(path.read_bytes())]
        return out

    def attachment(self, item):
        block = item["block"]
        pages = []
        for page in block["pages"]:
            if isinstance(page, FrozenPage):
                data = page.data
            else:
                buf = io.BytesIO()
                with studio._LOCK:
                    page.fig.savefig(buf, format="png", dpi=200, facecolor="white")
                data = buf.getvalue()
            pages.append([page.heading, self.put(data)])
        return dict(block=dict(block, pages=pages), saved=_encode(item["saved"]), folder=self.folder(item["folder"]))

    def cohort(self, reports):
        if not reports:
            return None
        study = reports.study
        if study:
            sections = study["sections"]
            # A stale inspection may still point at a removed slide. Preserve the
            # original inspection hashes, but never reintroduce removed data.
            items = ([self.section(s) for s in sections] if study["kind"] == "demo"
                     else [s.meta["id"] for s in sections])
            study = dict(study, sections=items)
        history = {k: dict(v, coded=self.folder(v["coded"])) for k, v in reports.history.items()}
        return _encode(dict(study=study, history=history, codes=reports.codes,
                            area_codes=reports.area_codes, labels=reports.labels))

    def tutorial(self, current):
        if not current:
            return None
        name = "Mosaic-" + current.size + ".zip"
        return dict(size=current.size, batch=self.put((current.folder / name).read_bytes()),
                    reference=_reference(current.size), entries=current.entries, validated=sorted(current.validated),
                    study=self.files(current.study, current.entries), profile=self.files(current.profile, current.entries))

    def write(self, ws, name, ui):
        jobs = list(dict.fromkeys(p for p in [*ws.jobs, ws.analysis, ws.lda] if p))
        def index(p):
            return jobs.index(p) if p else None
        cohort = self.cohort(ws.cohort)
        work = _encode({k: getattr(ws, k) for k in WORK})
        doc = dict(format="Mosaic Report", schema=FORMAT, version=VERSION, name=name, ui=_ui(ui),
                   sections=[self.section(s) for s in ws.sections.values()], work=work,
                   jobs=[self.folder(p) for p in jobs], order=[index(p) for p in ws.jobs],
                   analysis=index(ws.analysis), lda=index(ws.lda), cohort=cohort,
                   attachments={k: self.attachment(v) for k, v in ws.attachments.items()},
                   files=self.files(ws, [ui, cohort, work]), tutorial=self.tutorial(ws.tutorial), assets=self.hashes)
        data = jsonbytes(doc)
        _require(len(data) <= 256 * 1024**2 and len(data) + self.total <= MAX_TOTAL,
                 "This project's metadata is too large.")
        self.archive.writestr("manifest.json", data)


def _reference(size, *, windows=True):
    # Match the Windows package even when the source checkout uses LF.
    # Git can convert text files to CRLF on checkout. Only line endings in
    # bundled JSON are normalized. Always compare the exact binary LDA model.
    root = BASE / "demo"
    model = (root / size / "fitted.npz").read_bytes()
    inputs = [model]
    for p in (root / size / "reference.json", root / "tutorial_truth.json"):
        text = p.read_bytes().replace(b"\r\n", b"\n")
        inputs.append(text.replace(b"\n", b"\r\n") if windows else text)
    return [hashlib.sha256(data).hexdigest() for data in inputs]


class FrozenPage:
    """Immutable added pages. Only the new caption and footer are typeset again."""
    def __init__(self, heading, data):
        from PIL import Image
        self.heading, self.data = heading, data
        with Image.open(io.BytesIO(data), formats=("PNG",)) as image:
            _require(image.size == (1700, 2200))
            image.verify()

    def __deepcopy__(self, memo):
        from PIL import Image
        from cohort_pdf import _Page, Figure, FigureCanvasAgg
        page = _Page.__new__(_Page)
        page.heading = self.heading
        page.fig = Figure(figsize=(8.5, 11), facecolor="white")
        FigureCanvasAgg(page.fig)
        ax = page.fig.add_axes([0, 0, 1, 1])
        with Image.open(io.BytesIO(self.data), formats=("PNG",)) as image:
            ax.imshow(np.asarray(image.convert("RGB")), interpolation="none")
        ax.set_axis_off()
        return page


class Reader:
    def __init__(self, archive, ws):
        self.archive, self.ws = archive, ws
        files = archive.infolist()
        _require(len(files) <= MAX_ITEMS + 1 and sum(f.file_size for f in files) <= MAX_TOTAL,
                 "Project exceeds the 8 GiB expanded size or file count limit.")
        _require(len(files) == len(set(archive.namelist())) and
                 archive.getinfo("manifest.json").file_size <= 256 * 1024**2)
        self.doc = json.loads(archive.read("manifest.json"))
        doc = self.doc
        _require(doc["format"] == "Mosaic Report" and doc["schema"] == FORMAT,
                 "Unsupported project format. Choose a Mosaic Report project in format v1.")
        self.assets = doc["assets"]
        _require(set(archive.namelist()) == {"manifest.json"} | {"data/" + _hex(k, 64) for k in self.assets})
        self.used = set()
        self.expanded = archive.getinfo("manifest.json").file_size

    def get(self, key):
        path = "data/" + _hex(key, 64)
        self.expanded += self.archive.getinfo(path).file_size
        _require(self.expanded <= MAX_TOTAL, "This project expands beyond 8 GiB.")
        data = self.archive.read(path)
        _require(len(data) == self.assets[key] and hashlib.sha256(data).hexdigest() == key)
        self.used.add(key)
        return data

    def section(self, record):
        columns = {}
        rows = record["rows"]
        _require(type(rows) is int and rows > 0)
        for name, dtype, key in record["columns"]:
            _require(isinstance(name, str) and name not in columns and dtype in TYPES)
            data = self.get(key)
            if dtype in ("boolean", "string", "object") or dtype[0].isupper():
                values = json.loads(data)
                _require(isinstance(values, list) and len(values) == rows)
                columns[name] = pd.Series(values, dtype=dtype)
            else:
                columns[name] = np.frombuffer(data, dtype=np.dtype(dtype).newbyteorder("<")).copy()
                _require(len(columns[name]) == rows)
        df = pd.DataFrame(columns)
        _require("CellID" in df and df.CellID.is_unique and not df.CellID.isna().any())
        attrs = _decode(record["attrs"])
        meta = attrs["meta"]
        _hex(meta["id"], 12)
        sec = Section(df, meta, meta["demo"])
        _require(set(vars(sec)) - {"df"} <= set(attrs) <= (set(vars(sec)) - {"df"}) | set(EXTRA))
        for k, v in attrs.items():
            setattr(sec, k, v)
        if sec.meta.get("dataset") == "MosaicSynthetic":
            sec.simulation = True
        _require(_fingerprint(sec) == record["fingerprint"], "A saved input table failed its integrity check.")
        return sec

    def folder(self, files):
        dest = self.ws.newdir()
        for components, key in files:
            _require(isinstance(components, list) and 0 < len(components) <= 8)
            path = dest.joinpath(*map(_filename, components))
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as f:
                f.write(self.get(key))
        return dest

    def files(self, ws, files):
        for code, (name, key) in files.items():
            _hex(code, 32)
            _require(Path(_filename(name)).suffix.lower() in EXPORTS and code not in ws.files)
            path = ws.newdir() / name
            path.write_bytes(self.get(key))
            ws.files[code] = path

    def attachment(self, code, value):
        _hex(code, 12)
        block = value["block"]
        _require(block["key"] == "analysis_" + code and block["pages"])
        pages = [FrozenPage(title, self.get(key)) for title, key in block["pages"]]
        return dict(saved=_decode(value["saved"]), block=dict(block, pages=pages), folder=self.folder(value["folder"]))

    def cohort(self, data):
        if not data:
            return
        reports = self.ws.cohort = Reports(self.ws)
        payload = _decode(data)
        reports.study = study = payload["study"]
        reports.codes, reports.labels, reports.area_codes = payload["codes"], payload["labels"], payload["area_codes"]
        if study:
            _require(study["kind"] in ("demo", "cells", "summary"))
            if study["kind"] == "demo":
                study["sections"] = [self.section(s) for s in study["sections"]]
            elif all(sid in self.ws.sections for sid in study["sections"]):
                study["sections"] = [self.ws.sections[sid] for sid in study["sections"]]
            else:
                reports.study = None
        for run, record in payload["history"].items():
            _require(_hex(run, 8) == record["entry"]["id"])
            reports.history[run] = dict(record, coded=self.folder(record["coded"]))

    def tutorial(self, data):
        if not data:
            return None
        from tutorial_demo import Tutorial, check_batch
        size = data["size"]
        _require(size in ("Mini", "Standard") and data["reference"] in (
                     _reference(size), _reference(size, windows=False)),
                 "Open this project with the matching tutorial data and answer key.")
        folder = self.ws.newdir()
        path = folder / ("Mosaic-" + size + ".zip")
        path.write_bytes(self.get(data["batch"]))
        check_batch(size, path)
        current = self.ws.tutorial = Tutorial(self.ws, size, folder)
        ready = current.open(path)
        self.files(current.study, data["study"])
        self.files(current.profile, data["profile"])
        current.entries = data["entries"]
        results = []
        for case, entry in current.entries.items():
            _require(case in {"slide", "roi", "center", "margin", "paired"})
            source = current.profile if case in {"slide", "roi"} else current.study
            _check_entry(entry, source.files)
            item = dict(run=entry)
            if case in data["validated"]:
                item["validation"] = current.check(entry["id"])
            results.append([case, item])
        current.publish_files(self.ws)
        return dict(study=ready, results=results)

    def read(self):
        doc, ws = self.doc, self.ws
        ui = _ui(doc["ui"])
        for sec in map(self.section, doc["sections"]):
            _require(sec.meta["id"] not in ws.sections)
            ws.sections[sec.meta["id"]] = sec
        ws.check(ws.sections)
        work = _decode(doc["work"])
        for k in WORK:
            _require(isinstance(work[k], type(getattr(ws, k))))
            setattr(ws, k, work[k])
        for score in ws.ifm:
            _require(type(score.get("run")) is int and score["run"] > 0)
        jobs = list(map(self.folder, doc["jobs"]))
        def folder(n):
            if n is None:
                return None
            _require(type(n) is int and 0 <= n < len(jobs))
            return jobs[n]
        ws.jobs = list(map(folder, doc["order"]))
        ws.analysis, ws.lda = folder(doc["analysis"]), folder(doc["lda"])
        ws.attachments = {k: self.attachment(k, v) for k, v in doc["attachments"].items()}
        self.files(ws, doc["files"])
        self.cohort(doc["cohort"])
        # Project format 1 predates region matching. Restore choices only for
        # the active study, leaving archived recipes and reports untouched.
        study = ws.cohort.study if ws.cohort else None
        if study and study["kind"] == "cells" and "regional" not in study:
            import regional
            choices = regional.inspect(study, ws.cohort.area_codes, ws.cohort)
            study["simulation"] = any(getattr(s, "simulation", False) for s in study["sections"])
            local = ui.get("cohort", {}).get("study")
            if isinstance(local, dict) and local.get("token") == study["token"]:
                local.update(regional=choices, simulation=study["simulation"])
        for entry in ui.get("cohort", {}).get("history", []):
            _check_entry(entry, ws.files)
        for entry in ui.get("studio", {}).get("archive", []):
            _require(entry["id"] in ws.attachments and entry["preview"] in ws.files)
        tutorial = self.tutorial(doc["tutorial"])
        _require(self.used == set(self.assets))
        active = ui.get("active")
        state = ws.state(active=active if active in ws.sections else None, ifm=ws.ifm[-1] if ws.ifm else None)
        out = dict(state=state, ui=ui, name=_name(doc["name"]), tutorial=tutorial, stale=_stale(ws))
        jsonbytes(out)
        return out


def _check_entry(entry, files):
    _hex(entry["id"], 8)
    _require(entry["pages"] and all(key in files for key in entry["pages"]))
    for export in ["report", "settings", "data", "figures"]:
        if export != "figures" or export in entry:
            _require(entry[export]["download"] in files)
    _require(all(t["download"] in files for t in entry["tables"]))


def _stale(ws, runs=None):
    snapshots = dict(ws.profiles)
    if ws.cohort:
        snapshots.update({k: v["snapshot"] for k, v in ws.cohort.history.items()})
    return [key for key in (snapshots if runs is None else runs)
            if key not in snapshots or not studio._fresh(ws, snapshots[key])]


def _replace(ws, path=None):
    # Never extract ZIP member names. The working directory and every top-level
    # subfolder are generated by the application, including on Windows.
    stage = ws.newdir()
    staged = Workspace(stage)
    try:
        if path:
            with zipfile.ZipFile(path) as archive:
                result = Reader(archive, staged).read()
        else:
            result = dict(state=staged.state())
    except Exception as exc:
        shutil.rmtree(stage, ignore_errors=True)
        if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError):
            raise
        raise ValueError("Could not open this project. Check the file and the application version.") from exc
    old = getattr(ws, "_project_dir", None)
    staged.root = ws.root
    staged._project_dir = stage
    if staged.cohort:
        staged.cohort.ws = ws
    if staged.tutorial:
        staged.tutorial.study.parent = staged.tutorial.profile.parent = ws
    if ws.tutorial:
        ws.tutorial.close(ws)
    if getattr(ws, "mosaic_batch", None):
        ws.mosaic_batch.close()
    ws.__dict__ = vars(staged).copy()
    if old:
        shutil.rmtree(old, ignore_errors=True)
    return result


def dispatch(ws, req):
    action = req["action"]
    if action == "project_status":
        return dict(stale=_stale(ws, req.get("runs")))
    if action == "project_new":
        return _replace(ws)
    if action == "project_save":
        name = _name(req.get("name"))
        path = ws.newdir() / (name + EXT)
        try:
            with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
                Writer(archive).write(ws, name, req["ui"])
            _require(path.stat().st_size <= MAX_FILE, "This project exceeds the 2 GiB file size limit.")
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return ws.download(path)
    if action == "project_begin":
        if getattr(ws, "_upload", None):
            ws._upload[1].unlink(missing_ok=True)
        path = ws.newdir() / "incoming"
        path.touch()
        ws._upload = (secrets.token_hex(16), path)
        return dict(token=ws._upload[0])
    upload = getattr(ws, "_upload", None)
    if not upload or req.get("token") != upload[0]:
        if action == "project_cancel":
            return {}
        raise ValueError("Choose the project file again.")
    path = upload[1]
    if action == "project_chunk":
        offset = path.stat().st_size
        _require(offset == req["offset"], "Project upload was interrupted. Choose the file again.")
        data = base64.b64decode(req["data"], validate=True)
        _require(offset + len(data) <= MAX_FILE, "Choose a project file of at most 2 GiB.")
        with path.open("ab") as target:
            target.write(data)
        return {}
    ws._upload = None
    try:
        if action == "project_open":
            return _replace(ws, path)
        if action == "project_cancel":
            return {}
        raise ValueError("Unknown project action.")
    finally:
        path.unlink(missing_ok=True)
