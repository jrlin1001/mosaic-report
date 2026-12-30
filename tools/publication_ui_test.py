"""Exercise publication layouts, evidence and saved edits in a real browser."""
import argparse
import io
import json
from pathlib import Path
import tempfile
import zipfile

from project_ui_test import TIMEOUT
from regional_ui_test import download, reopen, rows
from ui_checks import wait_for_element, wait_for_ui
from ui_test import run


def generate(page, button):
    prior = page.locator("[data-run]").count()
    page.click("#" + button)
    wait_for_ui(page, """n => !busyDepth && (document.querySelector('#coError:not([hidden])') ||
        (document.querySelectorAll('[data-run]').length > n &&
        document.querySelector('#coPreview')?.naturalWidth > 500))""", arg=prior, timeout=TIMEOUT)
    assert page.is_hidden("#coError"), page.inner_text("#coError")
    assert download(page, "#coPDF").startswith(b"%PDF-")
    with zipfile.ZipFile(io.BytesIO(download(page, "#coDataZip"))) as archive:
        recipe = json.loads(archive.read("recipe.json"))
        sections = rows(archive.read("report_sections.csv"))
        findings = rows(archive.read("findings.csv"))
        assert download(page, '[data-csv="findings.csv"]') == archive.read("findings.csv")
        pages = page.locator("#coPage option").count()
        assert sum(int(s["included_pages"]) for s in sections) == pages
        assert 1 <= len(findings) <= 3
        for item in findings:
            evidence = rows(archive.read(item["source"]))[int(item["row"]) - 1]
            assert item["feature"] == (evidence.get("feature") or evidence["marker"])
        return recipe, findings, pages


def exercise(page):
    discarded = []
    def dialog(d):
        if d.message.startswith("Discard the pending report edits?"):
            discarded.append(d.message)
            d.dismiss()
        else:
            d.accept(d.default_value) if d.type == "prompt" else d.accept()
    page.set_default_timeout(TIMEOUT)
    page.on("dialog", dialog)
    page.click("#coUse")
    assert page.input_value("#pubTemplate") == "slide"
    assert page.input_value("#pubFormat") == "scientific"
    recipe, findings, pages = generate(page, "profileRun")
    assert 2 < pages <= 10 and findings[0]["feature"] == "CD45p"
    assert recipe["layout"][0]["key"] == "findings"
    assert "2,198" in findings[0]["text"]
    page.click("#outlineEdit")
    page.click("#findingPage0")
    assert int(page.input_value("#coPage")) + 1 == int(findings[0]["section_first_page"])
    assert download(page, "#findingCSV0") == download(page, '[data-csv="measurements.csv"]')
    page.fill("#findingText0", "Temporary draft.")
    assert page.is_disabled("#coPDF") and page.is_disabled("#coDataZip")
    page.click("#findingReset0")
    assert page.input_value("#findingText0") == findings[0]["original"]
    note = "Review of the CD45 gate <one slide>."
    page.fill("#findingText0", note)
    page.uncheck("#findingShow1")
    page.click('[data-i="2"][data-move="-1"]')
    page.click("[data-run].active")
    assert not discarded and page.input_value("#findingText0") == note
    page.click("#coNew")
    assert len(discarded) == 1 and page.input_value("#findingText0") == note
    with tempfile.TemporaryDirectory() as tmp:
        reopen(page, Path(tmp) / "finding-draft.mosaic-report")
    assert page.input_value("#findingText0") == note and not page.is_checked("#findingShow1")
    assert page.is_disabled("#coPDF")
    recipe, edited, _ = generate(page, "outlineUpdate")
    assert edited[0]["text"] == note and edited[0]["edited"] == "True"
    assert len(edited) == len(findings) - 1 and recipe["layout"][1]["key"] == "markers"
    assert note not in json.dumps(recipe)
    page.click("#outlineEdit")
    page.select_option("#pubFormat", "executive")
    assert page.is_hidden("#sectionList") and page.is_disabled("#coPDF")
    page.locator("[data-run]").last.click()
    assert len(discarded) == 2 and page.input_value("#pubFormat") == "executive"
    _, regenerated, pages = generate(page, "outlineUpdate")
    assert pages == 2 and regenerated[0]["text"] == findings[0]["original"]
    page.click("#outlineEdit")
    page.check("#show2")
    recipe, _, pages = generate(page, "outlineUpdate")
    assert pages > 2 and not recipe["layout"][2]["auto"]
    page.click("#outlineEdit")
    page.click("#pubAuto")
    _, _, pages = generate(page, "outlineUpdate")
    assert pages == 2
    print("PASS finding evidence, edited project, manual pages and automatic reselection", flush=True)

    page.click("#coNew")
    page.click("#mode-roi")
    page.click("#coUse")
    assert page.input_value("#pubTemplate") == "roi"
    page.select_option("#pubFormat", "complete")
    recipe, findings, pages = generate(page, "profileRun")
    assert recipe["publication"] == dict(template="roi", format="complete")
    assert findings[0]["source"] == "roi_contrasts.csv" and pages > 2
    page.click("#coNew")
    page.click("#mode-cohort")
    page.click("#coDemo")
    wait_for_element(page, "#coRun")
    assert page.input_value("#pubTemplate") == "overview"
    assert page.is_checked("#coLDA") and page.is_checked("#coIFM")
    page.select_option("#pubTemplate", "response")
    page.select_option("#coMode", "descriptive")
    assert page.input_value("#pubTemplate") == "overview"
    assert not page.locator('#pubTemplate option[value="response"]').count()
    page.select_option("#coMode", "groups")
    recipe, _, pages = generate(page, "coRun")
    assert recipe["publication"] == dict(template="overview", format="scientific")
    assert 2 < pages <= 10
    results = download(page, '[data-csv="results.csv"]')
    page.click("#outlineEdit")
    page.select_option("#pubTemplate", "immune")
    page.select_option("#pubFormat", "executive")
    recipe, findings, pages = generate(page, "outlineUpdate")
    assert pages == 2 and recipe["publication"]["template"] == "immune"
    assert findings[0]["feature"].startswith("ifm:")
    assert results == download(page, '[data-csv="results.csv"]')
    assert len(discarded) == 2, "Clean drafts should not request confirmation"
    print("PASS complete ROI, cohort and immune templates with identical source statistics", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe")
    run(parser.parse_args().exe, exercise)
