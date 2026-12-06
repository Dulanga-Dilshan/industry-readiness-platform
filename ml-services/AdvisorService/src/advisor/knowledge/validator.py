"""Readable validation errors for the knowledge base (file and line)."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from datetime import date

from advisor.config.settings import CLUSTERS

from .loader import CATEGORY_TYPES, REQUIRED_KEYS, STATUSES, TYPES, KBFile


@dataclass
class Issue:
    file: str
    line: int
    level: str       # error | warning
    message: str

    def __str__(self) -> str:
        return f"{self.file}:{self.line}: {self.level}: {self.message}"


def validate_kb(files: list[KBFile]) -> list[Issue]:
    issues: list[Issue] = []
    ids = Counter(f.meta["id"] for f in files if isinstance(f.meta.get("id"), str))
    valid_clusters = set(CLUSTERS) | {"all", "core"}
    for f in files:
        for line, msg in f.problems:
            issues.append(Issue(f.rel, line, "error", msg))
        if f.problems and not f.meta:
            continue
        for k in REQUIRED_KEYS:
            value = f.meta.get(k)
            if value is None or (isinstance(value, str) and not value.strip()):
                issues.append(Issue(f.rel, 1, "error", f"front matter key '{k}' is missing"))
            elif k != "last_reviewed" and not isinstance(value, str):
                issues.append(Issue(f.rel, 1, "error", f"front matter key '{k}' must be a string"))
        for key, choices in (("type", TYPES), ("status", STATUSES), ("cluster", valid_clusters)):
            value = f.meta.get(key)
            if isinstance(value, str) and value.strip() and value not in choices:
                issues.append(Issue(f.rel, 1, "error", f"{key} '{value}' must be one of {sorted(choices)}"))
        category, separator, _ = f.rel.partition("/")
        kind = f.meta.get("type")
        if separator:
            if category not in CATEGORY_TYPES:
                issues.append(Issue(f.rel, 1, "error", f"unknown category '{category}'"))
            elif isinstance(kind, str) and kind in TYPES and kind not in CATEGORY_TYPES[category]:
                issues.append(Issue(f.rel, 1, "error", f"type '{kind}' does not match category '{category}'"))
        fid = f.meta.get("id")
        if isinstance(fid, str) and fid.strip():
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", fid):
                issues.append(Issue(f.rel, 1, "error", f"invalid document id '{fid}'"))
            if ids[fid] > 1:
                issues.append(Issue(f.rel, 1, "error", f"duplicate id '{fid}'"))
        reviewed = f.meta.get("last_reviewed")
        if reviewed is not None and reviewed != "":
            try:
                date.fromisoformat(str(reviewed))
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(reviewed)):
                    raise ValueError
            except ValueError:
                issues.append(Issue(f.rel, 1, "error", "last_reviewed must be a valid YYYY-MM-DD date"))
        if f.approved and "TODO" in f.body:
            issues.append(Issue(f.rel, 1, "warning", "approved file still contains TODO notes"))
        if f.approved and len(f.body.strip()) < 40:
            issues.append(Issue(f.rel, 1, "warning", "approved file has almost no content"))
    return issues
