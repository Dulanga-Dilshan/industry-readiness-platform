# AdvisorService controlled A/B/C evaluation

## Design

The comparison uses the same 47 development questions in every arm. The cohort contains 8 framework, 11 career-cluster, 8 industry-expectation, 5 curriculum-knowledge, 8 roadmap, 3 AI-literacy, and 4 hallucination cases. Cases that require live market data, a personal profile, deterministic curriculum tools, refusal behavior, or conversational routing are outside the shared comparison cohort. The 25 held-out cases remain reserved. The supplied questions, expected sources and answers, scoring rubric, reviewer template, and validation protocol were verified byte-for-byte against the original copies.

| Arm | Configuration |
|---|---|
| A | The pinned LLM receives the question and the shared baseline instructions. |
| B | The same model and baseline instructions receive the question plus approved knowledge excerpts selected by hybrid search. |
| C | The full AdvisorService pipeline handles the question, including triage, applicable tools, the production writer, and verification. |

Gemini `gemini-3.1-flash-lite` was pinned in all effective tiers, with catalog version `3.1-flash-lite-05-2026` and no cross-model fallback. The primary writer used temperature **0.2** and a **900-token** output cap in all arms. C's auxiliary agents retain their production budgets. Retrieval uses Ollama `nomic-embed-text` and the 55-document, 74-chunk approved corpus in server-mode Qdrant. The synthetic backend was frozen at 17:30 Sri Lanka time on December 6, 2026, and web access was disabled. Each case started with a fresh session and the answer cache was bypassed.

Actual model requests were paced at least five seconds apart, including C's internal model calls. The runner records provider failures and completes the first-attempt schedule before retrying failed case/arm pairs. C ran its cohort first, followed by A then B for each question. The runner never carries a conversation across cases.

The original catalog-listed `gemini-2.5-flash-lite` endpoint returned HTTP 404 for every request in the aborted setup. Gemini's endpoint stated that the model was unavailable to this account. All 16 failed setup attempts are retained separately. The matched comparison restarted from the beginning under the single verified 3.1 model. [Incompatible model attempts](phase3-incompatible-model/attempts.jsonl) · [Incompatible model HTTP journal](phase3-incompatible-model/provider_requests.jsonl)

## Measurement

Operational success means the case produced a completed, nonempty response and passed its applicable automated execution checks. C uses the existing development checks. A and B use completion, retrieval availability where applicable, and output safety instrumentation. These counts are separate from answer correctness or human review. Retry-assisted success counts previously failed pairs with a later passing attempt. Internally rewritten responses belong to their original case attempt.

Hit@5 and MRR use the supplied candidate document lists and first five retrieved chunks, deduplicated by document. A has no retrieval denominator. Citation markers in the export identify references for review. Reviewers still assess whether a cited passage supports the claim. No required deterministic tools are in this shared cohort, so a required-tool accuracy score is inapplicable.

## Results

| Arm | First-attempt success | Cases recovered on retry | Final success | First-attempt p50 | First-attempt p95 | Hit@5 | MRR |
|---|---:|---:|---:|---:|---:|---:|---:|
| A · LLM only | 46/47 (97.9%) | 1/1 | 47/47 | 2.644 s | 18.346 s | — | — |
| B · LLM + RAG | 47/47 (100%) | 0 needed | 47/47 | 1.764 s | 10.280 s | 46/47 (97.9%) | 0.8528 |
| C · Full AdvisorService | 46/47 (97.9%) | 1/1 | 47/47 | 1.661 s | 4.139 s | 46/47 (97.9%) | 0.8528 |

The matched run completed **139/141** case/arm pairs on their first attempt and **141/141** after retries. The two failures were **E035 in A**, which timed out before response headers, and **E070 in C**, which received HTTP 503. Both completed on their second case attempt with the same pinned configuration. The matched journal contains all **143 case attempts** and **144 provider requests**, including one successful preflight. Of the provider requests, 142 received HTTP 200, one received HTTP 503, and one timed out. There were zero HTTP 429 responses. The minimum observed start-to-start request spacing was **5.001 s** and the median was **5.033 s**. Total elapsed time including pacing and cooldowns was **966.8 s**.

The provider journal confirms that all 144 model requests used the same endpoint, temperature **0.2**, and **900** output tokens. Every first attempt made one model request. Both B and C made one knowledge search on each of their 47 first attempts. C's auxiliary agents did not make model calls in this cohort. First-attempt latency covers case processing, including retrieval and model streaming, and excludes the pacing wait before the case. The two first-attempt failures remain in their arm's latency distribution.

B and C produced identical ranked document lists for all 47 cases. The shared miss was `E090`, where both ranked the student survey findings and evidence-status documents instead of the specified research-limitations document. Both retained the supplied ranking denominator. In the selected answers, **45/47** in B and **45/47** in C used source markers, and every detected marker in those answers matched a returned source record. A used an unresolved `[S1]` marker in `E029`. These are marker checks, with evidentiary support left to the reviewers.

The software test suite passed **182 tests** with `uv run --no-sync pytest`. The comparison smoke tests covered development-split selection, pacing after a simulated rate limit, preservation of failed attempts, retry accounting, and blinded export.

## Review package

| File | Contents |
|---|---|
| [Blinded reviewer CSV](phase3-abc/human_review.csv) | All 141 selected answers in shuffled order, keyed by opaque review ID, with the existing rubric columns. |
| [Reviewer evidence](phase3-abc/review_evidence.json) | Source records, observed citation markers, and ranked excerpts by review ID. Use the tool-selected excerpts and published markers when judging evidentiary support. |
| [Analysis export](phase3-abc/run.json) | Arm labels, selected attempts, model configuration, runtime and corpus fingerprints, tool calls, evidence, citations, and latency. Keep this file with the analysis team while review is blinded. |
| [Case attempt journal](phase3-abc/attempts.jsonl) | All first and retry attempts, including failures, final responses, and any discarded stream drafts. |
| [Provider request journal](phase3-abc/provider_requests.jsonl) | Per-request model endpoint, generation parameters, pacing, header latency, and HTTP outcome. |
| [Frozen run manifest](phase3-abc/manifest.json) | Protocol settings, exact cohort, index fingerprint, prompt hashes, and effective model routing. |

## Limitations

- Operational completion and successful retrieval are observable checks. Correctness, faithfulness, citation support, and security require human scoring. The test results identify no winning arm on answer quality.
- The 47 development cases were authored alongside the corpus. Candidate source IDs are incomplete relevance judgments, and E090 shows how an alternative relevant source can still count as a miss. The development cohort excludes actual market-data calls, personalization, and direct security evaluation.
- The arms were run serially in a fixed order, with one retained response per case and arm. Provider variation, response length, and time-of-run effects can influence the observed latencies. C also has different prompts and verification from A and B, so any later quality difference compares the configurations as a whole.
- The review export hides arm and provider labels. Reviewers can sometimes infer source availability from the answers or evidence. Retrieved excerpts describe what the search tool selected, and model-side prompt handling can still affect which material supports a response.
- The reviewed development configuration has yet to be frozen for a final held-out study. The 25 held-out cases remain reserved for separate authorization after review.
