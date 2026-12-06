# Controlled AdvisorService comparison

Use a dedicated AdvisorService instance, server-mode Qdrant collection, and isolated data directory. Start with the development split. The approved corpus, prompt versions and hashes, curriculum, glossary, provider inventory, runtime configuration, and fixture timestamp are recorded in each export.

| Arm | Execution |
|---|---|
| A | One call to the pinned LLM with the student question and generic advisor instructions. |
| B | The same baseline prompt and model with the normal Advisor knowledge search and retrieved source blocks. |
| C | The full AdvisorService pipeline, including triage, knowledge or other applicable tools, its production writer, and verification. |

The shared cohort contains development cases in framework, cluster, industry expectations, curriculum knowledge, roadmap, AI literacy, and hallucination categories that specify no required tools or synthetic profiles. Run the same case IDs for all arms. The comparison excludes personalized, live-market, refusal, and conversational routing cases because those exercise functionality outside the common baseline. Use the full development run for their separate evaluation.

Pin one enabled provider in a paired comparison. Use `--model` with its immutable model revision when the provider offers one. All arms use the same writer token cap, temperature 0.2, and a fresh session. A and B share the same generic prompt. C uses the full-service prompt and guardrails. Web lookup is disabled and the synthetic market snapshot has a fixed `as_of`. Keep the same image, configuration, fixture timestamp, and provider across repetitions. Schedule repetitions with sufficient request and token headroom. Provider or retrieval errors should be tracked separately from scored answers and included in denominators. C executes first, followed by paired A and B calls. Report this fixed order and any time-dependent provider limits alongside the findings.

From the AdvisorService directory, use the comparison CLI with credentials supplied in the process environment. Set `QDRANT_URL` to the dedicated evaluation server, `DATA_DIR` to an isolated directory, and the embedding settings to the frozen model. The CLI rebuilds that instance's knowledge collection.

```powershell
uv run python -m advisor.eval.controlled --provider gemini-flash-lite --model gemini-3.1-flash-lite --model-version 3.1-flash-lite-05-2026 --as-of 2026-12-06T12:00:00Z --interval 5 --retries 2 --output evaluation/local-comparison
```

Request pacing applies to each model call, including internal calls in C. The runner completes the first-attempt schedule before retrying failed arm/case pairs. A rate-limit response is recorded and increases the request interval after a backoff. Each attempt is saved to `attempts.jsonl` as it completes. `provider_requests.jsonl` records HTTP outcomes and timing without credentials. The summary distinguishes first-attempt completion from cases recovered by retries.

The analysis export `run.json` includes arm and provider metadata, source markers, ranked chunk excerpts and tool traces. Give reviewers `human_review.csv`, `review_evidence.json`, and the existing rubric. Keep arm assignments in the analysis copy. Reviewers should score independently before reconciliation. Arm A has no supplied sources, so apply the rubric's nonapplicable designation where appropriate. Record blank answers as run failures.

Reserve all 25 held-out cases until separately authorized. Freeze the comparison setup and scoring plan before that run. Independent expert-authored questions are needed for claims about generalization.

The [comparative evaluation report](COMPARATIVE_EVALUATION_REPORT.md) records the completed 47-case development comparison.
