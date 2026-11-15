"""Private applicant profile and resume text for grounded application answers."""

import json
import re
from pathlib import Path


def load_applicant(profile_path: Path) -> dict:
    try:
        data = json.loads(profile_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("private applicant profile is missing or invalid") from exc
    for field in ("name", "email", "phone", "cv_path"):
        if not isinstance(data.get(field), str) or not data[field].strip():
            raise ValueError(f"applicant profile needs {field}")
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", data["email"]):
        raise ValueError("applicant email is invalid")
    if data.get("work_authorized_abroad") is not False or data.get("needs_sponsorship") is not True:
        raise ValueError("work authorization and sponsorship answers must match the applicant's declaration")
    pdf = Path(data["cv_path"]).expanduser()
    if pdf.suffix.lower() != ".pdf" or not pdf.is_file():
        raise ValueError("current CV PDF is missing")
    if not isinstance(data.get("links", {}), dict):
        raise ValueError("links must be an object")
    return data


def redact_contacts(text: str) -> str:
    """Remove contact lines before sending resume facts to the AI service."""
    lines = []
    for line in text.splitlines():
        if re.search(r"[^\s@]+@[^\s@]+\.[^\s@]+", line):
            continue
        if re.search(r"(?:\+|00)\d[\d\s()\-]{8,}", line):
            continue
        if "linkedin.com/in/" in line.lower():
            continue
        if line.strip():
            lines.append(line.strip())
    return "\n".join(lines)


def cv_facts(pdf_path: Path) -> str:
    try:
        from pypdf import PdfReader
        text = "\n".join(page.extract_text() or "" for page in PdfReader(str(pdf_path)).pages)
    except Exception as exc:
        raise ValueError("could not read CV PDF") from exc
    facts = redact_contacts(text)
    if not facts:
        raise ValueError("CV PDF has no extractable text")
    return facts
