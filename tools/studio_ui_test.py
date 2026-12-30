"""Exercise all v2 report modes and report editing on the packaged Exemplar-001."""
from ui_checks import wait_for_element, wait_for_ui
import csv
import io
import json
import os
from pathlib import Path
import zipfile


def check_studio(page):
    def click(key):
        page.locator('#'+key).click()

    def wait_for(selector):
        wait_for_element(page,selector)

    def shot(name):
        if os.environ.get("MOSAIC_SCREENSHOTS"):
            path=Path(os.environ["MOSAIC_SCREENSHOTS"])
            path.mkdir(exist_ok=True,parents=True)
            page.screenshot(path=path/(name+".png"))

    def preview():
        wait_for('#coPreview')
        wait_for_ui(page, "document.querySelector('#coPreview')?.naturalWidth>500")
        with page.expect_download() as download:
            click('coPDF')
        assert download.value.path().read_bytes().startswith(b"%PDF-")

    def table_zip():
        with page.expect_download() as download:
            click('coDataZip')
        return zipfile.ZipFile(download.value.path())

    def table(z,name):
        return list(csv.DictReader(io.StringIO(z.read(name+'.csv').decode('utf-8-sig'))))

    page.locator('#tabs [data-tab="Data"]').click()
    click("demo")
    page.locator("#copies").fill('3')
    click("loadDemo")
    wait_for_ui(page, "M.sections.length===3 && M.sections.every(s=>s.demo) && !busyDepth")
    page.reload()
    wait_for("#coUse")
    shot('start')
    from analysis_ui_test import check_additions
    check_additions(page)
    click('mode-slide')
    click('coUse')
    wait_for('#profileRun')
    click('profileRun')
    preview()
    with table_zip() as z:
        recipe=json.loads(z.read("recipe.json"))
        assert recipe["kind"]=="slide" and recipe["saved_analyses"]==3
        assert int(table(z,'region_counts')[0]['cells'])==10991
        count=next(r for r in table(z,'measurements') if r['marker']=='CD45p')
        assert count['positive']=='2198'
        assert len([p for p in z.namelist() if p.endswith('_settings.json')])==3
    click('outlineEdit')
    wait_for('#caption0')
    page.locator('#caption0').fill('Review of one technical field')
    page.locator('#show2').uncheck()
    page.locator('[data-i="3"][data-move="-1"]').click()
    assert page.locator('#coPDF').is_disabled()
    shot('editor')
    click('outlineUpdate')
    wait_for_ui(page, "document.querySelectorAll('[data-run]').length===2 && !busyDepth",timeout=90000)
    preview()
    with table_zip() as z:
        layout=json.loads(z.read("recipe.json"))["layout"]
        assert layout[0]["key"] == "findings" and layout[0]["caption"]=="Review of one technical field"
        assert not layout[3]['visible'] and layout[3]['key']=='markers'
    print('PASS single slide, analysis attachments, PDF, outline order, captions and exclusion')
    click('outlineAdd')
    click('goExplore')
    click('rReport')
    wait_for_ui(page, "window.reportAdditions.length === 4 && !busyDepth")
    page.locator('#tabs [data-tab="Report"]').click()
    assert page.locator("#coPDF").is_disabled()
    assert page.locator("[data-csv]").first.is_disabled()
    click('outlineUpdate')
    wait_for_ui(page, "document.querySelectorAll('[data-run]').length===3 && !busyDepth")
    preview()
    with table_zip() as z:
        recipe=json.loads(z.read("recipe.json"))
        assert recipe["saved_analyses"]==4
        assert recipe["layout"][0]["caption"]=="Review of one technical field"
        assert not recipe["layout"][3]["visible"]
    print('PASS add an embedding to an existing preview and keep the edited outline')
    click('coNew')
    click('mode-roi')
    click('coUse')
    wait_for('#roiChoices')
    assert page.locator('#roiChoices input:checked').count()==4
    shot('regions')
    click('profileRun')
    preview()
    with table_zip() as z:
        counts=table(z,'region_counts')
        assert [int(r['cells']) for r in counts]==[406,221,451,513,1492,9499,10991]
        assert counts[0]['overlap_cells']=='99'
        contrasts=table(z,'roi_contrasts')
        cd=next(r for r in contrasts if r['marker']=='CD45p')
        assert abs(float(cd['difference'])-(306/406-7/221)*100)<1e-6
    shot('roi-preview')
    print('PASS four Exemplar ROIs, 99 overlapping cells, union 1492 and CD45 contrast')
    click("coNew")
    click("mode-cohort")
    click("coUse")
    wait_for("#coContinue")
    click("coContinue")
    wait_for("#coRun")
    assert page.locator("#coMode").input_value()=="descriptive"
    click("coRun")
    preview()
    with table_zip() as z:
        counts=table(z,"cohort_counts")
        assert len(counts)==1 and counts[0]["patients"]=="1" and counts[0]["cells"]=="32973"
        assert all(not r["p"] and not r["q"] for r in table(z,"results"))
    print("PASS Exemplar cohort, three copies, 32973 cells, one patient and descriptive results")
    response=page.request.get(page.url.rstrip('/')+'/tutorial')
    assert response.ok and 'Add to report' in response.text()
    guide=page.context.new_page()
    guide.goto(response.url)
    assert guide.locator("h1").inner_text()=="From single cells to a report"
    for width in (1366,390):
        guide.set_viewport_size({"width":width,"height":900})
        assert guide.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        if os.environ.get("MOSAIC_SCREENSHOTS"):
            guide.screenshot(path=Path(os.environ["MOSAIC_SCREENSHOTS"])/f"tutorial-{width}.png")
    guide.close()
    print("PASS offline tutorial, desktop and mobile")
