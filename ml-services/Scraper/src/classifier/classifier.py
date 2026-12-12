"""Rule-based baseline classifier: job title patterns + a weighted skill list.

It is deliberately simple and explainable. Measure its accuracy on a hand-labelled
sample before trusting the dashboard numbers, and replace it later if needed
(keep classify()/classify_many() as the interface)."""
from dataclasses import dataclass, field
import re

from .clusters import CLUSTERS, DATA_AI, DEVOPS, OTHER, SECURITY
from .extraction import SkillEvidence, requirement_evidence
from .rules import TITLE_PATTERNS

TITLE_WEIGHT = 5.0     # score added when the title matches a cluster
ADJACENT_TITLE_WEIGHT = 3.0  # preserve the existing title's stronger signal on an interdisciplinary phrase
MIN_SCORE = 2.0        # below this the job is "other"
STRONG_SCORE = 6.0     # score at which confidence is no longer reduced for weak evidence
CLASSIFIER_VERSION = "weighted-rules-2"
NON_IT_ROLE = re.compile(r"\b(accountant|bookkeeper|recruiter|sales (?:associate|representative)|"
                         r"graphic designer|human resources|hr intern)\b", re.I)
TECHNICAL_DUTY = re.compile(r"\b(?:design|develop|build|deploy|automate|maintain|administer|secure|implement)\w*\s+"
                            r"(?:[\w-]+\s+){0,4}(?:software|apis?|applications?|pipelines?|networks?|"
                            r"servers?|infrastructure|models?|data platforms?)\b", re.I)
TITLE_EXTENSIONS = {
    DATA_AI: re.compile(r"\bdata platform\b", re.I),
    DEVOPS: re.compile(r"\b(?:devsecops|cloud security|mlops)\b", re.I),
    SECURITY: re.compile(r"\bdevsecops\b", re.I),
}


@dataclass(frozen=True)
class Classification:
    cluster: str                                   # one of CLUSTERS or OTHER
    confidence: float                              # 0..1 heuristic, not a probability
    skills: tuple[str, ...] = ()                   # canonical skill names, A-Z
    scores: dict[str, float] = field(default_factory=dict)
    relevance: str = "uncertain"
    rationale: str = ""
    secondary_cluster: str = ""
    title_clusters: tuple[str, ...] = ()
    evidence: tuple[SkillEvidence, ...] = ()


def classify(title, description=None):
    title = title or ""
    description = description or ""

    scores = {c: 0.0 for c in CLUSTERS}
    title_hit = {c: False for c in CLUSTERS}
    for cluster, pattern in TITLE_PATTERNS.items():
        extension = TITLE_EXTENSIONS.get(cluster)
        if pattern.search(title):
            scores[cluster] += TITLE_WEIGHT
            title_hit[cluster] = True
        elif extension and extension.search(title):
            scores[cluster] += ADJACENT_TITLE_WEIGHT
            title_hit[cluster] = True

    evidence = requirement_evidence(title, description)
    for item in evidence:
        if item.context != "negated":
            for cluster, weight in item.skill.weights.items():
                scores[cluster] += weight

    skills = tuple(sorted(item.skill.name for item in evidence))
    scores = {c: round(v, 2) for c, v in scores.items()}

    best = max(CLUSTERS, key=lambda c: (scores[c], title_hit[c]))
    top, total = scores[best], sum(scores.values())
    title_clusters = tuple(c for c in CLUSTERS if title_hit[c])
    if NON_IT_ROLE.search(title) and not TECHNICAL_DUTY.search(description):
        return Classification(OTHER, 0.0, skills, scores, "non_it", "Nontechnical role title without technical duties.",
                              title_clusters=title_clusters, evidence=evidence)
    if top < MIN_SCORE:
        return Classification(OTHER, 0.0, skills, scores, "uncertain", "Below the existing cluster threshold.",
                              title_clusters=title_clusters, evidence=evidence)

    confidence = (top / total) * min(1.0, top / STRONG_SCORE)
    runner_up = max((c for c in CLUSTERS if c != best), key=lambda c: (scores[c], title_hit[c]))
    secondary = runner_up if scores[runner_up] >= MIN_SCORE and scores[runner_up] >= top * 0.6 else ""
    backed = bool(title_clusters or TECHNICAL_DUTY.search(description))
    reason = "Technical title or duties support the weighted cluster." if backed else "Skill evidence without clear role duties."
    return Classification(best, round(confidence, 2), skills, scores, "it" if backed else "uncertain",
                          reason, secondary, title_clusters, evidence)


def classify_many(items):
    """items: iterable of (title, description). Returns a list in the same order."""
    return [classify(title, description) for title, description in items]
