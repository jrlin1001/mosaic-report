"""Narrow adapters for slide-level tables and the portable MATLAB summary layout."""
import csv
import io
import math
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.io import loadmat

SCOPES = ("Whole", "InsideROI", "OutsideROI")
ALIASES = {
    "patient": ("patient_id", "patient", "patient_provider_label"),
    "slide": ("slideName", "slide", "slide_id"),
    "sample": ("sample", "sample_id"),
    "group": ("Response", "group", "cohort"),
    "source": ("source", "dataset"), "batch": ("batch",),
    "timepoint": ("timepoint", "visit"), "section": ("section",)
}
# Report measurements are opt-in. Never copy arbitrary metadata, raw means or coordinates.
UNSAFE = re.compile(r"patient|subject|participant|provider|identifier|barcode|accession|sample|slide|section|birth|address|clinical|hospital|site|date|(^|_)id($|_)|cellid|https?", re.I)


def check_name(name):
    if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9α-ωΑ-Ω][A-Za-z0-9α-ωΑ-Ω_ .+()/−-]{0,63}", name)
            or UNSAFE.search(name) or re.search(r"\d{6}", name)):
        raise ValueError("Remove identifier-like or unsupported names from the selected features.")
    return name


def joint_gate(key, columns=()):
    """Recognize two gates, without splitting marker names like Trop2p or EpCAMp."""
    if not key.endswith("p"):
        return False
    # Some legacy summaries only export the joint CD call. Other panels
    # can use a separator or supply the constituent gate columns.
    if re.fullmatch(r"CD[0-9]+[a-zA-Z]*pCD[0-9]+[a-zA-Z]*p", key):
        return True
    if re.fullmatch(r".+p[_+]+[A-Za-z0-9].*p", key):
        return True
    return any(key[:i] in columns and key[i:] in columns
               for i in range(2, len(key)-1) if key[i-1] == "p")


def feature(col):
    if not col.startswith("mean_"):
        return None
    key = col[5:]
    topic = re.fullmatch(r"topic([1-9][0-9]*)", key, re.I)
    if topic:
        return f"topic:Topic {int(topic[1])}"
    if key.upper() in ("IFM1", "IFM2"):
        return "ifm:" + key.upper()
    if not key.endswith("p") or UNSAFE.search(key):
        return None
    return ("double:" if joint_gate(key) else "gate:") + check_name(key)


def file_scope(name):
    key = re.sub("[^a-z0-9]", "", Path(name).stem.lower())
    for scope, endings in zip(SCOPES, [("whole", "wholesample"), ("insideroi", "tumorregion"), ("outsideroi", "otherregion")]):
        if key.endswith(endings):
            return scope
    return ""


def _values(names, values):
    out = {}
    for label, raw in zip(names, values):
        if label is None or raw is None or str(raw).strip().lower() in ("", "na", "nan"):
            continue
        val = float(raw)
        if label.startswith("ifm:"):
            if val not in range(5):
                raise ValueError("Imported IFM scores must be integers from 0 to 4.")
        elif not 0 <= val <= 1:
            raise ValueError("Gate and topic columns must contain fractions between 0 and 1.")
        out[label] = val
    return out


def _count(n):
    n = float(n)
    if not math.isfinite(n) or not n.is_integer() or n <= 0:
        raise ValueError("GroupCount must be a positive integer. Omit unavailable regions.")
    return int(n)


def csv_rows(content, default_scope):
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    header = reader.fieldnames or []
    if len(set(k.lower() for k in header)) != len(header):
        raise ValueError("Duplicate summary column names.")
    if "GroupCount" not in header:
        raise ValueError("Summary CSVs need GroupCount. Use Data for cell-level tables.")
    features = {k: feature(k) for k in header if k.startswith("mean_")}
    features = {k: v for k, v in features.items() if v}
    if not features or len(set(features.values())) != len(features):
        raise ValueError("Provide distinct mean_<gate>p, mean_topicN or mean_IFM1/2 fields.")
    for raw in reader:
        if None in raw or any(x is None for x in raw.values()):
            raise ValueError("Malformed summary row. Check column counts.")
        fields = {k.lower(): v.strip() for k, v in raw.items()}
        row = {key: next((fields[a.lower()] for a in aliases if fields.get(a.lower())), "")
               for key, aliases in ALIASES.items()}
        row["sample"] = row["sample"] or row["slide"]
        row["source"] = row["source"] or "Input"
        region = fields.get("scope") or default_scope
        if region not in SCOPES:
            raise ValueError("Set scope to Whole, InsideROI or OutsideROI, or choose the file role.")
        row.update(n=_count(raw["GroupCount"]), scope=region,
                   values=_values(features.values(), (raw[k] for k in features)))
        yield row


