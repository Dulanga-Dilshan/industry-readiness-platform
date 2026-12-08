# AdvisorService RO8 final technical handover

## Frozen component

| Item | Frozen value |
|---|---|
| Knowledge base | 55 approved documents across nine categories |
| Chunk index | 74 chunks, fingerprint `a38fcbce19b468bd` |
| Curriculum | University of Vavuniya BICT Honours 2020/2021, 50 modules, eight semesters, 135 listed credits |
| Competency evidence | Provisional handbook mapping with 126 original labels, 17 labels aligned to 16 canonical market skills |
| Chat model | `gemini-3.1-flash-lite`, catalog version `3.1-flash-lite-05-2026`, pinned with cross-model fallback disabled for evaluation |
| Primary writer | Temperature 0.2, maximum output 900 tokens |
| Embeddings and vector store | Ollama `nomic-embed-text`, 768 dimensions, and Qdrant 1.20.2 in server mode |
| Experimental controls | Fresh sessions, memory writes disabled, answer-cache bypass, web disabled, fixed synthetic market fixture |

The research freeze records checksums for the corpus, curriculum, evaluation specifications, runtime source and lockfile, prompts, tool contracts, and evaluation runner. The Phase 3 configuration and index were checked against the frozen files. The developer-facing REST, SSE, and gRPC contracts continue to use the existing architecture. The handover adds offline verification, a guarded research entrypoint, and analysis tooling. [Freeze manifest](FREEZE.json) · [Research evidence](../../RESEARCH_EVIDENCE.md)

## Verification and operating boundaries

The accepted Phase 2 run verified the Docker build and Qdrant server with the approved corpus and recorded tool behavior across all eight semesters. Phase 3 used the same 74-chunk corpus and a pinned model. The final preparation checked the current working files, replayed recoverable Phase 2 evidence against the supplied local fixture, and passed 182 software tests. Offline checks also covered the authorization guard, synthetic profile cleanup, and score analysis. A new live service run remains part of the authorized held-out procedure. The local Docker daemon was unavailable during handover preparation.

Hosted model availability and backend serving artifacts can change. The gate checks the published catalog version, embedding digest prefix, Qdrant version, and rebuilt index before any held-out cases are read for execution. The provider does not expose a cryptographic hash of the served language-model weights. The research index and curriculum validation describe the available data and software behavior. Independent academic validation of the provisional mapping remains pending. [Reproducibility and authorization procedure](REPRODUCIBILITY.md)
