"""Guided reports keep a separate workspace until the user chooses an editable copy.
"""
import base64
from copy import deepcopy
from pathlib import Path
import csv
import hashlib
import json
import io
import secrets
import shutil
import zipfile
from threadpoolctl import threadpool_limits

from mosaic_batch import Batch
from workspace import BASE, Workspace

# Hash uncompressed members so the same fixture can be packaged by different
# versions of zlib. Reject other datasets before parsing any cell records.
FIXTURES = {
    "Mini": (33, "c846893912df211e02bb9534cfde50fa79a8f36220f2bf43744f701d5dde1d0b"),
    "Standard": (209, "0ebc04aa9348731c7338e93b1402ef02531bf7c26c0c12df50bb937f0deaf57f"),
}
MARKERS = ("CD8ap panCKp ECADp Ki67p CD45p CD3ep CD4p FOXP3p CD20p CD68p CD163p "
           "CD11cp PD_1p PD_L1p CD31p SMAp").split()
FEATURES = "panCKp CD3ep CD8ap CD4p CD20p CD68p CD31p SMAp".split()
ROIS = ["ROI_Center", "ROI_Margin", "ROI_Lymphoid", "ROI_Vessel"]


def check_batch(size, path):
    count, expected = FIXTURES[size]
    error = f"Choose the original Mosaic-{size}.zip. Ground truth is only available for that unchanged study."
    if path.stat().st_size > 64 * 1024**2:
        raise ValueError(error)
    digest = hashlib.sha256()
    try:
        with zipfile.ZipFile(path) as z:
            info = z.infolist()
            if len(info) != count or sum(i.file_size for i in info) > 60 * 1024**2:
                raise ValueError(error)
            for entry in sorted(info, key=lambda i: i.filename):
                digest.update(entry.filename.encode() + b"\0" + hashlib.sha256(z.read(entry)).digest())
    except (zipfile.BadZipFile, RuntimeError, OSError, EOFError) as exc:
        raise ValueError(error) from exc
    if digest.hexdigest() != expected:
        raise ValueError(error)


def _source(parent, req, size, target):
    if size == "Mini":
        shutil.copyfile(BASE / "demo" / "Mosaic-Mini.zip", target)
        check_batch(size, target)
        return
    upload = getattr(parent, "mosaic_batch", None)
    if not upload or req.get("token") != upload.token or upload.unpacked:
        raise ValueError("Select the Standard demo ZIP again.")
    try:
        if len(upload.items) != 1:
            raise ValueError("Choose only Mosaic-Standard.zip.")
        source = next(iter(upload.items.values()))
        check_batch(size, source)
        shutil.copyfile(source, target)
    finally:
        upload.close()
        parent.mosaic_batch = None


def _captions(**sections):
    return [dict(key=key, caption=text) for key, text in sections.items()]


class _Workspace(Workspace):
    """Let the normal progress endpoint show a long batch import or analysis."""
    def __init__(self, path, parent):
        self.parent = parent
        super().__init__(path)

    @property
    def progress(self):
        return self.parent.progress

    @progress.setter
    def progress(self, status):
        self.parent.progress = status