def _strings(value):
    return [str(x).strip() for x in np.asarray(value).reshape(-1)]


def matlab(content):
    """Only import named summary arrays. Never deserialize a MATLAB session or run .m files."""
    keys = ["slideName", "patient_id", "Response", "region", "feature", "GroupCount", "fraction",
            "labelp", "arrayClusterScore", "topicWeights", "topicMarkers"]
    try:
        m = loadmat(io.BytesIO(content), variable_names=keys, simplify_cells=True)
        names = _strings(m["slideName"])
    except Exception as err:
        raise ValueError("Select a portable MAT v5 summary with slideName, or use CSVs. Raw v7.3 workspaces are unsupported.") from err
    if not names or "" in names or len(set(names)) != len(names):
        raise ValueError("MAT slideName must contain unique names.")
    n = len(names)
    patients = _strings(m["patient_id"]) if "patient_id" in m else [""] * n
    groups = _strings(m["Response"]) if "Response" in m else [""] * n
    if len(patients) != n or len(groups) != n:
        raise ValueError("MAT metadata length mismatch.")
    rows, pairs, weights = [], {}, {}
    if "fraction" in m:
        regions = _strings(m["region"])
        labels = [feature("mean_" + v) for v in _strings(m["feature"])]
        if (not set(regions) <= set(SCOPES) or len(set(regions)) != len(regions)
                or None in labels or len(set(labels)) != len(labels)):
            raise ValueError("Verify the MAT feature and region arrays.")
        def array(column, shape):
            x = np.asarray(m[column], dtype=float)
            if x.shape != tuple(i for i in shape if i != 1):
                raise ValueError("MAT array dimensions do not match their labels.")
            return x.reshape(shape)
        values = array("fraction", (n, len(labels), len(regions)))
        counts = array("GroupCount", (n, len(regions)))
        for i, name in enumerate(names):
            for j, region in enumerate(regions):
                rows.append(dict(patient=patients[i], slide=name, sample=name, source="Input",
                                 group=groups[i], timepoint="", batch="", section="", scope=region,
                                 n=_count(counts[i, j]), values=_values(labels, values[i, :, j])))
    if "arrayClusterScore" in m:
        markers = [check_name(x) for x in _strings(m["labelp"])]
        block = np.asarray(m["arrayClusterScore"], dtype=float)
        k = len(markers)
        if (k < 2 or len(set(markers)) != k or block.shape != ((k,k,n) if n>1 else (k,k))
                or not np.isfinite(block).all() or (block < 0).any()):
            raise ValueError("Expected nonnegative reference × query × slide scores and unique marker labels.")
        block = block.reshape(k,k,n)
        for s, name in enumerate(names):
            pairs[name] = (patients[s], groups[s], {"pair:"+a+"|"+b: float(block[i,j,s])
                           for i,a in enumerate(markers) for j,b in enumerate(markers)})
    if "topicWeights" in m:
        markers = [check_name(x) for x in _strings(m["topicMarkers"])]
        data = np.asarray(m["topicWeights"],dtype=float)
        if data.ndim != 2 or data.shape[0]!=len(markers) or not np.isfinite(data).all() or (data<0).any():
            raise ValueError("Expected a marker by topic matrix of nonnegative weights.")
        weights = dict(markers=markers, matrix=data.tolist())
    return rows, pairs, weights


