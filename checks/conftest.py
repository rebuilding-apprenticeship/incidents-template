"""Shared setup for the incidents checks: print what was reported, not judged, at the end."""

from __future__ import annotations

from harness import report


def pytest_terminal_summary(terminalreporter):
    if report.NOTES:
        terminalreporter.write_sep("-", "Reported (not pass/fail)")
        for line in report.NOTES:
            terminalreporter.write_line(line)
    if report.PROMPTS:
        terminalreporter.write_sep("-", "Review prompts (not failures)")
        for line in report.PROMPTS:
            terminalreporter.write_line(f"Review prompt: {line}")
        terminalreporter.write_line(
            "These phrases often carry blame. Read each sentence again: does it describe what someone knew "
            "and why their action made sense, or what they should have done? Rephrase if it's the second."
        )
