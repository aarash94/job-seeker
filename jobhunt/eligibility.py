"""Conservative rules that must pass before any application is submitted."""

import re
from typing import Optional


IRAN_SOURCES = {"jobinja", "jobvision", "quera", "ponisha", "parscoders"}
EXCLUDED_TITLES = (
    r"\b(?:lead|staff|dev\s*ops)\b",
    r"\bsite reliability (?:engineer|engineering)\b",
    r"\bresearch\s+scientist\b",
    r"\banalytics\s+engineer(?:ing)?\b",
)
IRAN_LOCATION = re.compile(r"\b(?:iran|tehran|isfahan|shiraz|mashhad|tabriz|karaj)\b|ایران|تهران", re.I)
EXPERIENCE = re.compile(
    r"\b(?:at\s+least|minimum(?:\s+of)?|min\.?\s*)?\s*(\d+)\s*(?:\+|(?:to|[-–])\s*\d+)?\s*years?\b",
    re.I,
)
NUMBER_WORDS = {"six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def hard_exclusion(job: dict, full_text: str = "") -> Optional[str]:
    title = job.get("title", "")
    location = job.get("location", "")
    source = job.get("source", "").split("/")[0]
    if source in IRAN_SOURCES or IRAN_LOCATION.search(location):
        return "Iran position"
    if any(re.search(pattern, title, re.I) for pattern in EXCLUDED_TITLES):
        return "excluded job title"
    text = full_text or job.get("descr", "") or ""
    for match in EXPERIENCE.finditer(text):
        if int(match.group(1)) > 5:
            return "requires more than five years of experience"
    if re.search(r"\b(?:more than|over)\s+(?:5|five)\s+years?\b", text, re.I):
        return "requires more than five years of experience"
    if any(re.search(r"\b" + word + r"\s+years?\b", text, re.I) for word in NUMBER_WORDS):
        return "requires more than five years of experience"
    if re.search(r"\b(?:must|need to)\s+(?:already\s+)?(?:be\s+)?(?:legally\s+)?authorized\s+to\s+work\b", text, re.I):
        return "requires existing work authorization"
    return None


def location_path(job: dict, full_text: str) -> Optional[str]:
    """Return a plausible path; the actual form must still confirm Iran or sponsorship."""
    if hard_exclusion(job, full_text):
        return None
    text = (job.get("location", "") + " " + full_text).lower()
    if re.search(r"\b(?:except|excluding|exclude|not available in)\s+(?:(?:residents|applicants)\s+(?:of|from)\s+)?iran\b", text):
        return None
    if re.search(r"\b(?:us|usa|eu|europe|uk|canada)\s+only\b", text):
        return None
    if re.search(r"\bmust\s+(?:be\s+located|reside|live|work)\s+in\s+(?:the\s+)?(?:us|usa|eu|europe|uk|canada)\b", text):
        return None
    remote = bool(job.get("remote")) or "remote" in text
    worldwide = re.search(r"\b(?:worldwide|anywhere in the world|globally)\b", text)
    if remote and worldwide:
        return "remote_iran"
    if re.search(r"\b(?:no|without)\s+(?:visa\s+)?sponsorship\b|\bvisa sponsorship\s+(?:is\s+)?(?:unavailable|not\s+(?:available|offered|provided))\b|\bdo\s+not\s+sponsor\b", text):
        return None
    if re.search(r"\bno\s+relocation\s+(?:assistance|support|package)\b|\brelocation\s+(?:assistance|support|package)\s+(?:is\s+)?(?:unavailable|not\s+(?:available|offered|provided))\b", text):
        return None
    visa = re.search(r"\b(?:visa sponsorship|sponsor(?:ing|ship)?\s+(?:work\s+)?visas?|work permit sponsorship)\b", text)
    relocation = re.search(r"\brelocation\s+(?:assistance|support|package|benefits?)\b", text)
    return "relocation" if visa and relocation else None
