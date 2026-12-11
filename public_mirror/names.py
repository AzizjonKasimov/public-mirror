"""Deny terms read from columns of CSV files, such as the company column of a private tracker.

A tracker already lists every client or company that must stay private, so the scan reads the
names from it at each check, instead of from a copy in the settings that falls behind.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

# Korean company forms, written next to the name: (주)가나다, 가나다(주), 주식회사 가나다.
KOREAN_FORMS = re.compile(r"\(\s*[주유]\s*\)|㈜|㈲|주식회사|유한회사")
# An English company form at the end of a name: "Falcon, Inc.", "Falcon Co., Ltd.", "Falcon GmbH".
ENGLISH_FORM = re.compile(r"[\s,]+(?:co\.?,?\s*ltd|inc|ltd|llc|gmbh|corp|co)\.?$", re.IGNORECASE)
TRIM = " \t,.;:&-"
MIN_LETTERS = 2  # a name needs this many letters or digits; "-" or "X" would match too much


@dataclass
class ColumnNames:
    """The names that CSV columns add to the deny terms, and what was left out."""
    terms: dict[str, str] = field(default_factory=dict)  # name -> where it came from: "data/clients.csv (company)"
    allowed: int = 0  # names left out because deny_columns_allow lists them
    too_short: int = 0  # names left out for having fewer than MIN_LETTERS letters or digits
    unused_allow: list[str] = field(default_factory=list)  # deny_columns_allow entries that no file holds


def names_in_cell(cell: str) -> list[str]:
    """The names one cell holds: `Quill (퀼라)` and `Falcon Robotics / 팔콘로보틱스` hold two each.

    Each part between slashes and parentheses is a name. Korean company forms such as (주) are
    dropped. An English form such as Inc. or Ltd adds the name without it, and the full name stays
    a name too, so allowing a common word such as "Orbit" does not also allow "Orbit Corp".
    """
    names: list[str] = []
    for part in re.split(r"[/()]", KOREAN_FORMS.sub(" ", cell)):
        name = " ".join(part.split()).strip(TRIM)
        for form in (name, ENGLISH_FORM.sub("", name).strip(TRIM)):
            if form and form not in names:
                names.append(form)
    return names


def column_names(sources: list[tuple[str, Path, list[str]]], allow: list[str], known: list[str]) -> ColumnNames:
    """Every name in the columns of each (label, CSV file, columns) source.

    Names that `allow` lists, names that are too short, and names that are deny terms already
    (`known`) are left out. Raises ValueError when a file or a column is missing.
    """
    result = ColumnNames()
    allowed = {_key(name): name for name in allow}
    known_keys = {_key(term) for term in known}
    used: set[str] = set()
    seen: set[str] = set()
    for label, path, columns in sources:
        for column, cell in _cells(path, columns):
            for name in names_in_cell(cell):
                key = _key(name)
                if key in seen:
                    continue
                seen.add(key)
                if key in allowed:
                    used.add(key)
                    result.allowed += 1
                elif key in known_keys:
                    continue  # the scan looks for it already
                elif sum(char.isalnum() for char in name) < MIN_LETTERS:
                    result.too_short += 1
                else:
                    result.terms[name] = f"{label} ({column})"
    result.unused_allow = [name for key, name in allowed.items() if key not in used]
    return result


def _key(name: str) -> str:
    # The way deny terms match: case and runs of spaces are ignored.
    return " ".join(name.split()).casefold()


def _cells(path: Path, columns: list[str]) -> list[tuple[str, str]]:
    # A missing file or column would quietly weaken the scan, so both are errors.
    if not path.is_file():
        raise ValueError(f"{path} does not exist")
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            missing = [column for column in columns if column not in (reader.fieldnames or [])]
            if missing:
                raise ValueError(f"{path} has no column {', '.join(map(repr, missing))}")
            return [(column, row.get(column) or "") for row in reader for column in columns]
    except (UnicodeDecodeError, csv.Error) as error:
        raise ValueError(f"cannot read {path}: {error}") from error
