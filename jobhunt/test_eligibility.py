"""Run with python3 test_eligibility.py."""

from eligibility import hard_exclusion, location_path


def posting(title="Python Backend Engineer", location="Berlin, Germany", source="greenhouse"):
    return {"title": title, "location": location, "source": source, "remote": False}


for title in ("Lead Python Engineer", "Tech Lead", "Staff Software Engineer", "DevOps Engineer",
              "Dev Ops Engineer", "Site Reliability Engineer", "Research Scientist", "Analytics Engineer",
              "Analytics Engineering Specialist"):
    assert hard_exclusion(posting(title)) is not None, title

assert hard_exclusion(posting("Senior Python Engineer"), "At least 5 years of Python experience") is None
assert hard_exclusion(posting(), "6+ years of Python experience required") is not None
assert hard_exclusion(posting(), "More than five years of professional experience required") is not None
assert hard_exclusion(posting(location="Tehran, Iran")) is not None
assert hard_exclusion(posting(source="jobinja")) is not None
assert hard_exclusion(posting(), "Must already be authorized to work in Germany; no sponsorship") is not None

relocation = "We offer visa sponsorship and relocation assistance for this role."
assert location_path(posting(), relocation) == "relocation"
assert location_path(posting(), "We offer relocation assistance but no visa sponsorship") is None
assert location_path(posting(), "Visa sponsorship available. Relocation assistance is not provided") is None
assert location_path(posting(), "Visa sponsorship is unavailable, but relocation assistance is offered") is None
assert location_path(posting(), "Visa sponsorship is available") is None
assert location_path(posting(), "Do you require visa sponsorship? Yes / No. Do you require relocation assistance? Yes / No.") is None
assert location_path(posting(), "We cannot offer visa sponsorship or relocation assistance.") is None
assert location_path(posting(location="Remote worldwide"), "Applicants worldwide, including Iran, may work remotely") == "remote_iran"
assert location_path(posting(location="Remote worldwide"), "Applicants worldwide, including Iran, may work remotely; no visa sponsorship") == "remote_iran"
assert location_path(posting(location="Remote worldwide"), "Remote worldwide except Iran") is None
assert location_path(posting(location="Remote worldwide"), "Remote worldwide, not including Iran") is None
assert location_path(posting(location="Remote worldwide"), "Remote worldwide. Iran is excluded.") is None
assert location_path(posting(location="Remote worldwide"), "Remote worldwide except residents of Iran") is None
assert location_path(posting(location="Remote worldwide"), "Remote worldwide, but applicants must reside in the EU") is None
assert location_path(posting(location="Remote"), "We serve customers worldwide. Remote position restricted to Germany.") is None
assert location_path(posting(location="Remote"), "We serve customers worldwide.") is None
assert location_path(posting(location="Remote"), "Remote role") is None
print("ok eligibility")