class Tutorial:
    def __init__(self, parent, size, folder):
        self.size = size
        self.token = secrets.token_hex(16)
        self.folder = folder
        self.study = _Workspace(folder / "study", parent)
        self.profile = _Workspace(folder / "profile", parent)
        self.entries = {}
        self.validated = set()
        self.added = None
        model = BASE / "demo" / size
        self.model = base64.b64encode((model / "fitted.npz").read_bytes()).decode("ascii")
        self.ifm = dict(model="both", method="frozen", regions="column", column="Compartment",
                        ct="1", im="2", reference=json.loads((model / "reference.json").read_text(encoding="utf8")),
                        markers={"CD3": "CD3ep", "CD8": "CD8ap", "PD-L1": "PD_L1p",
                                 "SMA": "SMAp", "CD45": "CD45p", "CD4": "CD4p"})

    def open(self, path):
        ws = self.study
        batch = Batch(ws)
        try:
            batch.append(path.name, path.read_bytes(), 0)
            batch.scan()
            batch.load(ws, dict(report=True, replace=True))
        finally:
            batch.close()
        for s in ws.sections.values():
            s.simulation = True
        # Analysis tools add columns. Give the profiles a private copy so that
        # generating a slide first cannot perturb subsequent cohort hashes.
        first = min(ws.sections.values(), key=lambda s: s.meta["slideName"])
        self.sid = first.meta["id"]
        self.profile.sections[self.sid] = deepcopy(first)
        self.inspection = ws.dispatch(dict(action="cohort_inspect", kind="cells"))
        return dict(size=self.size, token=self.token, patients=self.inspection["patients"],
                    sections=self.inspection["sections"], cells=self.inspection["cells"],
                    eligible=sum(int(s.df.QC_Pass.sum()) for s in ws.sections.values()),
                    download=ws.download(path))

    def _analyses(self):
        ws, sid = self.profile, self.sid
        ws.dispatch(dict(action="run", ids_sections=[sid], filter="QC_Pass", model={"data": self.model},
                         settings=dict(methods=["lda"], features=FEATURES, n_topics=4, window_um=150, seed=42)))
        state = ws.dispatch(dict(action="ifm", ids_sections=[sid], settings=dict(self.ifm, filter="QC_Pass")))
        df = ws.sections[sid].df
        ids = df.loc[df.QC_Pass.eq(1), "CellID"].tolist()
        panels = [dict(id=sid, ids=ids, spec=dict(kind="map", marker=m, mode=v))
                  for m, v in [("CD8ap", 2), ("final_topics", 12)]]
        specs = [dict(type="figure", panels=panels, style=dict(cols=2)),
                 dict(type="ifm", run=state["ifm"]["run"]), dict(type="spatial", id=sid)]
        return [ws.dispatch(dict(action="report_add", spec=spec))["id"] for spec in specs]

    def _section_report(self, scenario):
        if self.added is None:
            self.added = self._analyses()
        info = self.profile.dispatch(dict(action="profile_inspect", id=self.sid))
        choices = {o["name"]: o["index"] for o in info["choices"]}
        compare = scenario == "roi"
        regions = [choices[n] for n in ROIS] if compare else []
        settings = dict(mode=scenario, markers=MARKERS, focus="CD8ap", qc=True,
                        phenotype="Phenotype", regions=regions,
                        publication=dict(template=scenario, format="scientific"))
        note = ("ROI 1 center, 2 margin, 3 lymphoid, 4 vessel. Memberships may overlap."
                if compare else "First baseline section. Compare CD8a with the spatial topics.")
        layout = _captions(overview=f"Simulated {self.size} data. {note}",
                           markers="Marker calls use cells passing QC.",
                           composition="Classes are supplied by the simulation.")
        for code, caption in zip(self.added, [
            "Whole section after QC. Left, CD8a positivity. Right, spatial LDA topics.",
            "IFM scores here cover this section only. The cohort pools cells from both baseline sections of this specimen.",
            "Spatial LDA uses the frozen model on this section’s QC-passing cells."]):
            layout.append(dict(key="analysis_" + code, caption=caption))
        return self.profile.dispatch(dict(action="profile_run", id=self.sid, fingerprint=info["fingerprint"],
                                          settings=settings, added=self.added, layout=layout))

    def _cohort_report(self, scenario):
        study = self.study.cohort.study
        visits = study["maps"]["timepoint"]
        groups = study["maps"]["group"]
        region = "Margin" if scenario == "margin" else "Center"
        cfg = dict(qc=True, repeat="equal", scopes=["Whole", "InsideROI", "OutsideROI"],
                   families=["gate", "topic", "ifm"], markers=MARKERS,
                   roi=study["rois"]["ROI_" + region], lda=True, topics=4, window=150,
                   lda_markers=FEATURES, ifm=True, ifm_config=self.ifm)
        if scenario == "paired":
            cfg["publication"] = dict(template="longitudinal", format="scientific")
            cfg.update(mode="paired", a=visits["T1"], b=visits["T0"])
            contrast = "T1 minus T0, complete pairs."
        else:
            cfg["publication"] = dict(template="overview", format="scientific")
            cfg.update(mode="groups", timepoint=visits["T0"], a=groups["A"], b=groups["B"])
            contrast = "T0, group A minus B."
        label = ("Simulated Mini. Ignore p-values and intervals." if self.size == "Mini"
                 else "Simulated Standard. Software testing only.")
        captions = _captions(overview=f"{label} {contrast} Selected ROI is tumor {region.lower()}.",
                             qc=f"Inside ROI means tumor {region.lower()}. All analyses exclude cells failing QC.",
                             gate="Compare CD8a positivity in the whole section and in the selected ROI.",
                             topic="Spatial LDA uses the same four frozen topics across sections.",
                             ifm="Frozen IFM cutoffs. Each specimen pools passing cells across sections in the center and margin.")
        return self.study.dispatch(dict(action="cohort_run", token=self.inspection["token"],
                                        settings=cfg, lda_model=self.model, layout=captions))

    def run(self, req):
        mode = req.get("mode")
        scenario = req.get("contrast", "center") if mode == "cohort" else mode
        allowed = ("center", "margin", "paired") if mode == "cohort" else ("slide", "roi")
        if scenario not in allowed:
            raise ValueError("Choose a tutorial report and comparison.")
        if scenario not in self.entries:
            with threadpool_limits(limits=1):
                entry = self._cohort_report(scenario) if mode == "cohort" else self._section_report(scenario)
            self.entries[scenario] = entry
        return self.entries[scenario]

    def check(self, run):
        from demo_truth import validate
        for scenario, entry in self.entries.items():
            if entry["id"] != run:
                continue
            source = self.study if scenario not in ("slide", "roi") else self.profile
            path = source.files[entry["data"]["download"]]
            result = validate(self.size, scenario, path)
            output = self.folder / f"{self.size}-{scenario}-validation.csv"
            with output.open("w", newline="", encoding="utf-8-sig") as stream:
                writer = csv.writer(stream)
                writer.writerow(["Simulation", "Report", "Run", "Check", "Expected", "Observed", "Result"])
                for row in result["checks"]:
                    writer.writerow([self.size, scenario, run, row["label"], row["expected"],
                                     row["observed"], "PASS" if row["passed"] else "FAIL"])
            self.validated.add(scenario)
            return dict(result, download=source.download(output))
        raise ValueError("Generate this tutorial report before checking its results.")

    def publish_files(self, parent):
        parent.files.update(self.study.files)
        parent.files.update(self.profile.files)

    def close(self, parent):
        for key in (*self.study.files, *self.profile.files):
            parent.files.pop(key, None)
        shutil.rmtree(self.folder, ignore_errors=True)
        parent.tutorial = None


