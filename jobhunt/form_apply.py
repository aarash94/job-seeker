"""Conservative browser form filling; an unconfirmed submit is never retried."""

import re
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import TimeoutError as BrowserTimeout


SUCCESS = re.compile(r"\b(?:application submitted|thank you for applying)\b", re.I)


def _posting_text(page) -> str:
    return page.locator("body").evaluate(
        "el => { const copy = el.cloneNode(true); copy.querySelectorAll('form,script,style').forEach(x => x.remove()); "
        "return copy.textContent.replace(/\\s+/g, ' ').trim(); }")


def resolve_form(job: dict, page) -> dict:
    url = job.get("external_apply_url") or job.get("url", "")
    host = (urlsplit(job.get("url", "")).hostname or "").lower()
    if (job.get("source", "").startswith("linkedin") or host == "linkedin.com" or host.endswith(".linkedin.com")) and not job.get("external_apply_url"):
        reason = "LinkedIn Easy Apply: submit manually" if job.get("apply_method") == "easy_apply" else "LinkedIn Apply button type unresolved"
        return {"state": "needs_review", "reason": reason, "url": job.get("url", "")}
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        initial_body = _posting_text(page)
        if not page.locator("form").count():
            apply_name = re.compile(r"^Apply(?: now| for this Job)?$", re.I)
            if job.get("source") == "ashby" and not page.locator("input[type=file]").count():
                page.get_by_role("button", name=apply_name).first.wait_for(timeout=10000)
            apply_link = page.get_by_role("link", name=apply_name).first
            if apply_link.count():
                href = apply_link.get_attribute("href")
                if href:
                    page.goto(urljoin(page.url, href), wait_until="domcontentloaded", timeout=30000)
            if not apply_link.count() or not href:
                apply_button = page.get_by_role("button", name=apply_name).first
                if apply_button.count():
                    apply_button.click(timeout=10000)
        if job.get("source") == "ashby" and not page.locator("form").count():
            page.locator("input[type=file]").first.wait_for(timeout=12000)
        body = page.locator("body").inner_text(timeout=10000)
    except Exception:
        return {"state": "needs_review", "reason": "employer form could not be opened", "url": url}
    if re.search(r"(?:job is no longer available|position has been filled|applications are closed)", body, re.I):
        return {"state": "skipped", "reason": "job is closed", "url": page.url}
    if page.locator("input[type=password]").count() or re.search(r"\bcreate an account\b", body, re.I):
        return {"state": "needs_review", "reason": "registration or login required", "url": page.url}
    if page.locator(".g-recaptcha, iframe[src*='recaptcha'], iframe[src*='hcaptcha']").count():
        return {"state": "needs_review", "reason": "CAPTCHA requires manual action", "url": page.url}
    forms = page.locator("form")
    if forms.count():
        candidates = [forms.nth(index) for index in range(forms.count()) if forms.nth(index).locator("input[type=file]").count()]
        if len(candidates) != 1:
            return {"state": "needs_review", "reason": "one application form could not be identified", "url": page.url}
        container = candidates[0]
    elif job.get("source") == "ashby" and page.locator("input[type=file]").count() and page.get_by_role("button", name=re.compile(r"^Submit Application$", re.I)).count():
        container = page.locator("body")
    else:
        return {"state": "needs_review", "reason": "unsupported employer application page", "url": page.url}
    form_text = container.inner_text().lower()
    if not re.search(r"\b(?:apply|application|resume|curriculum vitae)\b", form_text):
        return {"state": "needs_review", "reason": "job application form not identified", "url": page.url}
    return {"state": "ready", "url": page.url, "text": initial_body, "container": container}


def _label(locator) -> str:
    return locator.evaluate("el => (Array.from(el.labels || []).map(x => x.innerText).join(' ') || "
                            "el.getAttribute('aria-label') || el.getAttribute('placeholder') || "
                            "el.getAttribute('name') || '').trim()")


def _select_yes_no(locator, answer: str) -> bool:
    options = locator.locator("option").evaluate_all("els => els.map(x => ({value:x.value,text:x.textContent.trim()}))")
    for option in options:
        if option["text"].lower() == answer.lower():
            locator.select_option(value=option["value"])
            return True
    return False


def _authorization_answer(label: str):
    text = label.lower()
    if not re.search(r"\b(?:visa|sponsor(?:ship)?|authori[sz](?:ed|ation)|right to work)\b", text):
        return None
    if re.search(r"\b(?:currently hold|already have|valid work visa|existing visa)\b", text):
        return "review"
    if "sponsor" in text:
        if re.search(r"\b(?:without|not\s+(?:need|require))\b", text):
            return "No"
        if re.search(r"\b(?:need|require|requiring)\b", text):
            return "Yes"
        return "review"
    if re.search(r"\b(?:authorized to work|right to work)\b", text):
        return "No"
    return "review"


