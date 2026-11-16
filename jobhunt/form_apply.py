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


def jobtech_apply_url(posting_url: str):
    """Use the employer application URL supplied by Sweden's JobTech API."""
    match = re.search(r"/platsbanken/annonser/(\d+)", posting_url)
    if not match:
        return None
    import jobs
    ad = jobs.fetch_json(f"https://jobsearch.api.jobtechdev.se/ad/{match.group(1)}", retries=0, timeout=15)
    target = (ad.get("application_details") or {}).get("url")
    return target if target and urlsplit(target).scheme == "https" else None


def _board_apply_url(page, source: str):
    label = "Apply Now" if source == "arbeitnow" else "Apply for this position"
    links = page.locator("a[href]").evaluate_all(
        "els => els.map(e => ({text:(e.textContent || '').trim(), raw:e.getAttribute('href'), url:e.href}))")
    matches = {link["url"] for link in links if link["text"].lower() == label.lower() and link["raw"]
               and urlsplit(link["url"]).scheme in {"https", "file"}}
    return next(iter(matches)) if len(matches) == 1 else None


def has_linkedin_session(page) -> bool:
    return any(cookie["name"] == "li_at" for cookie in page.context.cookies("https://www.linkedin.com"))


def linkedin_apply_url(job: dict, page):
    posting_url = job.get("url", "")
    if not has_linkedin_session(page):
        return {"state": "needs_review", "reason": "LinkedIn login required to identify Apply button", "url": posting_url}
    page.goto(posting_url, wait_until="domcontentloaded", timeout=20000)
    if re.search(r"/login|/checkpoint", page.url, re.I):
        return {"state": "needs_review", "reason": "LinkedIn login required to identify Apply button", "url": posting_url}
    easy = page.get_by_role("button", name=re.compile(r"^Easy Apply$", re.I))
    if easy.count() or page.get_by_role("link", name=re.compile(r"^Easy Apply$", re.I)).count():
        return {"state": "needs_review", "reason": "LinkedIn Easy Apply: submit manually", "url": posting_url}
    links = page.locator("a[href]").evaluate_all(
        "els => els.map(e => ({text:(e.textContent || '').trim(), href:e.href}))")
    external = {link["href"] for link in links if re.fullmatch(r"Apply(?: now)?", link["text"], re.I)
                and urlsplit(link["href"]).scheme in {"https", "file"}
                and not (urlsplit(link["href"]).hostname or "").endswith("linkedin.com")}
    if len(external) == 1:
        return next(iter(external))
    button = page.get_by_role("button", name=re.compile(r"^Apply(?: now)?$", re.I)).first
    if not button.count():
        return {"state": "needs_review", "reason": "LinkedIn Apply destination unavailable", "url": posting_url}
    if "sign-up-modal" in (button.get_attribute("class") or ""):
        return {"state": "needs_review", "reason": "LinkedIn login required to identify Apply button", "url": posting_url}
    original_pages = set(page.context.pages)
    button.click(timeout=5000)
    page.wait_for_timeout(1500)
    popup = next((p for p in page.context.pages if p not in original_pages), None)
    if popup:
        target = popup.url
        popup.close()
        if urlsplit(target).scheme == "https" and not (urlsplit(target).hostname or "").endswith("linkedin.com"):
            return target
    if urlsplit(page.url).scheme == "https" and not (urlsplit(page.url).hostname or "").endswith("linkedin.com"):
        return page.url
    return {"state": "needs_review", "reason": "LinkedIn Apply destination unavailable", "url": posting_url}


def resolve_form(job: dict, page) -> dict:
    url = job.get("external_apply_url") or job.get("url", "")
    source = job.get("source", "")
    host = (urlsplit(job.get("url", "")).hostname or "").lower()
    if (source.startswith("linkedin") or host == "linkedin.com" or host.endswith(".linkedin.com")) and not job.get("external_apply_url"):
        if job.get("apply_method") == "easy_apply":
            return {"state": "needs_review", "reason": "LinkedIn Easy Apply: submit manually", "url": job.get("url", "")}
        try:
            destination = linkedin_apply_url(job, page)
        except Exception:
            return {"state": "needs_review", "reason": "LinkedIn Apply destination unavailable", "url": job.get("url", "")}
        if isinstance(destination, dict):
            return destination
        url = destination
    try:
        if source == "jobtech" and not job.get("external_apply_url"):
            url = jobtech_apply_url(url)
            if not url:
                return {"state": "needs_review", "reason": "employer application link unavailable", "url": job.get("url", "")}
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        if source == "jobicy" and page.locator("#jv-open-apply-auth").count():
            return {"state": "needs_review", "reason": "registration or login required", "url": page.url}
        if source in {"arbeitnow", "remotive"} and not job.get("external_apply_url"):
            target = _board_apply_url(page, source)
            if not target:
                return {"state": "needs_review", "reason": "employer application link unavailable", "url": page.url}
            page.goto(target, wait_until="domcontentloaded", timeout=30000)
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
