"""Bounded checks for whether retrieved evidence answers a question."""
from __future__ import annotations

import re

WORDS = re.compile(r"[a-z][a-z0-9+#-]+", re.I)
STOP = set("what why how does is are the this that for to in of it i my me tell about explain give find "
           "using use and or was were can could would should please research search look online web".split())
DEFINITION = re.compile(r"^\s*(?:what (?:is|are)|define|meaning of)\s+(?:the\s+)?([\w+#.-]+)", re.I)
WEB_REQUEST = re.compile(r"\b(?:search (?:the )?(?:web|internet|online)|look (?:it |this )?up (?:online|on the web)|"
                         r"(?:check|consult|find) (?:the )?official (?:docs|documentation)|web research)\b", re.I)
CURRENT_TECH = re.compile(r"\b(?:latest|current|recent|newest|today|as of)\b.*\b(?:version|release|"
                          r"software|library|framework|package|docs|documentation|python|node|docker)\b|"
                          r"\b(?:version|release)\b.*\b(?:latest|current|today)\b|"
                          r"\b(?:what(?:'s| is) new (?:in|with)|still (?:supported|maintained))\b", re.I)
BARE_UV = re.compile(r"^\s*(?:(?:what (?:is|does)|what's|define|explain|tell me about)\s+)?uv"
                     r"(?:\s+mean)?[?!.\s]*$", re.I)
PYTHON_UV = re.compile(r"\b(?:python|pip|pyproject|virtualenv|astral|uv\.lock)\b", re.I)


def terms(text: str) -> set[str]:
    return {word for word in WORDS.findall(text.lower()) if word not in STOP}


def assess(question, result) -> str:
    if result.status in {"unavailable", "error"}:
        return "unavailable"
    hits = result.data.get("hits", []) if result.usable else []
    if not hits:
        return "unrelated" if (result.data or {}).get("weak") else "missing"
    wanted = terms(question)
    definition = DEFINITION.match(question)
    if definition:
        topic = definition[1].lower()
        matching = [hit for hit in hits if topic in terms(hit["text"])]
        if not matching:
            return "unrelated"
        defines_topic = re.compile(
            rf"(?im)^\s*{re.escape(topic)}\s+(?:is|are|means|refers to|packages|provides|manages)\s+"
        )
        if any(topic in terms(hit["title"] + " " + hit["heading"]) and defines_topic.search(hit["text"])
               and wanted <= terms(hit["text"]) for hit in matching):
            return "sufficient"
        return "uncertain" if any(wanted <= terms(hit["text"]) for hit in matching) else "insufficient"
    if not wanted:
        return "uncertain"
    overlap = max(len(wanted & terms(hit["title"] + " " + hit["text"])) for hit in hits)
    if overlap == 0:
        return "unrelated"
    return "uncertain"
