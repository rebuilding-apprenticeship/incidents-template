"""Where things are, and small helpers every exercise uses."""

from __future__ import annotations

import datetime as dt
import json
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
TEMPLATES = REPO / "course" / "templates"


def words(text: str) -> int:
    return len([w for w in text.replace("…", " ").split() if any(c.isalnum() for c in w)])


def started(ex: str) -> Path:
    """The exercise folder, or a clear failure if the exercise hasn't been started."""
    folder = REPO / ex
    if not folder.is_dir():
        pytest.fail(
            f"{ex} hasn't been started yet.\n"
            f"Expected: a folder {ex}/ with your deliverables.\n"
            f"Fix: run  python run.py start {ex}  (it creates the files from course/templates/). The brief is course/briefs/{ex}.md.",
            pytrace=False,
        )
    return folder


def need(path: Path, how: str = "") -> str:
    """The file's text, or a clear failure saying which file is missing and how to create it."""
    rel = path.relative_to(REPO)
    if not path.exists():
        pytest.fail(f"{rel} doesn't exist.\n{how or 'Fix: python run.py start creates it from course/templates/.'}", pytrace=False)
    return path.read_text(encoding="utf-8")


def template(name: str) -> str:
    p = TEMPLATES / name
    return p.read_text(encoding="utf-8") if p.exists() else ""


def load_record(folder: Path) -> tuple[dict | None, str]:
    """The game-day run record in folder (or its parent), and a note saying what was found."""
    candidates = [folder / "run-record.json"]
    if folder.parent != REPO:
        candidates.append(folder.parent / "run-record.json")
    for p in candidates:
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except (ValueError, UnicodeDecodeError) as e:
                return None, f"{p.relative_to(REPO)} isn't valid JSON ({e}). Copy it again with python run.py record."
            if not isinstance(data, dict) or "injected_at" not in data:
                return None, f"{p.relative_to(REPO)} has no injected_at field. Copy it again with python run.py record."
            return data, f"run record: {p.relative_to(REPO)}"
    return None, f"no run-record.json in {folder.relative_to(REPO)}/ (python run.py record copies it), so times from injection aren't reported"


def iso(s: str | None) -> dt.datetime | None:
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def git_date(path: Path) -> dt.date | None:
    """The date of the last commit touching path, if the working copy matches it; else None."""
    try:
        rel = str(path.relative_to(REPO))
        dirty = subprocess.run(["git", "status", "--porcelain", "--", rel], cwd=REPO, capture_output=True, text=True, timeout=10)
        if dirty.returncode != 0 or dirty.stdout.strip():
            return None
        out = subprocess.run(["git", "log", "-1", "--format=%cs", "--", rel], cwd=REPO, capture_output=True, text=True, timeout=10)
        return dt.date.fromisoformat(out.stdout.strip()) if out.returncode == 0 and out.stdout.strip() else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def working_days_after(start: dt.date, end: dt.date) -> int:
    """Weekdays after start, up to and including end (0 if end is on or before start)."""
    n, d = 0, start
    while d < end:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return n
