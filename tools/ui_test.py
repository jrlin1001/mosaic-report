"""Drive the extracted Windows launcher or the source build in a real browser."""
import argparse
import io
import os
from pathlib import Path
import subprocess
import sys
import time
import tempfile
import urllib.request
import zipfile

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def run(exe, scenario=None):
    command = [str(Path(exe).resolve())] if exe else [sys.executable, str(ROOT / "app.py")]
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.Popen([*command, "--no-browser"], cwd=tmp, stdout=subprocess.PIPE,
                                stderr=None, text=True, encoding="utf8", errors="replace")
        url=None
        try:
            for line in proc.stdout:
                if line.startswith("http://127.0.0.1:"):
                    url=line.strip()
                    break
                print(line.strip())
            assert url, "Launcher exited before serving the UI."
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get("MOSAIC_CHROME"),channel="chrome" if sys.platform=="win32" else None, headless=True)
                context=browser.new_context(viewport={"width":1450, "height":950})
                page=context.new_page()
                page.set_default_timeout(55000)
                errors=[]
                page.on("pageerror",lambda e: errors.append(str(e)))
                def failed_asset(request):
                    if request.resource_type in ("script", "stylesheet"):
                        name = request.url.split("?")[0].rsplit("/", 1)[-1]
                        errors.append(f"{name}: {request.failure}")
                page.on("requestfailed", failed_asset)
                page.on("console",lambda m: print("console:",m.text[:300]) if m.type=="error" else None)
                def tab(name):
                    page.locator('#tabs button').filter(has_text=name).click()
                def wait():
                    page.locator("#progress").wait_for(state='hidden',timeout=150000)
                def until(condition):
                    deadline=time.monotonic()+120
                    while not page.evaluate(condition):
                        if time.monotonic()>deadline or page.locator('#problem:visible').count():
                            raise AssertionError(condition)
                        page.wait_for_timeout(150)
                def click(key):
                    page.locator("#"+key).click()
                try:
                    page.goto(url)
                    assert not errors, errors
                    assert page.title() == "Mosaic Report"
                    brand = page.locator("header .brand")
                    assert brand.is_visible() and brand.text_content().strip() == "Mosaic Report"
                    wait()
                    page.locator("#mode-cohort").wait_for()
                    assert page.locator("#coDemo").is_hidden()
                    if scenario is not None:
                        result = scenario(page)
                        assert not errors, errors
                        return result
                    if os.environ.get("MOSAIC_TUTORIAL_ZIP"):
                        from tutorial_ui_test import check_tutorial
                        check_tutorial(page, Path(os.environ["MOSAIC_TUTORIAL_ZIP"]).resolve())
                        assert not errors, errors
                        return
                    if os.environ.get("MOSAIC_STUDIO_ONLY")=="1":
                        from studio_ui_test import check_studio
                        check_studio(page)
                        assert not errors,errors
                        return
                    click("mode-cohort")
                    click("coDemo")
                    page.locator("#coRun").wait_for()
                    assert page.locator("#coLDA").is_checked() and page.locator("#coIFM").is_checked()
                    click("coRun")
                    wait()
                    until("document.querySelector('#coPreview')?.naturalWidth>500")
                    click("coNextPage")
                    assert page.locator("#coPage").input_value()=="1"
                    with page.expect_download() as output:
                        click("coPDF")
                    assert output.value.path().read_bytes().startswith(b"%PDF-")
                    with page.expect_download() as output:
                        click("coDataZip")
                    with zipfile.ZipFile(output.value.path()) as z:
                        assert {"results.csv","recipe.json","patients.csv","model/fitted.npz",
                                "model/reference.json","ifm_components.csv"} <= set(z.namelist())
                        results=z.read("results.csv")
                        for family in (b"ifm:IFM1",b"ifm:IFM2",b"graph:",b"topic:",b"double:"):
                            assert family in results, family
                    print("PASS Report preview, patient analysis, IFM1/2, LDA and graph ZIP")
                    click("coNew")
                    page.locator("#coFiles").set_input_files([dict(name="Whole.csv",mimeType="text/csv",
                        buffer=b"slideName,patient_id,Response,GroupCount,mean_CD3p\nS1,X1,R,50,.6\nS2,X2,R,50,.4\nS3,Y1,NR,50,.2\nS4,Y2,NR,50,.1\n")])
                    click("coRead")
                    page.locator("#coRun").wait_for()
                    click("coRun")
                    wait()
                    until("document.querySelector('#coPreview')?.naturalWidth>500")
                    assert page.locator("[data-run]").count()==2
                    print("PASS summary upload, export and report history")
                    tab("Explore")
                    page.locator("#lcanvas").wait_for()
                    until("document.querySelector('#lcanvas').width>300")
                    assert page.evaluate("M.sections.length===3 && M.sections.every(s=>s.n===10991)")
                    assert page.evaluate("M.cols.CD45pECADp.reduce((a,b)=>a+b,0)===510")
                    assert page.evaluate("document.querySelector('#rcanvas').onpointerdown!==null")
                    print("Three independent sections and both charts ready.")
                    page.locator('[data-call=CD45pECADp]').click()
                    assert page.evaluate("M.selected.size===510")
                    click("clearSel")
                    box=page.locator("#lcanvas").bounding_box()
                    page.mouse.move(box["x"]+box["width"]*.37,box["y"]+box["height"]*.35)
                    page.mouse.down()
                    page.mouse.move(box["x"]+box["width"]*.62,box["y"]+box["height"]*.63,steps=12)
                    page.mouse.up()
                    until("M.selected.size>5 && M.selected.size<10991")
                    print("Linked brush selected",page.evaluate("M.selected.size"))
                    click("clearSel")
                    click("advanced")
                    click("a_interaction")
                    page.locator("#targetScope").select_option("all")
                    click("runAdvanced")
                    wait()
                    page.locator("#plotPCA").wait_for()
                    assert page.evaluate("M.advanced.delaunay.length===3 && M.advanced.interaction.length===108")
                    assert page.evaluate("M.advanced.delaunay.every(x=>x.edges===27300)")
                    click("plotPCA")
                    until("document.querySelector('#rx').value==='PCA1'")
                    print("Three independent Delaunay graphs, permutations and pooled PCA verified.")
                    click("lpin")
                    tab("Compare")
                    page.locator(".ma-cmp table").first.wait_for()
                    page.locator('[data-act="patients"]').click()
                    assert page.locator('#ptRun').is_disabled()
                    click("closeDialog")
                    tab("Populations")
                    page.locator("#gateOpen").wait_for()
                    tab("Data")
                    assert page.locator("#workspace tbody tr").count()==3
                    tab("Spatial")
                    click("runSpatial")
                    wait()
                    until("typeof report !== 'undefined' && report.summary?.length===3")
                    assert page.evaluate("M.cols.Region.filter(v=>v===1).length===6121 && Math.max(...M.cols.ClusterID)===17 && M.cols.topics.length===10991")
                    print("Packaged batch spatial test passed.")
                    tab("Figures")
                    with page.expect_download(timeout=140000) as event:
                        click("renderFigure")
                    wait()
                    with zipfile.ZipFile(event.value.path()) as z:
                        assert z.testzip() is None and all(any(f.endswith(ext) for f in z.namelist()) for ext in ('.pdf','.png','.jpg','.csv','.json'))
                    print("Figure download verified.")
                    page.set_viewport_size({"width":1150,"height":800})
                    tab("Explore")
                    page.locator("#rcanvas").wait_for()
                    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
                    # Exercise true multi-file import, in addition to in-memory replication.
                    tab("Data")
                    click("import")
                    buf=(ROOT/"demo"/"Exemplar-001.csv").read_bytes()
                    page.locator("#files").set_input_files([
                        dict(name=f"Copy{i}.csv",mimeType="text/csv",buffer=buf) for i in range(3)])
                    page.locator("#scale").fill("0.65")
                    page.locator("#replace").check()
                    page.on("dialog",lambda dialog:dialog.accept())
                    click("readFiles")
                    wait()
                    until("M.sections.length===3 && M.sections.every(s=>!s.demo && s.n===10991)")
                    assert page.evaluate("new Set(M.sections.map(s=>s.slideName)).size===3")
                    tab("Spatial")
                    click("runSpatial")
                    wait()
                    until("report.summary?.length===3 && report.summary.every(s=>s.status==='done')")
                    click("export")
                    with page.expect_download(timeout=140000) as event:
                        click("exportBatch")
                    wait()
                    with zipfile.ZipFile(event.value.path()) as z:
                        assert z.testzip() is None and "manifest.csv" in z.namelist()
                        assert "spatial/fitted.npz" in z.namelist()
                        for i in range(1,4):
                            table=z.read(f"section-{i:03}.csv").splitlines()
                            assert len(table)==10992 and b"final_topics" in table[0]
                    print("Three independent files reimported, analyzed and exported.")
                    from plot_test import check_plots
                    check_plots(page)
                    tab("Data")
                    click("import")
                    folder=ROOT/"demo"/"immune"
                    page.locator("#files").set_input_files([str(f) for f in sorted(folder.glob("*.csv"))])
                    page.locator("#replace").check()
                    click("readFiles")
                    until("M.sections.length===6 && M.meta.n===20 && !busyDepth")
                    tab("Spatial")
                    click("ifmOpen")
                    page.locator("#ifModel").select_option("both")
                    page.locator("#ifRegions").select_option("column")
                    page.locator("#ifColumn").select_option("Region")
                    click("ifRun")
                    until("document.querySelector('#ifExport')!==null")
                    assert page.evaluate("M.ifm.scores.map(s=>s.score)") == [0,1,2,2,3,4]*2
                    with page.expect_download() as output:
                        click("ifExport")
                    with zipfile.ZipFile(output.value.path()) as z:
                        assert len(z.read("components.csv").splitlines())==49
                        assert "reference.json" in z.namelist()
                    wait()
                    click("ifBubble")
                    tab("Compare")
                    page.locator('[data-act="patients"]').click()
                    click("ptClear")
                    page.locator("#ptMarkers").get_by_label("CD3ep",exact=True).check()
                    page.locator("#ptMarkers").get_by_label("CD8ap",exact=True).check()
                    click("ptRun")
                    until("document.querySelector('#ptForest')!==null")
                    assert page.evaluate("M.patientResults.every(r=>isFinite(r.low)&&isFinite(r.high))")
                    click("ptForest")
                    assert page.evaluate("panels.at(-1).spec.kind==='forest'")
                    print("PASS six synthetic specimens, both IFMs, score export and patient CI plots")
                    tab("Report")
                    click("coNew")
                    from batch_ui_test import check_batch
                    check_batch(page)
                    from cell_path_ui_test import check_cell_path
                    check_cell_path(page)
                    from studio_ui_test import check_studio
                    check_studio(page)
                    assert not errors,errors
                    print("PASS desktop UI")
                except Exception:
                    print("Launcher exit code:", proc.poll(), "Browser errors:", errors)
                    print("Visible:",page.locator("body").inner_text()[:3000])
                    raise
                finally:
                    browser.close()
        finally:
            if url:
                try:
                    req=urllib.request.Request(url+"api",data=b'{"action":"quit"}',
                                               headers={"Content-Type":"application/json"})
                    urllib.request.urlopen(req,timeout=5).close()
                except Exception: pass
            try:proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                if os.name=="nt":subprocess.run(["taskkill","/F","/T","/PID",str(proc.pid)])
                else:proc.kill()
                proc.wait()

if __name__=="__main__":
    options=argparse.ArgumentParser()
    options.add_argument("--exe")
    executable = options.parse_args().exe
    run(executable)
    if not os.environ.get("MOSAIC_TUTORIAL_ZIP"):
        from publication_ui_test import exercise
        run(executable, exercise)
