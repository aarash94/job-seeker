"""Run with python3 test_progress.py."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch

import jobs
from autoapply import report_progress


cfg = {**jobs.CFG, "keywords": ["python"], "country_search": {"keywords": []},
       "linkedin": {"keywords": ["python"], "locations": ["Germany", "Netherlands"], "pages": 1, "delay": 0}}
output = StringIO()
with patch.object(jobs, "CFG", cfg), patch.object(jobs, "fetch", return_value=""), patch.object(jobs.time, "sleep"), redirect_stderr(output):
    assert jobs.linkedin() == []
assert "linkedin: 3/3 query groups" in output.getvalue(), output.getvalue()
blocked_cfg = {**cfg, "linkedin": {"keywords": ["python"], "locations": [str(i) for i in range(20)], "pages": 1, "delay": 0}}
with patch.object(jobs, "CFG", blocked_cfg), patch.object(jobs, "fetch", side_effect=RuntimeError("http 429")) as requests, patch.object(jobs.time, "sleep"):
    assert jobs.linkedin() == []
assert requests.call_count == 5, requests.call_count
ats_cfg = {**jobs.CFG, "companies": {"greenhouse": {"example": "Example"}}}
ats_output = StringIO()
with patch.object(jobs, "CFG", ats_cfg), patch.object(jobs, "fetch_json", return_value={"jobs": []}) as ats_fetch, redirect_stdout(ats_output):
    assert jobs.ats() == []
assert "ats: 1/1 Example: fetching" in ats_output.getvalue(), ats_output.getvalue()
assert ats_fetch.call_args.kwargs == {"retries": 0, "timeout": 20}, ats_fetch.call_args
out = StringIO()
with redirect_stdout(out):
    report_progress("preview", 2, 7, {"company": "Acme", "title": "Python Engineer"},
                    {"state": "needs_review", "reason": "visa evidence is missing"})
assert "preview 2/7" in out.getvalue() and "needs_review: visa evidence is missing" in out.getvalue(), out.getvalue()
print("ok discovery progress")
