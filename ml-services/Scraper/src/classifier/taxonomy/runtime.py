"""Load and validate the IRP skill taxonomy."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType

CLUSTERS = (
    "software_engineering", "devops_cloud", "cybersecurity", "networking_infrastructure", "data_ai",
)
CATEGORIES = {"language", "tool", "framework", "platform", "standard", "certification", "competency"}
RELATIONSHIPS = {"related", "broader", "narrower", "transferable"}
MATCH_MODES = {"normal", "short_language", "uppercase", "react"}
ID = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*")
VERSION = re.compile(r"[1-9][0-9]*\.[0-9]+\.[0-9]+")
DASHES = str.maketrans({char: "-" for char in "‐‑‒–—−"})


def clean(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).translate(DASHES).split())


def key(text: str) -> str:
    return clean(text).casefold()


def fingerprint(payload: dict) -> str:
    content = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def read_payload(path: Path) -> dict:
    def unique_keys(pairs):
        result = {}
        for name, value in pairs:
            if name in result:
                raise ValueError(f"duplicate JSON key {name!r}")
            result[name] = value
        return result

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)


@dataclass(frozen=True)
class Skill:
    id: str
    name: str
    category: str
    domain: str
    aliases: tuple[str, ...]
    weights: MappingProxyType
    relationships: tuple[tuple[str, str], ...]
    match: str
    deprecated: bool
    replacement: str | None


class Taxonomy:
    def __init__(self, payload: dict):
        if not isinstance(payload, dict) or set(payload) != {"version", "clusters", "skills"}:
            raise ValueError("taxonomy must contain version, clusters and skills")
        self.version = payload["version"]
        if not isinstance(self.version, str) or not VERSION.fullmatch(self.version):
            raise ValueError("invalid taxonomy version")
        if payload["clusters"] != [*CLUSTERS, "other"]:
            raise ValueError("invalid career-cluster identifiers")
        if not isinstance(payload["skills"], list) or not payload["skills"]:
            raise ValueError("skills must be a nonempty list")

        skills: dict[str, Skill] = {}
        aliases: dict[str, Skill] = {}
        for row in payload["skills"]:
            skill = self._validate_skill(row)
            if skill.id in skills:
                raise ValueError(f"duplicate skill ID {skill.id}")
            skills[skill.id] = skill
            for label in (skill.name, *skill.aliases):
                normalized = key(label)
                if normalized in aliases:
                    raise ValueError(f"alias collision for {label!r}: {aliases[normalized].id} and {skill.id}")
                aliases[normalized] = skill

        self._validate_links(skills)
        self.fingerprint = fingerprint(payload)
        self.skills = MappingProxyType(skills)
        self._aliases = MappingProxyType(aliases)
        self.names = tuple(skill.name for skill in skills.values())
        patterns = {}
        for label, skill in aliases.items():
            if skill.deprecated:
                continue
            if label == key(skill.name) and skill.match == "short_language":
                patterns[label] = self._short_language(label)
            elif len(label) <= 2 and skill.match == "uppercase":
                patterns[label] = re.escape(label.upper())
            elif label == key(skill.name) and skill.match == "react":
                patterns[label] = r"(?i:react)(?!\s+(?i:to|quickly|immediately)\b)"
            else:
                patterns[label] = rf"(?i:{re.escape(label)})"
        # Collect the longest valid match at each start before resolving overlaps across starts.
        alternatives = "|".join(patterns[label] for label in sorted(patterns, key=lambda label: (-len(label), label)))
        self._pattern = re.compile(rf"(?<![\w+#.])(?=({alternatives})(?![\w+#]))") if alternatives else None

    @staticmethod
    def _short_language(label: str) -> str:
        # Leave the surrounding context outside the match so other skills can still be detected.
        title = {"c": "C", "r": "R", "go": "Go"}[label]
        technical = r"(?i:programming|language|developers?|engineers?|development|code|compiler|packages?)"
        structured = r"(?i:(?<=skills: )|(?<=experience with )|(?<=proficient in )|(?<=written in )|(?<=built with ))"
        return (rf"(?:{title}(?=\s+{technical}\b)|{structured}{title}|(?<=in ){title}(?=\s*(?:[,;/]|\band\b))|"
                rf"{title}(?=\s*[,;/]\s*(?i:python|rust|java|sql|golang|c\+\+|c#)(?![\w+#])))")

    @staticmethod
    def _validate_skill(row: dict) -> Skill:
        required = {"id", "name", "category", "domain", "aliases", "weights", "relationships"}
        if not isinstance(row, dict) or not required <= set(row) or set(row) - required - {"match", "deprecated", "replacement"}:
            raise ValueError("invalid skill fields")
        skill_id = row["id"]
        if not isinstance(skill_id, str) or not ID.fullmatch(skill_id):
            raise ValueError(f"invalid skill ID {skill_id!r}")
        name, category, domain = row["name"], row["category"], row["domain"]
        if not isinstance(name, str) or not clean(name) or len(name) > 80:
            raise ValueError(f"invalid name for {skill_id}")
        if not isinstance(category, str) or category not in CATEGORIES or not isinstance(domain, str) or not ID.fullmatch(domain):
            raise ValueError(f"invalid category or domain for {skill_id}")
        aliases = row["aliases"]
        if not isinstance(aliases, list) or any(not isinstance(alias, str) or not clean(alias) for alias in aliases):
            raise ValueError(f"invalid aliases for {skill_id}")
        weights = row["weights"]
        if not isinstance(weights, dict) or any(
            cluster not in CLUSTERS or type(weight) not in (int, float) or not 0 < weight <= 2
            for cluster, weight in weights.items()
        ):
            raise ValueError(f"invalid career-cluster weight for {skill_id}")
        links = row["relationships"]
        if not isinstance(links, list) or any(
            not isinstance(link, dict) or set(link) != {"type", "target"}
            or not isinstance(link["type"], str) or link["type"] not in RELATIONSHIPS
            or not isinstance(link["target"], str) or not ID.fullmatch(link["target"])
            for link in links
        ):
            raise ValueError(f"invalid relationship for {skill_id}")
        match, deprecated, replacement = row.get("match", "normal"), row.get("deprecated", False), row.get("replacement")
        if (not isinstance(match, str) or match not in MATCH_MODES
                or (match == "short_language" and key(name) not in {"c", "r", "go"})
                or type(deprecated) is not bool or (replacement is not None and
                    (not deprecated or not isinstance(replacement, str) or not ID.fullmatch(replacement)))):
            raise ValueError(f"invalid matching or deprecation metadata for {skill_id}")
        return Skill(skill_id, name, category, domain, tuple(aliases), MappingProxyType(weights),
                     tuple((link["type"], link["target"]) for link in links), match, deprecated, replacement)

    @staticmethod
    def _validate_links(skills: dict[str, Skill]) -> None:
        parents = {skill.id: set() for skill in skills.values()}
        for skill in skills.values():
            if len(set(skill.relationships)) != len(skill.relationships):
                raise ValueError(f"duplicate relationship for {skill.id}")
            for kind, target in skill.relationships:
                if target == skill.id or target not in skills:
                    raise ValueError(f"invalid relationship from {skill.id} to {target}")
                if kind == "broader":
                    parents[skill.id].add(target)
                elif kind == "narrower":
                    parents[target].add(skill.id)
            if skill.replacement and (skill.replacement not in skills or skills[skill.replacement].deprecated):
                raise ValueError(f"invalid replacement for {skill.id}")
        for skill_id in parents:
            active, visited = set(), set()

            def visit(node):
                if node in active:
                    raise ValueError(f"cyclic broader or narrower relationship at {node}")
                if node not in visited:
                    active.add(node)
                    for parent in parents[node]:
                        visit(parent)
                    active.remove(node)
                    visited.add(node)

            visit(skill_id)

    def resolve(self, label: str) -> Skill | None:
        """Exact normalized lookup for a structured skill label."""
        return self._aliases.get(key(label))

    def mentions(self, text: str) -> tuple[tuple[int, int, Skill], ...]:
        """Explicit mentions with offsets in the normalized text returned by clean()."""
        if self._pattern is None:
            return ()
        matches = sorted(self._pattern.finditer(clean(text)), key=lambda match: (-len(match[1]), match.start()))
        occupied: set[int] = set()
        selected = []
        for match in matches:
            span = range(*match.span(1))
            skill = self._aliases.get(key(match[1]))
            if skill is not None and occupied.isdisjoint(span):
                occupied.update(span)
                selected.append((*match.span(1), skill))
        return tuple(sorted(selected))

    def extract(self, text: str) -> tuple[Skill, ...]:
        """Explicit mentions only. Relations and replacement fields never imply a mention."""
        return tuple({skill.id: skill for _, _, skill in self.mentions(text)}.values())

    @property
    def aliases(self) -> MappingProxyType:
        return self._aliases


def load(path: Path) -> Taxonomy:
    return Taxonomy(read_payload(path))


def load_bundle(path: Path) -> Taxonomy:
    bundle = read_payload(path)
    if not isinstance(bundle, dict) or set(bundle) != {"version", "fingerprint", "taxonomy"}:
        raise ValueError("invalid generated taxonomy bundle")
    taxonomy = Taxonomy(bundle["taxonomy"])
    if bundle["version"] != taxonomy.version or bundle["fingerprint"] != taxonomy.fingerprint:
        raise ValueError("generated taxonomy version or fingerprint mismatch")
    return taxonomy


@lru_cache(maxsize=1)
def active() -> Taxonomy:
    return load(Path(__file__).with_name("skills.json"))
