"""Use the shared taxonomy for explicit job-posting skill mentions."""

from .taxonomy import active

TAXONOMY = active()


def extract_skills(text: str):
    return TAXONOMY.extract(text)
