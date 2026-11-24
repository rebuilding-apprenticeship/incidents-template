"""Things the checks report without passing or failing on them.

Notes (times from injection, counts toward a minimum) and review prompts (possible blame language)
are collected here and printed at the end of the run by conftest.py.
"""

from __future__ import annotations

NOTES: list[str] = []
PROMPTS: list[str] = []


def note(text: str) -> None:
    if text not in NOTES:
        NOTES.append(text)


def prompt(text: str) -> None:
    if text not in PROMPTS:
        PROMPTS.append(text)
