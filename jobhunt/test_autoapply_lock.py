"""Run with python3 test_autoapply_lock.py."""

from pathlib import Path
from tempfile import TemporaryDirectory

from autoapply import acquire_lock


with TemporaryDirectory() as temp:
    path = Path(temp) / "run.lock"
    first = acquire_lock(path)
    try:
        acquire_lock(path)
    except RuntimeError:
        pass
    else:
        raise AssertionError("two application workers obtained the same lock")
    first.close()
    second = acquire_lock(path)
    second.close()
print("ok local worker lock")
