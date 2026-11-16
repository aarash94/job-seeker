"""Conservative rules that must pass before any application is submitted."""

import re
from typing import Optional


IRAN_SOURCES = {"jobinja", "jobvision", "quera", "ponisha", "parscoders"}
EXCLUDED_TITLES = (
    r"\b(?:lead|staff|dev\s*ops)\b",
    r"\bsite reliability (?:engineer|engineering)\b",
    r"\bresearch\s+scientist\b",
    r"\banalytics\s+engineer(?:ing)?\b",
    r"\b(?:manager|director|head of|sales|marketing|recruiter|support|consultant|qa|tester|testing|analyst)\b",
    r"\bsolutions?\s+engineer\b",
    r"\bcontent\s+specialist\b",
    r"\b(?:principal|vp|vice president|postdoc(?:toral)?|architect|gtm|go[ -]to[ -]market)\b",
    r"\bworking student\b",
)
IRAN_LOCATION = re.compile(r"\b(?:iran|tehran|isfahan|shiraz|mashhad|tabriz|karaj)\b|ایران|تهران", re.I)
IRAN_REMOTE_LOCATION = re.compile(r"\bremote\b.*\b(?:worldwide|anywhere(?: in the world)?)\b.*\b(?:including|includes)\s+iran\b", re.I)
EXPERIENCE = re.compile(
    r"\b(?:at\s+least|minimum(?:\s+of)?|min\.?\s*)?\s*(\d+)\s*(?:\+|(?:to|[-–])\s*\d+)?\s*years?\b",
    re.I,
)
NUMBER_WORDS = {"six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def hard_exclusion(job: dict, full_text: str = "") -> Optional[str]:
    title = job.get("title", "")
    location = job.get("location", "")
    source = job.get("source", "").split("/")[0]
    if source in IRAN_SOURCES or (IRAN_LOCATION.search(location) and not IRAN_REMOTE_LOCATION.search(location)):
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
    location = job.get("location", "").lower()
    text = location + ". " + full_text.lower()
    if re.search(r"\b(?:except|excluding|exclude|not including|not available in)\s+(?:(?:residents|applicants)\s+(?:of|from)\s+)?iran\b|"
                 r"\biran\s+(?:is\s+)?excluded\b|\b(?:do(?:es)? not|not)\s+accept(?:ing)?\s+(?:applicants|workers|candidates)\s+from\s+iran\b", text):
        return None
    if re.search(r"\b(?:us|usa|eu|europe|uk|canada)\s+only\b", text):
        return None
    if re.search(r"\bmust\s+(?:be\s+located|reside|live|work)\s+in\s+(?:the\s+)?(?:us|usa|eu|europe|uk|canada)\b", text):
        return None
    if re.search(r"\b(?:remote\s+(?:position\s+)?restricted\s+to|only\s+(?:accept|hire)\s+(?:applicants\s+)?(?:in|from))\s+[^.!?\n]+", text):
        return None
    remote = bool(job.get("remote")) or "remote" in text
    worldwide = (re.search(r"\bremote\b[^.!?\n]{0,100}\b(?:worldwide|anywhere in the world|globally)\b|"
                           r"\b(?:worldwide|anywhere in the world|globally)\b[^.!?\n]{0,100}\bremote\b", text)
                 or re.search(r"\bapplicants worldwide\b", text))
    if remote and worldwide:
        return "remote_iran"
    if re.search(r"\b(?:cannot|can't|do not|does not|unable to|not able to)\s+(?:offer|provide|support|sponsor)[^.!?\n]{0,100}\b(?:visa|relocation)\b", text):
        return None
    if re.search(r"\b(?:no|without)\s+(?:visa\s+)?sponsorship\b|\bvisa sponsorship\s+(?:is\s+)?(?:unavailable|not\s+(?:available|offered|provided))\b|\bdo\s+not\s+sponsor\b", text):
        return None
    if re.search(r"\bno\s+relocation\s+(?:assistance|support|package)\b|\brelocation\s+(?:assistance|support|package)\s+(?:is\s+)?(?:unavailable|not\s+(?:available|offered|provided))\b", text):
        return None
    visa = (re.search(r"\b(?:we|employer|company)\s+(?:offer|provide|support)[^.!?\n]{0,100}\bvisa sponsorship\b", text)
            or re.search(r"\bvisa sponsorship\s+(?:is\s+)?(?:available|offered|provided|included)\b", text))
    relocation = (re.search(r"\b(?:we|employer|company)\s+(?:offer|provide|support)[^.!?\n]{0,100}\brelocation\s+(?:assistance|support|package|benefits?)\b", text)
                  or re.search(r"\brelocation\s+(?:assistance|support|package|benefits?)\s+(?:is|are)?\s*(?:available|offered|provided|included)\b", text))
    return "relocation" if visa and relocation else None
