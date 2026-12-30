"""Save three projects and reopen them in a fresh app process and browser profile."""
import argparse
import json
from pathlib import Path
import tempfile
import zipfile

from tutorial_ui_test import check_tutorial
from ui_checks import wait_for_ui
from ui_test import run


TIMEOUT = 240000
CAPTION = "Check this caption after reopening"


def configure(page):
    page.set_default_timeout(TIMEOUT)
    page.on("dialog", lambda d: d.accept(d.default_value) if d.type == "prompt" else d.accept())


def save_project(page, path):
    page.click("#project")
    page.fill("#projectName", path.stem)
    with page.expect_download(timeout=TIMEOUT) as item:
        page.click("#projectSave")
    assert item.value.suggested_filename.endswith(".mosaic-report")
    item.value.save_as(path)
    assert path.stat().st_size > 0
    page.locator("#dialog").wait_for(state="hidden")
    print("PASS saved", path.name, path.stat().st_size, "bytes", flush=True)


def open_project(page, path):
    page.click("#project")
    page.locator("#projectFile").set_input_files(path)
    page.locator("#dialog:not([open]), #problem:visible").first.wait_for(state="attached")
    if page.locator("#problem:visible").count():
        raise AssertionError(page.inner_text("#problem"))
    page.locator("#progress").wait_for(state="hidden")
    assert page.title() == path.stem + " · Mosaic Report"


def editable_tables(page):
    wait_for_ui(page, "document.querySelector('#coPreview')?.naturalWidth > 500", timeout=TIMEOUT)
    with page.expect_download(timeout=TIMEOUT) as pdf:
        page.click("#coPDF")
    assert pdf.value.path().read_bytes().startswith(b"%PDF-")
    with page.expect_download(timeout=TIMEOUT) as tables:
        page.click("#coDataZip")
    with zipfile.ZipFile(tables.value.path()) as z:
        recipe = json.loads(z.read("recipe.json"))
        assert recipe["kind"] == "slide" and recipe["saved_analyses"] == 1
        assert any(name.endswith("_settings.json") for name in z.namelist())
        return z.read("measurements.csv"), recipe


def save_draft(page, path):
    page.click('#tabs [data-tab="Explore"]')
    page.click("#lReport")
    wait_for_ui(page, "window.reportAdditions.length === 1 && !busyDepth", timeout=TIMEOUT)
    page.click('#tabs [data-tab="Report"]')
    page.click("#mode-slide")
    page.click("#coUse")
    page.click("#profileRun")
    measurements, _ = editable_tables(page)
    page.click("#outlineEdit")
    page.fill("#caption0", CAPTION)
    page.uncheck("#show2")
    page.click('[data-i="3"][data-move="-1"]')
    assert page.is_disabled("#coPDF")
    save_project(page, path)
    return measurements


def check_draft(page, path, measurements):
    open_project(page, path)
    assert page.input_value("#caption0") == CAPTION
    assert not page.is_checked("#show3")
    assert page.is_disabled("#coPDF") and page.is_disabled("#coDataZip")
    assert page.evaluate("window.reportAdditions.length") == 1
    assert page.locator("[data-run]").count() == 1
    page.fill("#caption0", "Updated after reopening")
    page.click("#outlineUpdate")
    wait_for_ui(page, "document.querySelectorAll('[data-run]').length === 2 && !busyDepth", timeout=TIMEOUT)
    updated, recipe = editable_tables(page)
    assert updated == measurements
    layout = recipe["layout"]
    assert layout[0]["key"] == "findings" and layout[0]["caption"] == "Updated after reopening"
    assert layout[3]["key"] == "markers" and not layout[3]["visible"]
    print("PASS reopened a draft, updated its outline and retained analyses and measurements", flush=True)
    page.click("#project")
    with page.expect_download(timeout=TIMEOUT) as copy:
        page.click("#projectSaveAs")
    assert copy.value.suggested_filename.endswith(".mosaic-report")
    assert copy.value.path().stat().st_size > 0
    assert page.title() != path.stem + " · Mosaic Report"
    page.click("#project")
    page.click("#projectNew")
    wait_for_ui(page, "!M.sections.length && !window.reportAdditions.length && !busyDepth", timeout=TIMEOUT)
    assert page.title() == "Mosaic Report"
    assert page.locator("[data-run]").count() == 0
    print("PASS saved a copy and started an empty project", flush=True)


def check_projects(exe, standard):
    with tempfile.TemporaryDirectory() as folder:
        def path(name):
            return Path(folder) / (name + ".mosaic-report")

        def save_session(page):
            configure(page)
            original = check_tutorial(page, standard, save=lambda p, name: save_project(p, path(name)))
            measurements = save_draft(page, path("Editable"))
            return page.url, original, measurements

        def reopen_session(page):
            configure(page)
            assert page.url != original_url
            restored = check_tutorial(page, standard, restore=lambda p, name: open_project(p, path(name)))
            assert original.keys() == restored.keys(), original.keys() ^ restored.keys()
            for key in original:
                assert original[key] == restored[key], ("Changed after reopening", key)
            print("PASS identical Mini and Standard inputs, PDFs, tables, models and validation CSVs", flush=True)
            check_draft(page, path("Editable"), measurements)

        original_url, original, measurements = run(exe, save_session)
        run(exe, reopen_session)


if __name__ == "__main__":
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("--exe", help="Extracted Windows executable (defaults to the source app)")
    options.add_argument("--standard", required=True, type=Path, help="Path to Mosaic-Standard.zip")
    args = options.parse_args()
    check_projects(args.exe, args.standard.resolve(strict=True))
