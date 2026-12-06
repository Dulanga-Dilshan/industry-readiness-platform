# Changes
- Preserved original 22 paths and metadata IDs; expanded to 55 documents across nine categories.
- Completed framework, recruiter and learning content; added curriculum, industry, research, recommendations and AI literacy.
- Added 100 evaluation specifications and rubric.
- Preserved draft status pending owner review and loader verification.
- README retains original documentation with proposed integration appendix. No runtime code changed or tests executed against service.

## AdvisorService integration

- Merged the nine-category corpus and research evaluation fixtures. Retained the original 22 document IDs and normalized four plural metadata type values to `guide` or `recruiter`.
- Applied owner approval for development and RAG evaluation to the 51 documents that passed review. Four remain draft. See [RESEARCH_EVIDENCE.md](RESEARCH_EVIDENCE.md).
- Extended type filters and index admission validation. Updated triage for historical evidence, module lookups, personalized learning advice, and current market questions.
- Added the development suite to the existing evaluation endpoints, with ranked retrieval traces and human-review status. The original YAML suite remains the default.

## Phase 2

- Activated the supplied 50-module BICT Honours curriculum. Preserved its handbook labels and added a separately validated canonical skills mapping for market comparisons.
- Reviewed and approved the remaining four FAQ and tool guides for development indexing.
- Prioritized current-semester evidence in the writer prompt, recorded development tool arguments and module evidence, and added objective checks for expected current-module codes.
- Added a development-only research CLI and blinded answer export for full-service evaluation and a pinned-model A/B/C comparison.
