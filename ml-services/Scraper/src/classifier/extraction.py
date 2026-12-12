"""Conservative requirement context around exact taxonomy matches."""

import re
from dataclasses import dataclass

from .taxonomy import active
from .taxonomy.runtime import Skill, clean

EXTRACTION_VERSION = "requirement-context-1"
CLAUSE = re.compile(r"(?<=[.!?])\s+|[;\r\n]+|\b(?:but|however|whereas)\b", re.I)
NEGATED_BEFORE = re.compile(r"\b(?:no|without|do(?:es)? not require)\s+"
                            r"(?:(?:prior|previous|hands-on|experience (?:with|in)|knowledge of)\s+)*$", re.I)
NEGATED_AFTER = re.compile(r"^\s*(?:(?:experience|knowledge)\s+)?(?:is\s+)?"
                           r"(?:not\s+(?:required|necessary|needed)|isn['’]t\s+required)\b", re.I)
DESIRABLE = re.compile(r"\b(?:prefer(?:red)?|desirable|an advantage|a plus|nice to have|optional|bonus)\b", re.I)
MANDATORY = re.compile(r"\b(?:required|requirements?|essential|must(?: have)?|mandatory|minimum)\b", re.I)
REFERENCE = re.compile(r"\b(?:our (?:team|stack)|we use|currently use|technology stack)\b", re.I)
PRIORITY = {"negated": 0, "reference": 1, "uncertain": 2, "desirable": 3, "mandatory": 4}


@dataclass(frozen=True)
class SkillEvidence:
    skill: Skill
    context: str
    broader_skill_ids: tuple[str, ...]


def _context(clause: str, start: int, end: int) -> str:
    before, after = clause[max(0, start - 55):start], clause[end:end + 55]
    local = before + " skill " + after
    if NEGATED_BEFORE.search(before) or NEGATED_AFTER.search(after):
        return "negated"
    desirable, mandatory = DESIRABLE.search(local), MANDATORY.search(local)
    if desirable and mandatory:
        return "uncertain"
    if desirable:
        return "desirable"
    if mandatory:
        return "mandatory"
    if REFERENCE.search(local):
        return "reference"
    return "uncertain"


def requirement_evidence(title: str, description: str) -> tuple[SkillEvidence, ...]:
    taxonomy = active()
    displayed = {skill.id: (skill, "uncertain") for skill in taxonomy.extract(title)}
    requirements: dict[str, tuple[Skill, str]] = {}
    # Preserve exact extraction from the whole description, including multi-line aliases.
    # Clause-local context is supplemental and can remain uncertain.
    for raw_clause in CLAUSE.split(description):
        clause = clean(raw_clause)
        for start, end, skill in taxonomy.mentions(clause):
            context = _context(clause, start, end)
            previous = requirements.get(skill.id)
            if previous is None or PRIORITY[context] > PRIORITY[previous[1]]:
                requirements[skill.id] = (skill, context)
    for skill in taxonomy.extract(description):
        displayed[skill.id] = requirements.get(skill.id, (skill, "uncertain"))
    return tuple(SkillEvidence(skill, context, tuple(target for kind, target in skill.relationships if kind == "broader"))
                 for skill, context in displayed.values())
