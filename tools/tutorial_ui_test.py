"""Use the real report controls, frozen references, exports and independent checker."""
import csv
import io
import json
import os
from pathlib import Path
import zipfile

from ui_checks import wait_for_ui


def check_tutorial(page, standard):
    def click(key):
        page.locator("#" + key).click()

    def wait(selector):
        page.locator(selector + ", #coError:visible").first.wait_for(state="visible", timeout=240000)
        error = page.locator("#coError:visible")
        if error.count():
            raise AssertionError(error.inner_text())
        page.locator("#progress").wait_for(state="hidden", timeout=240000)

    def fetch(selector):
        with page.expect_download(timeout=30000) as item:
            page.locator(selector).click()
        return item.value.path().read_bytes()

    def screenshot(name):
        if os.environ.get("MOSAIC_SCREENSHOTS"):
            root = Path(os.environ["MOSAIC_SCREENSHOTS"])
            root.mkdir(exist_ok=True, parents=True)
            page.screenshot(path=root / f"guided-{name}.png")

    wait("#demoMini")
    link = page.locator("#demoDownload").get_attribute("href")
    assert link == "https://github.com/jrlin1001/mosaic-report/releases/download/v2.1.0/Mosaic-Standard.zip"
    initial = page.evaluate("M.sections.map(s => s.id)")
    assert initial
    screenshot("home")
    for size in ["Mini", "Standard"]:
        if size == "Mini":
            click("demoMini")
        else:
            page.locator("#demoFile").set_input_files(str(standard))
        wait("#demoRun")
        assert size in page.locator("#workspace h1").locator("..").inner_text()
        source = fetch("#demoInput")
        if size == "Standard":
            assert source == standard.read_bytes()
        with zipfile.ZipFile(io.BytesIO(source)) as z:
            manifest = list(csv.DictReader(io.StringIO(z.read("manifest.csv").decode())))
            assert len(manifest) == (8 if size == "Mini" else 52)
        for case in ("slide", "roi", "center", "margin", "paired"):
            if case in ("slide", "roi", "center"):
                click("demo-cohort" if case == "center" else "demo-" + case)
            else:
                page.select_option("#demoContrast", case)
            wait("#demoRun")
            click("demoRun")
            wait("#demoCheck")
            wait_for_ui(page, "document.querySelector('#demoPreview')?.naturalWidth > 500")
            click("demoNext")
            assert page.locator("#demoPage").input_value() == "1"
            click("demoPrev")
            assert page.locator("#demoPage").input_value() == "0"
            pdf = fetch("#demoPDF")
            assert pdf.startswith(b"%PDF-") and len(pdf) > 10000
            with zipfile.ZipFile(io.BytesIO(fetch("#demoZip"))) as z:
                assert z.testzip() is None
                recipe = json.loads(z.read("recipe.json"))
                assert recipe["version"] == "2.1.0" and recipe["qc"]
                assert z.read("measurements.csv") == fetch('[data-csv="measurements.csv"]')
                if case in ("slide", "roi"):
                    assert recipe["kind"] == case and recipe["saved_analyses"] == 3
                    assert any(f.endswith("_topic_counts.csv") for f in z.namelist())
                    assert any(f.endswith("_scores.csv") for f in z.namelist())
                else:
                    assert recipe["ifm"] and recipe["lda"]
                    assert "model/fitted.npz" in z.namelist() and "model/reference.json" in z.namelist()
                    rows = list(csv.DictReader(io.StringIO(z.read("results.csv").decode("utf-8-sig"))))
                    effect, = [float(r["effect"]) for r in rows if r["feature"]=="gate:CD8ap" and r["scope"]=="InsideROI"]
                    assert abs(effect - {"center":8, "margin":-8, "paired":2}[case]) < .2
            click("demoCheck")
            wait("#demoResult")
            result = page.locator("#demoResult")
            assert result.get_attribute("data-passed") == "true", result.inner_text()
            data = fetch("#demoCSV").decode("utf-8-sig")
            checks = list(csv.DictReader(io.StringIO(data)))
            assert len(checks) >= 8 and all(r["Simulation"] == size and r["Report"] == case
                                             and r["Result"] == "PASS" for r in checks)
            assert "IFM" in data and "LDA" in data
            screenshot(f"{size}-{case}")
            print("PASS", size, case, len(checks), "checks, previews, PDF, tables and validation CSV", flush=True)
        click("demo-slide")
        wait("#demoResult")
        click("demoExit")
        wait("#demoMini")
        assert page.evaluate("M.sections.map(s=>s.id)") == initial
    print("PASS exit both tutorials without changing the cell workspace", flush=True)
