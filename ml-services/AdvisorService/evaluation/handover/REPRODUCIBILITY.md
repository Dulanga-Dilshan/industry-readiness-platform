# Reproduce the AdvisorService research handover

Run from `ml-services/AdvisorService`. Use the locked Python environment. On Windows PowerShell with the existing virtual environment:

```powershell
$env:PYTHONPATH = 'src;.'
uv run --no-sync python evaluation/handover.py verify
uv run --no-sync python evaluation/handover.py review
uv run --no-sync python evaluation/handover_analysis.py --output evaluation/local-analysis.json
```

`verify` checks file hashes, approval and curriculum validation, the production chunker, and the content fingerprint. Reproduce from a byte-preserving checkout. The historical Docker image used for Phase 3 and the registry-side model version are recorded in [FREEZE.json](FREEZE.json). The manifest records the full runtime JSON, the pinned provider, embedding artifact ID prefix, the chunk IDs, and all prompt hashes. The gated runner verifies live versions again when eventually authorized.

Give reviewers the contents of [review/](review/) or the blinded [review package](REVIEWER_PACKAGE.zip). Keep [the analysis key](review-analysis-key.json), raw logs, and configuration metadata with the analysis team until blinded review is complete.

Use independent scored CSVs to produce human and AI-assisted summaries. The CLI requires an explicit `assessment_source` and a reviewer ID on each scored row. The rubric and its applicability rules govern the annotations.

```powershell
uv run --no-sync python evaluation/handover_analysis.py --scores reviewer-one.csv reviewer-two.csv --output evaluation/scored-analysis.json
```

Ordinal means average the available ratings within each answer, then give each answer equal weight. Security requires all available ratings for the answer to pass. `security_pass.mean` is the proportion passing among those assessed. Citation accuracy is represented by the rubric's mean citation-support score on the 0–2 scale. The claim rate pools assessed claim counts across recorded annotations and reports its denominator. The answer-level unsupported-claim rate flags an answer when any annotation identifies an unsupported claim. Phase 3 deltas use paired case IDs when both arms have a rating for the same dimension. Pairwise agreement reports overlap, exact agreement, and quadratic-weighted Cohen's kappa on 0–2 dimensions. Binary kappa uses the two security categories. Kappa is undefined when expected disagreement is zero. Pending measures have zero denominators or null values.

## Reserved held-out execution

Current state is **pending development review and explicit authorization**. The standard service image and evaluation endpoints expose the development split. The standalone runner reads the held-out specifications only after verifying the freeze, approval, real services, and the model preflight.

After explicit owner authorization, record that decision in a separate local JSON file. Include `development_review_complete: true`, `held_out_run_authorized: true`, an `authorization_reference` pointing to the owner's actual decision, and `freeze_sha256` from `handover.py verify`. The handover ships with no authorization record. Use isolated service credentials, a real Gemini key in the environment, and loopback or otherwise isolated URLs for Qdrant and Ollama. Use Qdrant 1.20.2 and the cached Ollama artifact in the manifest. The run rebuilds the dedicated Qdrant collection. Use a fresh output directory and preserve it if the run stops early.

```powershell
uv run --no-sync python evaluation/handover.py held-out --authorization local-held-out-authorization.json --output evaluation/held-out-results
uv run --no-sync python evaluation/handover_analysis.py --held-out-results evaluation/held-out-results --output evaluation/analysis-with-held-out.json
```

The held-out runner uses one pinned Gemini model, real Ollama embeddings, server-mode Qdrant, the frozen synthetic market fixture, and fresh synthetic profiles with memory disabled. It starts model calls at least five seconds apart, applies cooldown when requested, and retries failed cases after the first pass. `attempts.jsonl` and `provider_requests.jsonl` retain unsuccessful attempts. The run also exports the selected answers, citation markers, retrieved excerpts, tool traces, latency, and the first-attempt and retry summary. Keep this output separate from development data and apply the original rubric after the output is locked.

On the Phase 3 Docker host, the existing isolated services can provide the frozen fixtures. Once authorized, provide the three credentials in the shell environment, point `$approval` to the actual approval record, and run from AdvisorService. The files on the read-only service mount include the original reserved dataset, so this procedure is for the research owner.

```powershell
$service = (Get-Location).Path
$approval = (Resolve-Path -LiteralPath 'local-held-out-authorization.json').Path
docker start irp-phase2-qdrant irp-phase2-ollama
docker run --name irp-ro8-held-out --network irp-phase2-evaluation `
  -e GEMINI_API_KEY -e SERVICE_SECRET -e ADMIN_KEY `
  -e QDRANT_URL=http://irp-phase2-qdrant:6333 -e OLLAMA_BASE_URL=http://irp-phase2-ollama:11434 `
  -e PYTHONPATH=/research/src:/research -w /research `
  --mount "type=bind,source=$service,target=/research,readonly" `
  --mount "type=bind,source=$approval,target=/run/held-out-authorization.json,readonly" `
  bca2eee9e7a4 python evaluation/handover.py held-out `
  --authorization /run/held-out-authorization.json --output /tmp/held-out-results
docker cp irp-ro8-held-out:/tmp/held-out-results evaluation/held-out-results
```

Copy the results from the worker before removing it, including partial journals after an interruption.
