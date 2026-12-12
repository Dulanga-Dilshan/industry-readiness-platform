# AdvisorService context and retrieval audit

## Request ownership and academic eligibility

The platform backend authenticates every question, reads the account's profile from PostgreSQL, and sends the current profile over gRPC. Browser payloads supply question text and an optional session ID. A browser-supplied identity, profile, or programme ID has no effect on these routes. AdvisorService also rejects a gRPC request whose profile identity conflicts with its user ID. The service-to-service REST and gRPC interfaces trust callers holding the configured service credential.

Previously, the backend associated every account with the packaged University of Vavuniya programme. Registration and Profile now handle Vavuniya, another university, and independent learners. Technological Studies uses separate year and semester controls. The backend derives the programme and curriculum version from the saved faculty selection. An existing account with only a legacy semester uses general guidance until it saves a supported affiliation. Other universities, other Vavuniya faculties, and learners without an institution can save a career preference and receive general career, technical, and market guidance.

The affiliation is self-reported. The programme and version are validated against the packaged mapping. Academic eligibility does not imply university-confirmed enrolment or that a learner belongs to the mapped intake. The three faculty names follow the university's programme listing. [University of Vavuniya degree programmes](https://www.vau.ac.lk/degree-programmes/)

## Retrieval, attribution, and fallback

The previous knowledge path used the weak hybrid retrieval flag as its web fallback trigger. Hybrid rank measures how well a document matches the search query. A relevant excerpt can leave the question unanswered.

The current path assesses the returned excerpts separately. It distinguishes sufficient, insufficient, unrelated, missing, and unavailable evidence. It recognizes simple definitions when the topic and question details are covered. For ambiguous evidence it can use a single model check capped at three seconds, sharing the request budget and reserving a writer call. Empty or unsuitable internal evidence triggers web search across all profile types. Explicit search requests and current technical questions can use web search with internal evidence already available.

Technical searches prefer the configured general-search provider and documentation links. Providers returning unusable results yield to the next available provider within the request deadline. The final response notes whether the search returned no usable evidence or was unavailable. Evidence labels distinguish the approved knowledge base, web, market tools, and curriculum. The writer can explain established technical concepts when external verification is unavailable and must qualify unverifiable current, market, or institution-specific details. A final rule checks citation markers and corrects common phrases that incorrectly attribute evidence to the user.

Outside the supported curriculum, the hybrid index excludes curriculum chunks and the institution-specific semester recommendations from both retrieval branches. The curriculum progress and skill-gap routes require an eligible profile. For a bare “What is uv?”, recent user messages can establish the Python context. If they do not, the advisor asks which meaning the learner intends.

## User isolation and storage

| Boundary | Control |
|---|---|
| Profile ownership | The authenticated account selects the backend profile and the fresh gRPC context takes precedence over the profile cache. |
| Recent turns | Redis keys include user ID, session ID, and a fingerprint of the current profile context. The last six turns use a two-hour TTL. A profile change stops the current scope from replaying turns from a different context. |
| Browser state | The profile store discards stale asynchronous results after sign-out or account change. Browser transcripts remain under per-account local storage keys. Account switches cancel the old stream. |
| User memory | Vector lookup uses the server's user ID. The platform currently sends memory consent disabled. |
| Shared semantic cache | Personalized, context-dependent, public-web, and current-information requests bypass the cache. Eligible entries require sufficient internal knowledge. The namespace includes the prompt and retrieval versions. |
| Public search | Searches use the current question without profile fields, identifiers, or conversation history attached. Checks block recognized identifiers and matching private profile text. |
| Model routing | Saved profile context and recognized personal text require a provider marked `personal_data_ok`. If none is eligible, saved details can be omitted. A recognized private question requires an eligible provider. |

Privacy checks are pattern-based and cannot recognize every name, third-party identifier, or paraphrase. Browser-local data remains accessible to someone who controls the same browser storage. Web source ranking is heuristic, and official status and claim support depend on the actual evidence. The answer remains streamed, so a final correction can replace an earlier draft.

## Durable chat and memory

The existing platform provides browser-local transcripts and ephemeral Redis context. AdvisorService has profile storage, memory extraction, vector search, and deletion infrastructure. A durable cross-device workflow would require user-owned conversation storage, explicit consent for memory extraction and use, retention and deletion rules, an approved model and embedding policy, and tests for export, erasure, and account switches. The current platform integration leaves consent disabled.

## Research comparability

The system and writer prompts moved from version 1 to version 2. Evidence filtering, provider order, profile routing, and the cache namespace changed. Historical evaluations apply to their recorded system configuration. Historical responses, datasets, scoring, and reports were preserved. The paused quality evaluation and reserved held-out set were left untouched.