def _holdout(session, parent, excluded):
    """Copy intact native files only for unseen patients, including every visit."""
    output = parent.newdir() / f"Mosaic-{session.size}-held-out.zip"
    source = session.folder / f"Mosaic-{session.size}.zip"
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as dest:
        records = csv.DictReader(io.StringIO(src.read("manifest.csv").decode("utf-8-sig")))
        text = io.StringIO()
        rows = csv.DictWriter(text, fieldnames=records.fieldnames, lineterminator="\n")
        rows.writeheader()
        for record in records:
            if record["patient_id"] in excluded:
                rows.writerow(record)
                for key in ("path", "rules", "membership", "qc"):
                    path = record[key]
                    dest.writestr(path, src.read(path))
        dest.writestr("manifest.csv", text.getvalue())
    return parent.download(output)


def _copy_study(session, parent, split):
    # The private profile workspace contains derived columns. Transfer the
    # original study only. Cohort analysis never mutates these input frames.
    cells = session.study.sections
    training = {s.meta["patient"] for s in cells.values() if s.meta["role"] == "train"}
    held = {s.meta["patient"] for s in cells.values()} - training if split else set()
    sections = {k: s for k, s in cells.items() if s.meta["patient"] not in held}
    parent.check(sections)
    batch = _holdout(session, parent, held) if held else None
    settings = dict(mode="groups", a="A", b="B", timepoint="T0", repeat="equal",
                    scopes=["Whole"], families=["gate", "ifm", "topic"], roi="",
                    qc=True, markers=MARKERS, lda=True, topics=4, window=150,
                    lda_markers=FEATURES, ifm=True, ifm_config=session.ifm)
    parent.sections = sections
    parent.analysis = parent.lda = None
    parent.reports = {}
    parent.jobs, parent.advanced, parent.ifm = [], [], []
    parent._analysis_versions = {}
    if parent.cohort:
        parent.cohort.study = None
    session.close(parent)
    return parent.state(active=next(iter(sections)), holdout=batch,
                        tutorial_settings=settings, tutorial_lda=session.model)


def dispatch(parent, req):
    session = parent.tutorial
    action = req["action"]
    if action == "demo_download":
        # Keep the desktop package small. Generate from the pinned simulation
        # locally and verify uncompressed members before exposing the download.
        from tempfile import TemporaryDirectory
        from tools.synthetic.generate import generate
        path = getattr(parent, "_standard_zip", None)
        if not path or not path.is_file():
            parent.progress = dict(text="Preparing 52 simulated sections…", done=0, total=1)
            path = parent.newdir() / "Mosaic-Standard.zip"
            with TemporaryDirectory() as tmp:
                generate(tmp, "Standard")
                source = Path(tmp) / "native.zip"
                check_batch("Standard", source)
                shutil.copyfile(source, path)
            parent._standard_zip = path
        return parent.download(path)
    if action == "demo_open":
        size = req.get("size")
        if size not in FIXTURES:
            raise ValueError("Choose Mini or Standard.")
        folder = parent.newdir()
        try:
            path = folder / f"Mosaic-{size}.zip"
            _source(parent, req, size, path)
            current = Tutorial(parent, size, folder)
            result = current.open(path)
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        if session:
            session.close(parent)
        parent.tutorial = current
        current.publish_files(parent)
        return result
    if not session or req.get("token") != session.token:
        raise ValueError("Open the tutorial again to start a new session.")
    if action == "demo_copy":
        return _copy_study(session, parent, req.get("holdout") is True)
    if action == "demo_close":
        session.close(parent)
        return {}
    if action == "demo_run":
        result = session.run(req)
    elif action == "demo_validate":
        result = session.check(req.get("run"))
    else:
        raise ValueError("Unknown tutorial operation.")
    session.publish_files(parent)
    return result
