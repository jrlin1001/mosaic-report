"""Poll from the test runner so application pages can keep their strict CSP."""
from time import monotonic


def wait_for_ui(page, expression, *, arg=None, timeout=90000):
    deadline = monotonic() + timeout / 1000
    while not page.evaluate(expression, arg):
        if monotonic() >= deadline:
            raise AssertionError(f"Timed out waiting for {expression} with {arg!r}")
        page.wait_for_timeout(120)


def wait_for_element(page, selector):
    page.locator(selector + ", #problem:visible, #coError:visible").first.wait_for(
        state="attached", timeout=90000)
    errors = page.locator("#problem:visible, #coError:visible")
    if errors.count():
        raise AssertionError(errors.first.inner_text())
