"""Loose Markdown reading: headings, sections, tables, lists. Deliberately forgiving."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
PLACEHOLDER = re.compile(r"^[\s>*_`-]*(…|\.\.\.)?[\s*_`]*$")


@dataclass
class Section:
    level: int
    title: str
    lines: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def strip_comments(text: str) -> str:
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def sections(text: str) -> list[Section]:
    """Every heading with the lines under it, down to the next heading of the same or higher level."""
    text = strip_comments(text)
    lines = text.splitlines()
    heads = [(i, len(m.group(1)), m.group(2)) for i, l in enumerate(lines) if (m := HEADING.match(l))]
    out = []
    for n, (i, level, title) in enumerate(heads):
        end = len(lines)
        for j, lvl, _ in heads[n + 1 :]:
            if lvl <= level:
                end = j
                break
        out.append(Section(level, title, lines[i + 1 : end]))
    return out


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower().replace("’", "'").replace("'", "")).strip()


def find(secs: list[Section], *keywords: str) -> Section | None:
    """The first section whose heading contains any of the keywords (case- and punctuation-insensitive)."""
    for s in secs:
        title = norm(s.title)
        if any(norm(k) in title for k in keywords):
            return s
    return None


def own_words(section: Section, template: str = "") -> list[str]:
    """Lines in the section that the template didn't already have and aren't placeholders or table rules."""
    seen = {l.strip() for l in strip_comments(template).splitlines()}
    out = []
    for line in section.lines:
        s = line.strip()
        if not s or s in seen or PLACEHOLDER.match(s) or re.fullmatch(r"\|?[\s:|-]+\|?", s):
            continue
        label_only = re.fullmatch(r"[-*]?\s*[\w ()'’/]+:\s*(…|\.\.\.)?", s)
        if label_only:
            continue
        out.append(s)
    return out


def table(section: Section) -> list[dict[str, str]]:
    """The first Markdown table in the section, as dicts keyed by lower-cased header."""
    rows = [l.strip() for l in section.lines if l.strip().startswith("|")]
    if len(rows) < 2:
        return []
    cells = lambda r: [c.strip() for c in r.strip("|").split("|")]
    header = [norm(h) for h in cells(rows[0])]
    out = []
    for r in rows[1:]:
        if re.fullmatch(r"\|?[\s:|-]+\|?", r):
            continue
        values = cells(r)
        out.append({h: (values[i] if i < len(values) else "") for i, h in enumerate(header)})
    return out


def list_items(section: Section) -> list[str]:
    """Top-level list items (numbered or bulleted) with real content."""
    items = []
    for line in section.lines:
        m = re.match(r"^(\d+[.)]|[-*+])\s+(.*)$", line)
        if m and not PLACEHOLDER.match(m.group(2)) and len(re.findall(r"\w+", m.group(2))) >= 3:
            items.append(m.group(2))
    return items


def filled(cell: str) -> bool:
    return bool(cell) and not PLACEHOLDER.match(cell)
