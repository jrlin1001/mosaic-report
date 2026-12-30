"""Exercise Mini's cross-slide regions and held-out batch in the browser."""
import argparse
import csv
import io
import json
import math
from pathlib import Path
import tempfile
import zipfile

from project_ui_test import TIMEOUT, configure, open_project, save_project
from ui_checks import wait_for_element, wait_for_ui
from ui_test import run


PRIVATE = "Private lymphoid label"
REGIONAL = {"regional_" + suffix + ".csv" for suffix in
            ("mapping", "measurements", "patients", "results", "pairs", "heterogeneity")}
UPDATES = {"update_" + suffix + ".csv" for suffix in
           ("summary", "models", "patients", "results", "batches")}


def download(page, selector):
    with page.expect_download(timeout=TIMEOUT) as item:
        page.click(selector)
    return item.value.path().read_bytes()


def rows(data):
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


def report(page, updated=False):
    wait_for_ui(page, "document.querySelector('#coPreview')?.naturalWidth > 500 && !busyDepth",
                timeout=TIMEOUT)
    assert download(page, "#coPDF").startswith(b"%PDF-")
    with zipfile.ZipFile(io.BytesIO(download(page, "#coDataZip"))) as bundle:
        assert REGIONAL | {"model/reference.json", "model/fitted.npz"} <= set(bundle.namelist())
        recipe = json.loads(bundle.read("recipe.json"))
        assert recipe["regional"]["focus"] == "CD8ap"
        assert any(m["section"] and not m["category"] for m in recipe["regional"]["mappings"])
        for name in bundle.namelist():
            if name.endswith((".csv", ".json")):
                assert PRIVATE.encode() not in bundle.read(name)
        assert PRIVATE in page.locator("#coBody").text_content()
        data = bundle.read("regional_results.csv")
        assert download(page, '[data-csv="regional_results.csv"]') == data
        if updated:
            assert UPDATES <= set(bundle.namelist())
            summary = bundle.read("update_summary.csv")
            assert download(page, '[data-csv="update_summary.csv"]') == summary
            counts, = rows(summary)
            assert [int(counts[k]) for k in ("old_patients", "new_patients", "patients",
                                             "stable_patients")] == [2, 2, 4, 2]
            assert int(counts["verified_measurements"]) > 0
            models = rows(bundle.read("update_models.csv"))
            assert {m["model"] for m in models} == {"IFM", "LDA"}
            assert all(m["comparison"] == "same fitted values" for m in models)
            effects = {r["scope"]: float(r["effect"]) for r in rows(data)
                       if r["feature"] == "gate:CD8ap"}
            assert math.isclose(effects["Tumor center"], 7.960526315789473)
            assert math.isclose(effects["Invasive margin"], -7.894736842105264)
        else:
            assert UPDATES.isdisjoint(bundle.namelist())
        return data


def reopen(page, path):
    save_project(page, path)
    page.click("#project")
    page.click("#projectNew")
    page.locator("#dialog").wait_for(state="hidden")
    page.locator("#progress").wait_for(state="hidden")
    open_project(page, path)


def preview(page, batch):
    page.click("#coUpdate")
    page.locator("#mdFiles").set_input_files(batch)
    wait_for_element(page, "#mdImport")
    page.click("#mdImport")
    wait_for_element(page, "#upApply")
    page.locator("#progress").wait_for(state="hidden")
    assert page.is_hidden("#mdCurrent")


def exercise(page):
    configure(page)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        batch = folder / "held-out.zip"
        page.click("#demoMini")
        wait_for_element(page, "#demoRun")
        page.click(".demo-tip summary")
        batch.write_bytes(download(page, "#demoHoldout"))
        wait_for_element(page, "#coRun")
        assert all(page.is_checked("#" + flag) for flag in ("coRegional", "coQC", "coIFM", "coLDA"))
        assert page.input_value("#coVisit") == "Visit 1"
        assert page.input_value("#rgFocus") == "CD8ap"
        region = page.get_by_label("Category for ROI_Lymphoid", exact=True)
        region.select_option("Custom 1")
        page.fill("#rgAlias0", PRIVATE)
        page.select_option("#rgSection", index=1)
        region.select_option("")
        reopen(page, folder / "regional-draft.mosaic-report")
        assert region.input_value() == "Custom 1" and page.input_value("#rgAlias0") == PRIVATE
        page.click("#coRun")
        wait_for_element(page, "#coUpdate")
        original = report(page)
        reopen(page, folder / "baseline.mosaic-report")
        assert download(page, "#practiceZIP") == batch.read_bytes()
        preview(page, batch)
        assert page.is_enabled("#upApply")
        page.click("#upBack")
        page.click("#mdImport")
        wait_for_element(page, "#upApply")
        page.click("#upApply")
        page.locator("#dialog:not([open]), #problem:visible").first.wait_for(state="attached")
        assert page.is_hidden("#problem"), page.inner_text("#problem")
        assert page.locator("[data-run]").count() == 2
        updated = report(page, updated=True)
        reopen(page, folder / "updated.mosaic-report")
        assert download(page, '[data-csv="regional_results.csv"]') == updated
        preview(page, batch)
        assert page.is_disabled("#upApply")
        page.keyboard.press("Escape")
        assert page.locator("[data-run]").count() == 2
        page.locator("[data-run]").last.click()
        assert download(page, '[data-csv="regional_results.csv"]') == original
        print("PASS Mini regional editor, held-out update, model reuse, duplicate rejection and history")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe")
    run(parser.parse_args().exe, exercise)
