"""Test direct Mosaic Data imports and coded CSV buttons on the extracted app."""
import csv
import io
import json
import zipfile


def check_batch(page):
    entries = {}
    manifest = ["path,slideName,patient_id,Response,batch"]
    for i in range(4):
        folder = f"Section{i}/"
        manifest.append(f"{folder}Mosaic-Data-cells.csv,S{i},TestPatient{i},{'R' if i<2 else 'NR'},B1")
        entries[folder+"Mosaic-Data-cells.csv"] = (
            'CellID,CD3,CD8,CD3p,X_centroid,Y_centroid\r\n1,4,3,1,0,0\r\n2,1,5,0,1,1\r\n'
            '3,5,1,1,2,2\r\n4,2,0,1,3,3\r\n')
        entries[folder+"gates.json"] = json.dumps(dict(version=1,gates=[
            dict(marker='CD3',threshold=2),dict(marker='CD8',threshold=2),dict(pair=['CD3','CD8'])],
            locks=['CD3'],approved=['CD8']))
        entries[folder+"Mosaic-Data-ROI-membership.csv"] = (
            'CellID,"ROI_TestCore","ROI_TestBorder"\r\n3,0,1\r\n4,0,0\r\n1,1,1\r\n2,1,0')
        entries[folder+"Mosaic-Data-QC.csv"] = (
            'CellID,QC_Area,QC_DNA,QC_Cycle,QC_ROI,QC_Pass,QC_Status,QC_Reason\r\n'
            '2,0,,,,0,Fail,LocalOnly\r\n4,1,,,,1,Pass,\r\n3,1,,,,1,Pass,\r\n1,1,,,,1,Pass,')
    entries['manifest.csv']='\r\n'.join(manifest)
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        for name,values in entries.items():z.writestr(name,values)
    def click(key):page.locator('#'+key).click()
    def until(selector):
        page.wait_for_function("""sel => document.querySelector(sel) ||
            document.querySelector('#problem:not([hidden]), #coError:not([hidden])')""",
            arg=selector,timeout=60000)
        if page.locator('#problem:visible,#coError:visible').count():
            raise AssertionError(page.locator('#problem:visible,#coError:visible').first.inner_text())
    click('coBatch')
    page.locator('#mdFiles').set_input_files([dict(name='example.zip',mimeType='application/zip',buffer=buf.getvalue())])
    until('#mdImport')
    assert page.locator('#mdPatient1').input_value()=='TestPatient1'
    assert page.locator('#mdqc1').input_value().endswith('Section1/Mosaic-Data-QC.csv')
    if not page.locator('#mdReplace').is_checked():
        page.get_by_text("Batch settings",exact=True).click()
        page.locator("#mdReplace").check()
    click("mdImport")
    until('#coRun')
    assert page.locator('#coQC').is_checked()
    assert page.locator('#coROI').input_value()=='Mosaic ROI union'
    assert page.locator('#coA').input_value()=='R'
    assert page.evaluate("M.sections.length===4 && M.cols.QC_Pass[1]===0 && M.cols.CD3pCD8p[0]===1")
    click("coRun")
    until('#coCsvDownloads')
    with page.expect_download() as dl:click('coDataZip')
    with zipfile.ZipFile(dl.value.path()) as z:
        for name in ['gate_summary.csv','roi_summary.csv','batch_qc.csv','results.csv','patients.csv',
                     'measurements.csv','cohort_counts.csv','region_counts.csv','batch_counts.csv']:
            with page.expect_download() as ev:
                page.locator(f'[data-csv="{name}"]').click()
            contents=ev.value.path().read_bytes()
            assert ev.value.suggested_filename==name and contents==z.read(name)
            assert not any(word in contents for word in (b'LocalOnly',b'TestCore',b'TestPatient'))
            rows=list(csv.DictReader(io.StringIO(contents.decode('utf-8-sig'))))
            assert rows
            if name=='roi_summary.csv':
                assert len(rows)==12 and all(r['eligible_members']=='2' for r in rows if r['role']=='union')
            if name=='batch_qc.csv':
                assert len(rows)==4 and all(r['pass']=='3' and r['fail']=='1' for r in rows)
            if name=='gate_summary.csv':
                assert len(rows)==12 and all(r['positive']=='1' for r in rows if r['gate']=='CD3pCD8p')
    print('PASS Mosaic Data batch ZIP, gates, overlapping ROIs, QC and nine standalone CSV downloads')
