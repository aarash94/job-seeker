"""Run with the local Playwright environment: .venv/bin/python test_form_apply.py."""

from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright
from pypdf import PdfWriter
from form_apply import resolve_form, submit_form


HERE = Path(__file__).parent
job = {"source": "greenhouse", "title": "Python Backend Engineer", "company": "Acme",
       "location": "Berlin, Germany", "remote": False}

with TemporaryDirectory() as temp:
    pdf = Path(temp) / "resume.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    with pdf.open("wb") as handle:
        writer.write(handle)
    applicant = {"name": "Jane Doe", "email": "jane@example.org", "phone": "+11111111111",
                 "cv_path": str(pdf), "work_authorized_abroad": False, "needs_sponsorship": True, "links": {}}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        form = resolve_form({**job, "url": (HERE / "fixtures/application.html").as_uri()}, page)
        assert form["state"] == "ready" and form["url"].startswith("file:")
        result = submit_form(form, applicant, {}, page, dry_run=True)
        assert result["state"] == "ready" and "Application submitted" not in page.locator("body").inner_text()
        assert page.locator("select[name=authorized]").input_value() == "No"
        assert page.locator("select[name=sponsorship]").input_value() == "Yes"
        result = submit_form(form, applicant, {}, page, dry_run=False)
        assert result["state"] == "applied" and "resume.pdf" in page.locator("body").inner_text()

        form = resolve_form({**job, "url": (HERE / "fixtures/application_unknown.html").as_uri()}, page)
        result = submit_form(form, applicant, {}, page, dry_run=False)
        assert result["state"] == "needs_review" and "Salary expectation" in result["reason"]

        form = resolve_form({**job, "url": (HERE / "fixtures/application_stalled.html").as_uri()}, page)
        result = submit_form(form, applicant, {}, page, dry_run=False)
        assert result["state"] == "uncertain"

        form = resolve_form({**job, "url": (HERE / "fixtures/application_combo.html").as_uri()}, page)
        result = submit_form(form, applicant, {}, page, dry_run=True)
        assert result["state"] == "ready", result
        assert page.get_by_role("combobox", name="Country*").input_value() == "Iran"
        assert page.locator("input[type=file]").evaluate("e=>e.files.length") == 1

        form = resolve_form({**job, "source": "linkedin", "apply_method": "easy_apply", "url": "https://linkedin.com/jobs/view/1"}, page)
        assert form["state"] == "needs_review" and "Easy Apply" in form["reason"]
        form = resolve_form({**job, "source": "linkedin", "url": "https://linkedin.com/jobs/view/1"}, page)
        assert form["state"] == "needs_review" and "unresolved" in form["reason"]
        form = resolve_form({**job, "source": "jsearch/linkedin", "url": "https://linkedin.com/jobs/view/1"}, page)
        assert form["state"] == "needs_review" and "unresolved" in form["reason"]
        form = resolve_form({**job, "source": "linkedin", "url": "https://linkedin.com/jobs/view/1",
                             "external_apply_url": (HERE / "fixtures/application.html").as_uri()}, page)
        assert form["state"] == "ready" and form["url"].startswith("file:")

        registration = resolve_form({**job, "url": (HERE / "fixtures/application.html").as_uri()}, page)
        page.set_content("<h1>Create an account</h1><input type='password' required>")
        result = submit_form(registration, applicant, {}, page, dry_run=False)
        assert result["state"] == "needs_review" and "registration" in result["reason"].lower()
        page.set_content("<div class='g-recaptcha'></div>")
        result = submit_form(registration, applicant, {}, page, dry_run=False)
        assert result["state"] == "needs_review" and "CAPTCHA" in result["reason"]

        newsletter = resolve_form({**job, "url": (HERE / "fixtures/newsletter.html").as_uri()}, page)
        assert newsletter["state"] == "needs_review"
        registration = resolve_form({**job, "url": (HERE / "fixtures/registration.html").as_uri()}, page)
        assert registration["state"] == "needs_review" and "registration" in registration["reason"]
        premature = resolve_form({**job, "url": (HERE / "fixtures/application_premature_success.html").as_uri()}, page)
        assert premature["state"] == "ready"
        result = submit_form(premature, applicant, {}, page, dry_run=False)
        assert result["state"] == "needs_review"

        ashby = resolve_form({**job, "source": "ashby", "url": (HERE / "fixtures/ashby.html").as_uri()}, page)
        assert ashby["state"] == "ready" and "relocation assistance" in ashby["text"]
        result = submit_form(ashby, applicant, {}, page, dry_run=False)
        assert result["state"] == "applied", result
        browser.close()
print("ok browser forms")
