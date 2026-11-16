"""Run with the local Playwright environment: .venv/bin/python test_form_apply.py."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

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

        board = Path(temp) / "board.html"
        for source, label in (("arbeitnow", "Apply Now"), ("remotive", "Apply for this position")):
            board.write_text(f'<html><body><a href="{(HERE / "fixtures/application.html").as_uri()}">{label}</a></body></html>')
            routed = resolve_form({**job, "source": source, "url": board.as_uri()}, page)
            assert routed["state"] == "ready" and routed["url"].startswith("file:"), (source, routed)
        with patch("form_apply.jobtech_apply_url", return_value=(HERE / "fixtures/application.html").as_uri()):
            routed = resolve_form({**job, "source": "jobtech", "url": "https://arbetsformedlingen.se/platsbanken/annonser/123"}, page)
            assert routed["state"] == "ready", routed
        board.write_text('<html><body><button id="jv-open-apply-auth">Apply Now</button></body></html>')
        gated = resolve_form({**job, "source": "jobicy", "url": board.as_uri()}, page)
        assert gated["state"] == "needs_review" and "registration" in gated["reason"].lower(), gated
        form = resolve_form({**job, "url": (HERE / "fixtures/application.html").as_uri()}, page)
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
        assert form["state"] == "needs_review" and "login" in form["reason"].lower()
        form = resolve_form({**job, "source": "jsearch/linkedin", "url": "https://linkedin.com/jobs/view/1"}, page)
        assert form["state"] == "needs_review" and "login" in form["reason"].lower()
        board.write_text(f'<html><body><a href="{(HERE / "fixtures/application.html").as_uri()}">Apply</a></body></html>')
        with patch("form_apply.has_linkedin_session", return_value=True):
            form = resolve_form({**job, "source": "linkedin", "url": board.as_uri()}, page)
        assert form["state"] == "ready", form
        board.write_text('<html><body><button>Easy Apply</button></body></html>')
        with patch("form_apply.has_linkedin_session", return_value=True):
            form = resolve_form({**job, "source": "linkedin", "url": board.as_uri()}, page)
        assert form["state"] == "needs_review" and "Easy Apply" in form["reason"], form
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
        questions = resolve_form({**job, "url": (HERE / "fixtures/application_questions.html").as_uri()}, page)
        assert questions["state"] == "ready" and "Do you require visa sponsorship?" not in questions["text"]
        premature = resolve_form({**job, "url": (HERE / "fixtures/application_premature_success.html").as_uri()}, page)
        assert premature["state"] == "ready"
        result = submit_form(premature, applicant, {}, page, dry_run=False)
        assert result["state"] == "needs_review"

        multiple = resolve_form({**job, "url": (HERE / "fixtures/multiple_forms.html").as_uri()}, page)
        result = submit_form(multiple, applicant, {}, page, dry_run=False)
        assert result["state"] == "applied" and page.evaluate("window.applicationSubmitted") is True, result
        assert page.evaluate("window.newsletterSubmitted") is False

        ashby = resolve_form({**job, "source": "ashby", "url": (HERE / "fixtures/ashby.html").as_uri()}, page)
        assert ashby["state"] == "ready" and "relocation assistance" in ashby["text"]
        result = submit_form(ashby, applicant, {}, page, dry_run=False)
        assert result["state"] == "applied", result

        for question, expected in (
            ("Are you authorized to work in Germany?", "No"),
            ("Do you require visa sponsorship?", "Yes"),
            ("Will you require work authorization sponsorship?", "Yes"),
            ("Can you work without visa sponsorship?", "No"),
        ):
            page.set_content("<form><label>" + question +
                             "<select required><option value=''>Choose</option><option>Yes</option><option>No</option></select></label>"
                             "<label>Resume <input type='file' required></label><button type='submit'>Submit application</button></form>")
            form = {"state": "ready", "container": page.locator("form"), "url": page.url}
            result = submit_form(form, applicant, {}, page, dry_run=True)
            assert result["state"] == "ready" and page.locator("select").input_value() == expected, (question, result)
        page.set_content("<form><label>Do you currently hold a valid work visa?"
                         "<select required><option>Yes</option><option>No</option></select></label>"
                         "<label>Resume <input type='file' required></label><button type='submit'>Submit application</button></form>")
        result = submit_form({"state": "ready", "container": page.locator("form"), "url": page.url},
                             applicant, {}, page, dry_run=True)
        assert result["state"] == "needs_review" and "visa" in result["reason"].lower()
        browser.close()
print("ok browser forms")
