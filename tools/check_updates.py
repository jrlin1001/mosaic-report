"""Exercise both editable tutorial cohorts and the real append/project protocols."""
import argparse
import base64
import csv
import io
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean
import sys
from tempfile import TemporaryDirectory
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from workspace import Workspace, jsonbytes

REGIONS = {"Whole": None, "Tumor center": "ROI_Center", "Invasive margin": "ROI_Margin"}


def send(ws, action, **data):
    return json.loads(jsonbytes(ws.dispatch(dict(action=action, **data))))


def fetch(ws, item):
    return ws.files[item["download"]].read_bytes()


def upload(ws, data, name, kind="mosaic"):
    token = send(ws, kind + "_begin")["token"]
    for pos in range(0, len(data), 4*1024**2):
        send(ws, kind + "_chunk", token=token, offset=pos, name=name,
             data=base64.b64encode(data[pos:pos+4*1024**2]).decode())
    return token


def save(ws, name, study, history, model):
    first = history[0]
    ui = dict(version=1, tab="Report", active=next(iter(ws.sections)), panels=[], selected=[],
              cohort=dict(step=3, history=history, study=study, cfg=first["recipe"], selected=first["id"],
                          model=model, token=first["id"], page=0),
              studio=dict(mode="cohort", archive=[], added=[]))
    return fetch(ws, send(ws, "project_save", name=name, ui=ui))


def reopen(data, path):
    ws = Workspace(path)
    result = send(ws, "project_open", token=upload(ws, data, "Study.mosaic-report", "project"))
    assert not result["stale"], result["stale"]
    return ws, result["ui"]["cohort"]


def check(ws, entry, size):
    # Derive the reference directly from QC-filtered cell masks. Repeated
    # sections are averaged within one patient before either group is compared.
    expected = defaultdict(list)
    for s in ws.sections.values():
        if s.meta["timepoint"] != "T0":
            continue
        frame = s.df.loc[s.df.QC_Pass.eq(1)]
        for scope, col in REGIONS.items():
            rows = frame if col is None else frame.loc[frame[col].eq(1)]
            expected[scope, s.meta["cohort"], s.meta["patient"]].append(100*rows.CD8ap.mean())
    folder = ws.cohort.history[entry["id"]]["coded"]
    def table(name):
        with (folder / name).open(encoding="utf-8-sig", newline="") as fp:
            return list(csv.DictReader(fp))
    rows = table("regional_results.csv")
    statements = table("findings.csv")
    assert len(statements) == 3 and {r["scope"] for r in statements} == set(REGIONS)
    for r in statements:
        assert r["source"] == "regional_results.csv"
        source = rows[int(r["row"]) - 1]
        assert source["feature"] == r["feature"] == "gate:CD8ap"
        assert r["scope"] == source["scope"] and r["effect"] == source["effect"]
    assert table("report_sections.csv")[0]["section"] == "findings"
    trace = send(ws, "cohort_trace", run=entry["id"])
    for scope in REGIONS:
        r, = [x for x in rows if x["scope"] == scope and x["feature"] == "gate:CD8ap"]
        for group in ("A", "B"):
            values = [mean(x) for (region, arm, _), x in expected.items() if arm == group and region == scope]
            assert int(r["n"+group.lower()]) == len(values)
            assert abs(mean(values)-float(r[group.lower()])) < 1e-10
        idx = next(i for i, x in enumerate(trace["choices"]) if x["scope"] == scope and x["feature"] == "gate:CD8ap")
        linked = send(ws, "cohort_trace", run=entry["id"], index=idx)
        assert len(linked["patients"]) == int(r["na"])+int(r["nb"])
        assert all(p["parts"] for p in linked["patients"])
        print(size, scope, "A, B, difference", *(round(float(r[k]), 3) for k in ("a", "b", "effect")), flush=True)
    assert len([x for x in table("regional_pairs.csv") if x["feature"] == "gate:CD8ap"]) == len(expected)//3
    assert "regional_heatmap" in [x["key"] for x in entry["outline"]]
    assert fetch(ws, entry["report"]).startswith(b"%PDF-")
    for page in entry["pages"]:
        assert ws.files[page].read_bytes().startswith(b"\x89PNG")
    with zipfile.ZipFile(io.BytesIO(fetch(ws, entry["data"]))) as z:
        assert z.testzip() is None
        for name in ("model/reference.json", "model/fitted.npz", "ifm_components.csv", "regional_results.csv"):
            assert z.read(name)
        for item in entry["tables"]:
            assert any(fetch(ws, item) == z.read(n) for n in z.namelist() if Path(n).name == item["name"])


