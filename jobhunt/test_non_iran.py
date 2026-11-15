"""Run with python3 test_non_iran.py."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import jobs


iran_sources = {"jobinja", "jobvision", "quera", "ponisha", "parscoders"}
assert not iran_sources.intersection(source.__name__ for source in jobs.SOURCES)

with TemporaryDirectory() as temp, patch.object(jobs, "HERE", Path(temp)):
    conn = jobs.db()
    iran = jobs.job("linkedin", "Python Developer", "Iran Co", "Tehran, Iran", "https://example.test/iran")
    local_board = jobs.job("jobinja", "Python Developer", "Iran Co", "Remote", "https://example.test/jobinja")
    non_iran = jobs.job("greenhouse", "Python Developer", "Other Co", "Berlin, Germany", "https://example.test/berlin")
    assert jobs.store(conn, [iran, local_board, non_iran]) == 1
    conn.execute("insert into jobs(id,fp,source,title,company,location,url,posted,score,region,descr,fetched,shown,remote) "
                 "values('legacy-iran','legacy','jobvision','Python Developer','Legacy Co','Tehran, Iran',"
                 "'https://example.test/legacy','',99,'Iran','',?,null,0)", (jobs.TODAY,))
    conn.commit()
    rows, _ = jobs.write_inbox(conn, everything=True)
    assert [row["company"] for row in rows] == ["Other Co"]
    assert "Legacy Co" not in (Path(temp) / "inbox.md").read_text()
    assert jobs.telegram_messages([dict(conn.execute("select * from jobs where id='legacy-iran'").fetchone())]) == []
    conn.close()
print("ok non-Iran discovery")
