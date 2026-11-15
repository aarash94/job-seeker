"""Run with python3 test_ai_fit.py; no live API calls."""

from ai_fit import assess, draft_answer


job_text = "Python backend engineer. Must have Django and PostgreSQL experience."
cv_text = "Built Django APIs with PostgreSQL for production Odoo systems."
good = {"eligible": True, "must_have_evidence": [
    {"requirement": "Django", "cv_quote": "Django APIs"},
    {"requirement": "PostgreSQL", "cv_quote": "PostgreSQL"}],
    "missing_requirements": [], "short_answers": {}, "reason": "Relevant production Python backend work."}
assert assess(job_text, cv_text, lambda system, user: good)["eligible"] is True

go_job = "Go backend engineer. Production Go is required."
go_result = {"eligible": False, "must_have_evidence": [], "missing_requirements": ["Production Go"],
             "short_answers": {}, "reason": "No production Go evidence in CV."}
assert assess(go_job, cv_text, lambda system, user: go_result)["eligible"] is False

for bad in (
    {**good, "must_have_evidence": [{"requirement": "Django", "cv_quote": "10 years of production Go"}]},
    {**good, "must_have_evidence": [{"requirement": "Kubernetes", "cv_quote": "Django APIs"}]},
    {**good, "missing_requirements": ["Production ML"]},
    {**good, "short_answers": {"Why us?": "I led a Go platform team."}},
    {"message": "not the requested JSON"},
    None,
):
    try:
        assess(job_text, cv_text, lambda system, user, value=bad: value)
    except ValueError:
        pass
    else:
        raise AssertionError(f"accepted unsupported or malformed assessment: {bad}")
print("ok AI fit")

answer = draft_answer("Describe your Django experience", job_text, cv_text,
                      lambda system, user: {"cv_quotes": ["Built Django APIs with PostgreSQL for production Odoo systems."]})
assert answer == "Built Django APIs with PostgreSQL for production Odoo systems."
for bad in ({"answer": "I built production Go services.", "cv_quotes": ["Built Django APIs"]},
            {"answer": "I have 10 years of experience.", "cv_quotes": ["Built Django APIs"]},
            {"answer": "I built Django APIs.", "cv_quotes": ["invented CV evidence"]}):
    try:
        draft_answer("Describe your experience", job_text, cv_text, lambda system, user, value=bad: value)
    except ValueError:
        pass
    else:
        raise AssertionError(f"accepted unsupported answer: {bad}")
cv_years = "I build Python services. I have 3 years of experience."
try:
    draft_answer("Describe your Python experience", "Python engineer", cv_years,
                 lambda system, user: {"answer": "I build Python services. I have 10 years of experience and a PhD from MIT.",
                                       "cv_quotes": ["I build Python services."]})
except ValueError:
    pass
else:
    raise AssertionError("accepted an answer that invented years and a degree")
try:
    assess(job_text, cv_text, lambda system, user: {**good, "short_answers": {"Why us?": "I led a team."}})
except ValueError:
    pass
else:
    raise AssertionError("accepted unsolicited assessment-stage prose")
try:
    assess("Python engineer. 5+ years of production Python experience required.",
           "I have 3 years of production Python experience. Built Django APIs.",
           lambda system, user: {**good, "must_have_evidence": [{"requirement": "Python", "cv_quote": "production Python"}]})
except ValueError:
    pass
else:
    raise AssertionError("accepted a five-year must-have against a three-year CV")
print("ok grounded answers")