def exercise(size, standard, out=None):
    original, held = (2, 2) if size == "Mini" else (16, 8)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        ws = Workspace(root / "start")
        token = upload(ws, standard.read_bytes(), standard.name) if size == "Standard" else None
        demo = send(ws, "demo_open", size=size, token=token)
        loaded = send(ws, "demo_copy", token=demo["token"], holdout=True)
        info = send(ws, "cohort_inspect", kind="cells")
        assert info["patients"] == original and info["simulation"]
        cfg = loaded["tutorial_settings"]
        cfg["publication"] = dict(template="overview", format="scientific")
        cfg["timepoint"] = next(t["value"] for t in info["labels"]["timepoint"] if t["label"] == "T0")
        cfg["regional"] = dict(focus="CD8ap", mappings=[
            dict(code=o["code"], category=o["category"]) for o in info["regional"]["options"]
            if o["category"] in REGIONS])
        first = send(ws, "cohort_run", settings=cfg, token=info["token"], lda_model=loaded["tutorial_lda"])
        first["holdout"] = loaded["holdout"]
        check(ws, first, size)
        pdf, data = fetch(ws, first["report"]), fetch(ws, first["data"])
        model = dict(name="fitted.npz", data=loaded["tutorial_lda"])
        start = save(ws, size+"-initial", info, [first], model)
        ws, saved = reopen(start, root / "reopened")
        batch = saved["history"][0]["holdout"]
        token = upload(ws, fetch(ws, batch), batch["name"])
        send(ws, "mosaic_scan", token=token)
        preview = send(ws, "update_preview", token=token, run=first["id"])
        assert not preview["errors"], preview["errors"]
        assert preview["new_patients"] == held and not preview["overlap_patients"]
        assert len(ws.sections) == info["sections"]
        result = send(ws, "update_apply", token=preview["token"])
        updated = result["entry"]
        assert result["study"]["patients"] == original + held
        assert updated["update"]["stable_patients"] == original
        assert len(ws.sections) == demo["sections"]
        assert pdf == fetch(ws, first["report"]) and data == fetch(ws, first["data"])
        check(ws, updated, size)
        with zipfile.ZipFile(io.BytesIO(fetch(ws, updated["data"]))) as archive:
            for key in ("summary", "batches", "patients", "models", "results"):
                assert archive.read("update_" + key + ".csv")
        print("PASS", size, "append", updated["update"], flush=True)
        final = save(ws, size+"-updated", result["study"], [updated, first], result["model"])
        check_ws, history = reopen(final, root / "updated")
        assert [e["id"] for e in history["history"]] == [updated["id"], first["id"]]
        for item in (first, updated):
            for key in ("report", "data"):
                assert fetch(ws, item[key]) == fetch(check_ws, item[key])
        if out:
            out.mkdir(parents=True, exist_ok=True)
            (out / f"{size}-initial.mosaic-report").write_bytes(start)
            (out / f"{size}-updated.mosaic-report").write_bytes(final)
            (out / f"{size}-updated.pdf").write_bytes(fetch(ws, updated["report"]))
            (out / f"{size}-tables.zip").write_bytes(fetch(ws, updated["data"]))
            (out / batch["name"]).write_bytes(fetch(ws, batch))
        print("PASS", size, "immutable original and updated reports after reopening", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--standard", type=Path, default=ROOT/"dist"/"Mosaic-Standard.zip")
    p.add_argument("--size", choices=("Mini", "Standard", "both"), default="both")
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    for name in (("Mini", "Standard") if args.size == "both" else [args.size]):
        exercise(name, args.standard, args.out)
