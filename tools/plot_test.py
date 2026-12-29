"""Desktop UI coverage for statistical plots on the three reimported demo tables."""
import csv
import io
import json
import math
import time
import zipfile


EXAMPLE = (b"marker,effect,p,q,low,high\n"
           b"CD45,0.7,0.001,0.003,0.25,0.8\n"
           b"ECAD,-0.5,0.01,0.015,-0.8,-0.2\n"
           b"SMA,0.1,0.03,0.09,-0.15,0.2\n")


def check_plots(page):
    def el(name):
        return page.locator("#" + name)

    def until(condition):
        deadline = time.monotonic() + 90
        while not page.evaluate(condition):
            if page.locator("#problem:visible").count():
                raise AssertionError(el("problem").inner_text())
            if time.monotonic() >= deadline:
                raise AssertionError((condition, el("notice").text_content()))
            page.wait_for_timeout(100)

    def add(kind):
        el("figureKind").select_option(kind)
        el("addPanel").click()

    def save(n):
        el("savePanel").click()
        until(f"!document.querySelector('#dialog').open && panels.length === {n}")

    page.locator("#tabs button").filter(has_text="Figures").click()
    # Reimport changes the section IDs. Remove earlier cards via the normal controls.
    for _ in range(page.evaluate("panels.length")):
        el("fpRemove0").click()
    el("figBatch").uncheck()
    for fmt in ("PDF", "PNG", "JPG"):
        el("fig" + fmt).check()
    el("fig_source_data").check()
    el("figHeight").fill("170")
    el("figHeight").press("Tab")

    for n, kind in enumerate(("volcano", "forest"), 1):
        add(kind)
        el("fpSource").select_option("summary")
        el("fpFile").set_input_files(dict(name="effects.csv", mimeType="text/csv", buffer=EXAMPLE))
        until("document.querySelector('#fpEffect')?.value === 'effect'")
        assert el("fpLabel").input_value() == "marker"
        if kind == "volcano":
            assert el("fpP").input_value() == "q"
            el("fpThreshold").fill("0.2")
        else:
            assert el("fpLow").input_value() == "low"
            assert el("fpHigh").input_value() == "high"
        save(n)

    # Reopening an uploaded panel must preserve the values without another upload.
    el("fpEdit0").click()
    assert el("fpP").input_value() == "q" and el("fpThreshold").input_value() == "0.2"
    el("fpTitle").fill("Patient effects")
    save(2)
    add("bubble")
    el("fpSource").select_option("matrix")
    el("fpGroup").select_option("Cluster")
    el("fpScope").select_option("whole")
    el("fpCutoff").fill("0")
    el("fpClear").click()
    for marker in ("CD45p", "ECADp"):
        el("fpMeasurements").get_by_label(marker, exact=True).check()
    save(3)
    el("previewFigure").click()
    until("document.querySelector('#form img')?.naturalWidth > 500")
    el("closeDialog").click()
    with page.expect_download(timeout=140000) as event:
        el("renderFigure").click()
    el("progress").wait_for(state="hidden", timeout=140000)

    with zipfile.ZipFile(event.value.path()) as archive:
        def rows(filename):
            return list(csv.DictReader(io.StringIO(archive.read(filename).decode("utf-8-sig"))))

        assert archive.testzip() is None
        for ext, signature in (("pdf", b"%PDF"), ("png", b"\x89PNG"), ("jpg", b"\xff\xd8")):
            assert archive.read("figure." + ext).startswith(signature)
        items = json.loads(archive.read("figure.json"))["panels"]
        assert [item["spec"]["kind"] for item in items] == ["volcano", "forest", "bubble"]
        volcano, forest, bubble = items
        assert volcano["title"] == "Patient effects"
        assert (volcano["higher"], volcano["lower"], volcano["threshold"]) == (1, 1, 0.2)
        assert [row["direction"] for row in rows(volcano["summary_file"])] == [
            "higher", "lower", "below cutoff"]
        assert [float(r["q"]) for r in rows(volcano["source_file"])] == [0.003, 0.015, 0.09]
        interval = rows(forest["source_file"])[1]
        assert interval["marker"] == "ECAD"
        assert [float(interval[k]) for k in ("low", "effect", "high")] == [-0.8, -0.5, -0.2]
        matrix = rows(bubble["source_file"])
        assert len(matrix) == 16 and bubble["zero_size"] == 2
        cell = next(r for r in matrix if r["marker"] == "CD45p" and r["group"] == "Group 1")
        for metric in ("fraction", "mean"):
            assert math.isclose(float(cell[metric]), 1487 / 2356, rel_tol=1e-8)
    print("PASS volcano, forest and bubble preview, source statistics and PDF/PNG/JPG export")
