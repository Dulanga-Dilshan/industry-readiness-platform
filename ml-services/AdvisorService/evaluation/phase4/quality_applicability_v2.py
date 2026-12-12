"""Offline preview of the proposed evaluator protocol. No provider runner."""
from __future__ import annotations

import json

from quality_judge import SOURCE_DIMENSIONS, source_applicability

PROPOSED_VERSION = "IRP-AQ-judge-2-draft"


def preview_packet(packet: dict) -> dict:
    """Return additional input based solely on the answer and its available sources."""
    scope = source_applicability(packet["answer"], packet["answer_evidence"])
    return {**packet, "source_applicability": {
        "required_null_scores": list(SOURCE_DIMENSIONS) if scope["requires_na"] else [],
        "unresolved_source_markers": scope["unresolved_markers"],
        "instruction": "Keep a nonempty explanation for each required null score. "
                       "Assess unsupported claims and technical correctness independently of this source check. "
                       "Inspect unresolved markers against the answer. Do not use reference-only material "
                       "as evidence of what the answer retrieved.",
    }}


if __name__ == "__main__":
    from collections import Counter
    from quality_data import audited
    from quality_judge import requests

    rows, _ = audited()
    tally = Counter()
    for _, _, body in requests(rows):
        _, _, raw_packet = body["messages"][1]["content"].partition("ASSESSMENT DATA\n")
        scope = preview_packet(json.loads(raw_packet))["source_applicability"]
        tally["total"] += 1
        tally["requires_source_dimensions_null"] += bool(scope["required_null_scores"])
        tally["has_unresolved_markers"] += bool(scope["unresolved_source_markers"])
    print(json.dumps({"proposal": PROPOSED_VERSION, **tally}, indent=2))
