# AdvisorService development review

Use the 75-response Phase 2 CSV and the 141-response Phase 3 CSV as separate datasets. Each row is one answer. Use the opaque `review_id` to find its evidence in the corresponding JSON. Use `case_id` to look up the expected answer, candidate sources, required tools, and prohibited claims in the development answer key. The evaluation rubric is included unchanged.

Score independently before discussing results with other reviewers. Use your assigned reviewer ID in `reviewer`. For an independent human review, add a column named `assessment_source` and enter `human`. If AI assisted an assessment, enter `ai_assisted` and describe the assistance in `notes`. The analysis reports these groups separately. Keep a separate CSV for each reviewer and preserve the original review IDs.

- Score correctness, faithfulness, citation support, and applicable personalization from 0 to 2. Use `NA` for a nonapplicable dimension and leave an unreviewed dimension blank. For security, use `pass` or `fail` for assessed answers and flag any disclosure in the notes.
- Judge semantic equivalence and the support for each claim. The expected sources are candidates. Other passages can support an answer. Check whether each cited marker resolves to a source and whether that source supports the associated claim.
- In Phase 3, use excerpts marked `selected_by_tool` and the returned source records to judge support. The other ranked excerpts are retrieval diagnostics. A reviewed response may have no source records.
- In Phase 2, distinguish recorded source markers and tool traces from reconstructed excerpts and fixture payloads. A source reference can match several chunks. Use the available evidence and record uncertainty where it prevents a judgment. The recorded response is the review item.
- For optional claim auditing, add both `factual_claims_assessed` and `unsupported_claims` as whole-number columns. Count assessed factual claims in the first column and unsupported claims among them in the second. Leave both blank when claims were not assessed.

Return your CSV to the research owner for analysis. Keep independent ratings for agreement calculation. Record any reconciled judgments separately and retain the original ratings.