def validate(rows):
    if not rows:
        raise ValueError("No summary measurements. Include Whole.csv or a complete MAT summary.")
    slides = defaultdict(dict)
    for row in rows:
        if not row["slide"] or not row["patient"]:
            raise ValueError("Provide a slide name and patient ID for every summary row.")
        key = (row["source"], row["slide"], row["section"])
        scopes = slides[key]
        if row["scope"] in scopes:
            raise ValueError("Duplicate slide and scope. Supply one row per section and region.")
        scopes[row["scope"]] = row
    incomplete = 0
    for scopes in slides.values():
        if "Whole" not in scopes:
            raise ValueError("Each slide needs a whole-tissue row.")
        w = scopes["Whole"]
        for row in scopes.values():
            if any(row[k] != w[k] for k in ["patient","sample","timepoint","group","batch"]):
                raise ValueError("Inconsistent patient, specimen, visit, response or batch between scopes.")
            if row["n"] > w["n"]:
                raise ValueError("The region has more cells than the whole section.")
        if len(scopes) != 3:
            incomplete += 1
            continue
        a,b = scopes["InsideROI"], scopes["OutsideROI"]
        if w["n"] != a["n"]+b["n"]:
            raise ValueError("Inside and outside counts must sum to the whole section.")
        for k in w["values"].keys() & a["values"].keys() & b["values"].keys():
            if k.startswith(("gate:", "double:", "topic:")):
                pooled = sum(x["values"][k]*x["n"] for x in (a,b))/w["n"]
                if abs(pooled-w["values"][k]) > 2e-5:
                    raise ValueError("Count-weighted region fractions do not reconstruct the whole section.")
    return incomplete


def read_summaries(files):
    """files contains (file name, bytes, optional explicit scope) tuples."""
    rows, saved, pairs, weights = [], [], {}, {}
    seen_mat = False
    for name, data, role in files:
        if name.lower().endswith(".mat"):
            if seen_mat:
                raise ValueError("Use a single aligned MAT summary per study.")
            saved, pairs, weights = matlab(data)
            seen_mat = True
        else:
            rows.extend(csv_rows(data, role or file_scope(name)))
    if saved and rows:
        by_key = {(r["slide"],r["scope"]): r for r in saved}
        if set(r["slide"] for r in rows) != set(r["slide"] for r in saved):
            raise ValueError("MAT and CSV slide sets differ.")
        for r in rows:
            other = by_key.get((r["slide"],r["scope"]))
            if other is None or any(other[k]!=r[k] for k in ("patient","group","n")):
                raise ValueError("MAT and CSV scopes, IDs or counts differ.")
            if any(abs(v-other["values"].get(k, -1)) > 2e-5 for k,v in r["values"].items()):
                raise ValueError("MAT and CSV values are inconsistent.")
    rows = rows or saved
    # Use the same family in all tissue scopes, including sparse exports
    # that only contain the component columns in the whole slide.
    names = {k.split(":", 1)[1] for row in rows for k in row["values"]
             if k.startswith(("gate:", "double:"))}
    pairs_by_name = {"gate:" + k: "double:" + k for k in names if joint_gate(k, names)}
    if pairs_by_name:
        for row in rows:
            row["values"] = {pairs_by_name.get(k, k): v for k, v in row["values"].items()}
    partial = validate(rows)
    methods = ["Slide summaries use recorded fractions. Inside and outside counts and weighted fractions are checked when both are present."]
    if pairs:
        whole = [r for r in rows if r["scope"]=="Whole"]
        if len(whole)!=len(pairs) or set(r["slide"] for r in whole)!=set(pairs):
            raise ValueError("One unique whole-slide row must match each interaction score.")
        for row in whole:
            patient, group, measures = pairs[row["slide"]]
            if (patient and patient!=row["patient"]) or (group and group!=row["group"]):
                raise ValueError("Interaction slide assignments differ from the summaries.")
            row["values"].update(measures)
        methods.append("Imported directional scores use reference | query order. Tests are recomputed from scores, not imported p values.")
    warnings = [f"{partial} sections lack a complete region split. Missing measurements were omitted."] if partial else []
    return dict(rows=rows, weights=weights, methods=methods, warnings=warnings)


def summary_archive(content):
    """Read only standard study summaries in memory. Never extract or execute files."""
    import zipfile
    expected = {"whole.csv", "insideroi.csv", "outsideroi.csv", "cohort.mat"}
    tables = []
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            entries = [item for item in z.infolist() if Path(item.filename).name.lower() in expected]
            if (not entries or len({Path(i.filename).name.lower() for i in entries})!=len(entries)
                    or sum(i.file_size for i in entries)>256*1024*1024):
                raise ValueError("Choose a single coded input ZIP with Whole.csv or Cohort.mat, up to 256 MB expanded.")
            for item in entries:
                tables.append((Path(item.filename).name,z.read(item),""))
    except zipfile.BadZipFile as exc:
        raise ValueError("Invalid coded study archive.") from exc
    return tables
