"""Run with python3 test_applicant.py; the real CV is never loaded here."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from pypdf import PdfWriter
from applicant import load_applicant, redact_contacts


with TemporaryDirectory() as temp:
    root = Path(temp)
    pdf = root / "resume.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    with pdf.open("wb") as handle:
        writer.write(handle)
    profile = root / "profile.json"
    data = {"name": "Jane Doe", "email": "jane@example.org", "phone": "+11111111111",
            "cv_path": str(pdf), "work_authorized_abroad": False, "needs_sponsorship": True,
            "links": {"linkedin": "https://www.linkedin.com/in/jane-doe"}}
    profile.write_text(json.dumps(data))
    assert load_applicant(profile)["cv_path"] == str(pdf)
    for change in ({"email": ""}, {"work_authorized_abroad": True}, {"needs_sponsorship": False},
                   {"cv_path": str(root / "missing.pdf")}):
        profile.write_text(json.dumps({**data, **change}))
        try:
            load_applicant(profile)
        except ValueError:
            pass
        else:
            raise AssertionError(f"accepted invalid profile: {change}")

assert redact_contacts("Python and Odoo\njane@example.org\n+11111111111\nDjango API") == "Python and Odoo\nDjango API"
assert redact_contacts("Python and Odoo\nlinkedin.com/in/jane | github.com/jane | jane.example.org\nDjango API") == "Python and Odoo\nDjango API"
print("ok applicant")
