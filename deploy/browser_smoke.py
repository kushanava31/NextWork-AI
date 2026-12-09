"""No network or credentials are required for this browser isolation smoke check."""

from playwright.sync_api import sync_playwright

with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    with browser.new_context(service_workers="block") as context:
        context.route("**/*", lambda route: route.abort())
        page = context.new_page()
        page.set_content('<label>Applicant<input name="applicant"></label>')
        field = page.get_by_label("Applicant")
        field.fill("Synthetic applicant")
        assert field.input_value() == "Synthetic applicant"
    browser.close()
