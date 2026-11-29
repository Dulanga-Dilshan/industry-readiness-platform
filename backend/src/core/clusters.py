"""One place for cluster names (plan decision G).

The database stores the scraper's cluster slug. The API (dashboard and advisor tools)
speaks the advisor's names. Input is accepted in any of the three spellings.
"""

OTHER = "other"

# slug -> (scraper label, API/advisor name)
_CLUSTERS = {
    "software_engineering": ("Software Engineering", "Software Engineering"),
    "devops_cloud": ("DevOps / Cloud Engineering", "DevOps/Cloud"),
    "cybersecurity": ("Cybersecurity", "Cybersecurity"),
    "networking_infrastructure": ("Networking & Infrastructure", "Networking & Infrastructure"),
    "data_ai": ("Data & AI Engineering", "Data & AI"),
}

SLUGS = tuple(_CLUSTERS)
NAMES = tuple(v[1] for v in _CLUSTERS.values())

_LOOKUP: dict[str, str] = {OTHER: OTHER}
for _slug, (_label, _name) in _CLUSTERS.items():
    for _spelling in (_slug, _label, _name):
        _LOOKUP[_spelling.lower()] = _slug


def to_slug(value: str | None) -> str | None:
    """Any spelling -> slug; None if unknown."""
    if not value:
        return None
    return _LOOKUP.get(value.strip().lower())


def to_name(slug: str) -> str:
    return _CLUSTERS[slug][1] if slug in _CLUSTERS else "Other"
