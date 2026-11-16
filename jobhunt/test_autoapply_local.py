"""Run with .venv/bin/python test_autoapply_local.py."""

from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright
from pypdf import PdfWriter
from autoapply import process_one


HERE = Path(__file__).parent
job = {"source": "greenhouse", "title": "Python Backend Engineer", "company": "Acme",
       "location": "Berlin, Germany", "remote": False,
       "posted": "2026-11-15", "url": (HERE / "fixtures/application.html").as_uri()}
cv = "Built Django APIs with PostgreSQL for production Odoo systems."
assessment = {"eligible": True, "must_have_evidence": [
    {"requirement": "Django", "cv_quote": "Django APIs"}],
    "missing_requirements": [], "short_answers": {}, "reason": "Relevant Python backend work."}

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
        result = process_one(job, applicant, cv, page, lambda system, user: assessment, dry_run=True)
        assert result["state"] == "ready"
        form_without_policy = Path(temp) / "no_policy.html"
        form_without_policy.write_text((HERE / "fixtures/application.html").read_text().replace(
            "We offer visa sponsorship and relocation assistance for this role.", "Employer application form."))
        with_policy_listing = {**job, "url": form_without_policy.as_uri(),
                               "descr": "We offer visa sponsorship and relocation assistance for this role. Must have Django."}
        result = process_one(with_policy_listing, applicant, cv, page, lambda system, user: assessment, dry_run=True)
        assert result["state"] == "ready", result
        result = process_one(job, applicant, cv, page, lambda system, user: assessment, dry_run=False,
                             reserve=lambda url: True)
        assert result["state"] == "applied", result
        result = process_one(job, applicant, cv, page, lambda system, user: assessment, dry_run=False)
        assert result["state"] == "needs_review" and "identity" in result["reason"]
        result = process_one({**job, "source": "linkedin", "url": "https://linkedin.com/jobs/view/1"},
                             applicant, cv, page, lambda system, user: assessment, dry_run=False)
        assert result["state"] == "needs_review" and "login" in result["reason"].lower()
        result = process_one({**job, "title": "Staff Python Engineer"}, applicant, cv, page,
                             lambda system, user: assessment, dry_run=False)
        assert result["state"] == "skipped"
        browser.close()
print("ok local processing")
