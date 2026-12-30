"""Add real Exemplar-001 results to the slide draft from separate workspaces."""
from ui_checks import wait_for_ui


def check_additions(page):
    def tab(name):
        page.locator(f'#tabs [data-tab="{name}"]').click()

    def include(key, expected):
        button = page.locator("#"+key)
        assert button.inner_text()=="Add to report"
        button.click()
        wait_for_ui(page, "n => window.reportAdditions.length === n", arg=expected, timeout=90000)
        page.locator("#progress").wait_for(state="hidden")
        assert page.locator('#tabs [data-tab="Report"]').get_attribute("data-count")==str(expected)

    wait_for_ui(page, "window.M?.sections.length === 3 && M.sections.every(s=>s.demo && s.n===10991)")
    assert page.evaluate("window.reportAdditions.length")==0
    tab("Explore")
    assert page.locator("#lmarker").input_value()=="CD45p"
    include("lReport",1)
    assert page.locator("#rReport").is_enabled()
    page.locator("#lpin").click()
    tab("Figures")
    assert page.locator("#figureReport").is_enabled()
    tab("Populations")
    include("popReport",2)
    assert page.locator("#labelReport").is_enabled()
    tab("Compare")
    include("cmpReport",3)
    assert page.locator("#groupReport").is_enabled()
    tab("Spatial")
    assert page.locator("#spMapReport").is_enabled()
    tab("Report")
    assert page.evaluate("window.reportAdditions.length")==3
    print("PASS Exemplar Add to report from Explore, Populations and Compare")