def _fill(page, applicant: dict, answers: dict, container) -> str:
    fields = container.locator("input, textarea, select")
    name_parts = applicant["name"].split()
    uploaded = False
    file_count = container.locator("input[type=file]").count()
    for index in range(fields.count()):
        field = fields.nth(index)
        if not field.is_visible() or field.is_disabled():
            continue
        tag = field.evaluate("el => el.tagName.toLowerCase()")
        kind = (field.get_attribute("type") or "text").lower()
        if kind in ("hidden", "submit", "button", "reset"):
            continue
        label = _label(field)
        lower = label.lower()
        authorization_answer = _authorization_answer(label)
        required = (field.get_attribute("required") is not None or field.get_attribute("aria-required") == "true"
                    or label.endswith("*"))
        if kind == "password":
            return "registration or login required"
        if kind == "file" and (any(word in lower for word in ("resume", "cv", "curriculum"))
                               or ("attach" in lower and file_count == 1)):
            field.set_input_files(str(Path(applicant["cv_path"])))
            uploaded = True
        elif kind == "email" or "email" in lower:
            field.fill(applicant["email"])
        elif kind == "tel" or "phone" in lower or "mobile" in lower:
            field.fill(applicant["phone"])
        elif "first name" in lower:
            field.fill(name_parts[0])
        elif "last name" in lower:
            field.fill(" ".join(name_parts[1:]))
        elif "full name" in lower or lower == "name":
            field.fill(applicant["name"])
        elif authorization_answer:
            if authorization_answer == "review" or tag != "select" or not _select_yes_no(field, authorization_answer):
                return "cannot safely answer visa or work authorization field: " + label
        elif "country" in lower and tag == "select":
            if not _select_yes_no(field, "Iran"):
                return "Iran is unavailable in applicant country field"
        elif "country" in lower and field.get_attribute("role") == "combobox":
            field.fill("Iran")
            option = page.get_by_role("option", name="Iran", exact=True)
            if not option.count():
                return "Iran is unavailable in applicant country field"
            option.first.click(timeout=5000)
        elif "linkedin" in lower and applicant.get("links", {}).get("linkedin"):
            field.fill(applicant["links"]["linkedin"])
        elif "github" in lower and applicant.get("links", {}).get("github"):
            field.fill(applicant["links"]["github"])
        elif label in answers and isinstance(answers[label], str) and answers[label].strip():
            field.fill(answers[label])
        elif required:
            return "unknown required field: " + (label or kind)
    if not uploaded:
        return "CV upload field was not found"
    return ""


def submit_form(form: dict, applicant: dict, answers: dict, page, dry_run: bool) -> dict:
    if form.get("state") != "ready":
        return form
    if SUCCESS.search(page.locator("body").inner_text()):
        return {"state": "needs_review", "reason": "confirmation text was already present before submission", "url": page.url}
    if page.locator(".g-recaptcha, iframe[src*='recaptcha'], iframe[src*='hcaptcha']").count() or "captcha" in page.locator("body").inner_text().lower():
        return {"state": "needs_review", "reason": "CAPTCHA requires manual action", "url": page.url}
    if page.locator("input[type=password]").count() or re.search(r"\bcreate an account\b", page.locator("body").inner_text(), re.I):
        return {"state": "needs_review", "reason": "registration or login required", "url": page.url}
    try:
        problem = _fill(page, applicant, answers, form["container"])
    except Exception:
        return {"state": "needs_review", "reason": "form fields could not be filled safely", "url": page.url}
    if problem:
        return {"state": "needs_review", "reason": problem, "url": page.url}
    if dry_run:
        return {"state": "ready", "reason": "form filled; submit was not clicked", "url": page.url}
    if form["container"].evaluate("el => el.tagName.toLowerCase()") == "body":
        submit = page.get_by_role("button", name=re.compile(r"^Submit Application$", re.I)).first
    else:
        submit = form["container"].locator("button[type=submit], input[type=submit], button:not([type])").first
    if not submit.count():
        return {"state": "needs_review", "reason": "submit control not recognized", "url": page.url}
    try:
        submit.click(timeout=15000)
    except Exception:
        return {"state": "uncertain", "reason": "submit click failed or timed out", "url": page.url}
    try:
        page.wait_for_function("() => /application submitted|thank you for applying/i.test(document.body.innerText)", timeout=3000)
        return {"state": "applied", "reason": "confirmation shown", "url": page.url,
                "evidence": SUCCESS.search(page.locator("body").inner_text()).group(0)}
    except BrowserTimeout:
        return {"state": "uncertain", "reason": "submit clicked but no confirmation was visible", "url": page.url}
