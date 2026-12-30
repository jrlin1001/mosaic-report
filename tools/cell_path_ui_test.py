"""Exercise the raw import, gated patient trace and guided example in the packaged UI."""
from ui_checks import wait_for_element
import csv
import io


def check_cell_path(page):
    def click(key):
        page.locator("#"+key).click()

    def until(selector):
        wait_for_element(page,selector)

    click("coNew")
    with page.expect_download() as file:
        click("coExampleCSV")
    csv_bytes = file.value.path().read_bytes()
    click("coData")
    page.locator("#mdFiles").set_input_files(dict(name="Study.csv",mimeType="text/csv",
        buffer=csv_bytes.replace(b"patient_id",b"LocalKey")))
    until("#mdScan")
    page.select_option("#mdMap_patient","LocalKey")
    click("mdScan")
    until("#mdImport")
    assert page.locator(".md-row").count()==9
    assert page.locator("#mdPatient0").input_value()==page.locator("#mdPatient1").input_value()=="P01"
    page.locator("#mdReplace").check()
    click("mdImport")
    until("#coContinue")
    assert page.locator("#prepQC").is_checked()
    assert "8 patients" in page.locator(".cell-path").inner_text()
    cutoff=page.locator('[data-marker="CD8a"]')
    assert cutoff.input_value()==""
    assert all(field.input_value()=="" for field in page.locator(".prep-cut input").all())
    assert "cutoff of 500" not in page.locator("#coBody").inner_text()
    click("prepNone")
    cutoff.fill("500")
    click("coContinue")
    until("#coRun")
    assert page.locator("#coMarkers").input_value()=="CD8ap"
    click("coRevisit")
    assert cutoff.input_value()=="500"
    click("prepNext")
    click("coRun")
    until("#coPreview")
    page.locator(".co-trace summary").click()
    until("#traceChoice")
    assert page.locator(".co-trace tbody tr").count()==8
    trace=page.locator(".co-trace").inner_text()
    assert all(v in trace for v in ["18.315%","27.523%","21.33%","32 / 244","91 / 308"])
    with page.expect_download() as file:
        page.locator('[data-csv="results.csv"]').click()
    records=list(csv.DictReader(io.StringIO(file.value.path().read_bytes().decode("utf-8-sig"))))
    assert len(records)==3 and abs(float(records[0]["effect"])+9.207742)<.00001
    click("coNew")
    click("coWalk")
    until("#coContinue")
    assert cutoff.input_value()=="500"
    assert "cutoff of 500" in page.locator("#coBody").inner_text()
    assert {field.get_attribute("data-marker"): field.input_value()
            for field in page.locator(".prep-cut input").all()} == {
        name: "500" for name in ("CD3e", "CD8a", "CD4", "PD_L1", "SMA", "CD45")}
    click("coContinue")
    assert len(page.locator("#coVocabulary").input_value().split(","))==6
    click("coRun")
    until("#coPreview")
    assert "Simulated cohort" in page.locator("#coBody").inner_text()
    print("PASS combined raw CSV, column mapping, 9 slides, 8 patients, QC, cutoffs, patient trace and example")
