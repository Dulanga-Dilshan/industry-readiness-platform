"""Resolve API skill filters with the shared taxonomy."""

from irp_taxonomy import active

TAXONOMY = active()
CANONICAL_SKILLS = TAXONOMY.names


def canonical_skill(name: str) -> str | None:
    """Resolve a canonical name or an exact equivalent alias."""
    skill = TAXONOMY.resolve(name)
    return skill.name if skill else None
