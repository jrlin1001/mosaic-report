"""Use the real report controls, frozen references, exports and independent checker."""
import csv
from hashlib import sha256
import io
import json
import os
import time
from pathlib import Path
import zipfile

from ui_checks import wait_for_ui


def check_tutorial(page, standard, *, save=None, restore=None):
    """Generate fresh lessons, or exercise every stored lesson without regenerating it."""
    snapshots = {}

    def click(key):
        page.locator("#" + key).click()

    def wait(selector):
        page.locator(selector + ", #coError:visible, #problem:visible").first.wait_for(state="visible", timeout=240000)
        page.locator("#progress").wait_for(state="hidden", timeout=240000)
        error = page.locator("#coError:visible, #problem:visible")
        if error.count():
            raise AssertionError(error.first.inner_text())

    last_download = 0.0
    def fetch(selector):
        # Reopening ten precomputed reports can hit Chromium's burst limit.
        # Pace real clicks, still require every file and compare its contents.
        nonlocal last_download
        remaining = .16 - (time.monotonic() - last_download)
        if remaining > 0:
            time.sleep(remaining)
        with page.expect_download(timeout=240000) as item:
            page.locator(selector).click()
        data = item.value.path().read_bytes()
        last_download = time.monotonic()
        return data

    def screenshot(name):
        if os.environ.get("MOSAIC_SCREENSHOTS"):
            root = Path(os.environ["MOSAIC_SCREENSHOTS"])
            root.mkdir(exist_ok=True, parents=True)
            page.screenshot(path=root / f"guided-{name}.png")

    wait("#demoMini")
    assert page.locator("#demoDownload").is_enabled()
    if not restore:
        with zipfile.ZipFile(io.BytesIO(fetch("#demoDownload"))) as built, zipfile.ZipFile(standard) as fixture:
            assert sorted(built.namelist()) == sorted(fixture.namelist())
            assert all(built.read(k) == fixture.read(k) for k in fixture.namelist())
    initial = page.evaluate("M.sections.map(s => s.id)")
    assert initial
    screenshot("home")
    for size in ["Mini", "Standard"]:
        if restore:
            restore(page, size)
            wait("#demoResult")
            assert page.locator("#demo-slide").get_attribute("aria-pressed") == "true"
            assert page.locator("#demoPage").input_value() == "1"
            click("demoPrev")
        elif size == "Mini":
            click("demoMini")
        else:
            page.locator("#demoFile").set_input_files(str(standard))
        wait("#demoCheck" if restore else "#demoRun")
        assert size in page.locator("#workspace h1").locator("..").inner_text()
        source = fetch("#demoInput")
        snapshots[size, "input"] = sha256(source).digest()
        if size == "Standard":
            assert source == standard.read_bytes()
        with zipfile.ZipFile(io.BytesIO(source)) as z:
            manifest = list(csv.DictReader(io.StringIO(z.read("manifest.csv").decode())))
            assert len(manifest) == (8 if size == "Mini" else 52)
        for case in ("slide", "roi", "center", "margin", "paired"):
            if case in ("slide", "roi", "center"):
                click("demo-cohort" if case == "center" else "demo-" + case)
            if case in ("center", "margin", "paired"):
                page.select_option("#demoContrast", case)
            if restore:
                wait("#demoResult")
                assert page.locator("#demoResult").get_attribute("data-passed") == "true"
                previous = fetch("#demoCSV")
            else:
                wait("#demoRun")
                click("demoRun")
            wait("#demoCheck")
            wait_for_ui(page, "document.querySelector('#demoPreview')?.naturalWidth > 500", timeout=240000)
            click("demoNext")
            assert page.locator("#demoPage").input_value() == "1"
            click("demoPrev")
            assert page.locator("#demoPage").input_value() == "0"
            pdf = fetch("#demoPDF")
            assert pdf.startswith(b"%PDF-") and len(pdf) > 10000
            snapshots[size, case, "pdf"] = sha256(pdf).digest()
            with zipfile.ZipFile(io.BytesIO(fetch("#demoZip"))) as z:
                assert z.testzip() is None
                for name in z.namelist():
                    snapshots[size, case, "tables", name] = sha256(z.read(name)).digest()
                recipe = json.loads(z.read("recipe.json"))
                assert recipe["version"] == "2.5.0" and recipe["qc"]
                assert recipe["publication"]["format"] == "scientific"
                assert recipe["layout"][0]["key"] == "findings"
                assert z.read("findings.csv") == fetch('[data-csv="findings.csv"]')
                assert z.read("report_sections.csv") == fetch('[data-csv="report_sections.csv"]')
                for finding in csv.DictReader(io.StringIO(z.read("findings.csv").decode("utf-8-sig"))):
                    evidence = list(csv.DictReader(io.StringIO(z.read(finding["source"]).decode("utf-8-sig"))))
                    source = evidence[int(finding["row"]) - 1]
                    assert finding["feature"] == source.get("feature", source.get("marker"))
                    assert float(finding["a"]) == float(source.get("a", source.get("value")))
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
            validation = fetch("#demoCSV")
            if restore:
                assert previous == validation, (size, case, "validation changed after rechecking")
            snapshots[size, case, "validation"] = sha256(validation).digest()
            data = validation.decode("utf-8-sig")
            checks = list(csv.DictReader(io.StringIO(data)))
            assert len(checks) >= 8 and all(r["Simulation"] == size and r["Report"] == case
                                             and r["Result"] == "PASS" for r in checks)
            assert "IFM" in data and "LDA" in data
            screenshot(f"{size}-{case}")
            print("PASS", size, case, len(checks), "checks, previews, PDF, tables and validation CSV", flush=True)
        click("demo-slide")
        wait("#demoResult")
        if save:
            click("demoNext")
            save(page, size)
        click("demoExit")
        wait("#demoMini")
        sections = page.evaluate("M.sections.map(s=>s.id)")
        snapshots[size, "workspace"] = sections
        if not restore:
            assert sections == initial
    print("PASS exit both tutorials without changing the cell workspace", flush=True)
    return snapshots
