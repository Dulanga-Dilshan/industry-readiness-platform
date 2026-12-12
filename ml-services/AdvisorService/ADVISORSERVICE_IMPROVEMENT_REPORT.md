# AdvisorService implementation report

## User-facing changes

Registration uses two steps, Study details and Account. The first step presents clickable university and faculty choices, separate year and semester selectors for Technological Studies, and an optional target career cluster. Profile uses the same controls so existing users can update their details.

The backend sends the signed-in account's current context with SSE and WebSocket chat requests. A Technological Studies learner can ask about the supported curriculum without restating the semester. A learner with another or unknown curriculum gets general guidance. A saved career preference can inform either learner's answer when an eligible model is configured.

AdvisorService checks whether internal evidence actually addresses the question, falls back through configured web providers, and distinguishes each source type. General explanations remain available when a current detail cannot be verified. For time-sensitive technical questions, the final check also rejects dotted release numbers absent from the returned web excerpts.

## Files and responsibilities

Paths are relative to the repository root.

| Area | Files |
|---|---|
| Registration, profile, and browser chat state | `frontend/src/routes/(auth)/register/+page.svelte`, `frontend/src/routes/(protected)/profile/+page.svelte`, `frontend/src/lib/components/AcademicFields.svelte`, `frontend/src/lib/academic-profile.ts`, `frontend/src/lib/types.ts`, `frontend/src/lib/profile.svelte.ts`, `frontend/src/lib/chat.svelte.ts` |
| Backend profile validation and migration | `backend/alembic/versions/0006_academic_profile.py`, `backend/src/models/user.py`, `backend/src/schemas/user.py`, `backend/src/schemas/token.py`, `backend/src/api/v1/endpoints/auth.py`, `backend/src/services/auth_service.py`, `backend/src/services/user_service.py` |
| Authenticated streaming and protocol | `backend/src/api/v1/endpoints/advisor.py`, `backend/src/services/advisor_service.py`, `backend/src/services/grpc/advisor_client.py`, `backend/src/proto/advisor.proto`, `backend/src/proto/advisor_pb2.py`, `ml-services/AdvisorService/src/advisor/server/rest/api.py`, `ml-services/AdvisorService/src/advisor/server/grpc_service.py`, `ml-services/AdvisorService/src/advisor/server/proto/advisor.proto`, `ml-services/AdvisorService/src/advisor/server/proto/advisor_pb2.py` |
| Orchestration, evidence, and prompt checks | Under `ml-services/AdvisorService/src/advisor`: `app.py`, `orchestrator.py`, `agents/evidence.py`, `agents/sufficiency.py`, `agents/verifier.py`, `agents/prompts/system_core.md`, `agents/prompts/writer.md`, `safety/redaction.py` |
| Retrieval tools and evaluation compatibility | Under `ml-services/AdvisorService/src/advisor`: `knowledge/bootstrap.py`, `knowledge/tools.py`, `tools/base.py`, `tools/tavily.py`, `tools/web_search.py`, `eval/runner.py`, `eval/controlled.py` |
| Regression coverage | `backend/tests/api/test_advisor.py`, `backend/tests/api/test_auth.py`, `backend/tests/api/test_users.py`, and under `ml-services/AdvisorService/tests`: `test_context_and_retrieval.py`, `test_step6_web.py`, `test_step7_orchestrator.py`, `test_step8_server.py` |
| Architecture and operating details | `backend/README.md`, `ml-services/AdvisorService/README.md`, [context and retrieval audit](ADVISORSERVICE_CONTEXT_AND_RETRIEVAL_AUDIT.md) |

## Verification

| Check | Result |
|---|---|
| Backend `python -m pytest -q -rs --tb=short` | 202 passed. One community test skipped because it requires concurrent database transactions. |
| AdvisorService `python -m pytest -q -rs --tb=short` | 202 passed using deterministic providers and local test infrastructure. |
| Frontend `npm run check` | Zero errors and warnings. |
| Frontend `npm run build` | Production build succeeded. |
| Browser smoke | The registration page rendered locally. Headless Edge timed out before reporting interactive checks, so browser interactions remain unverified. |
| PostgreSQL migration | Upgraded a disposable PostgreSQL database through revision `0006` and verified preservation of a profile created at `0005`. |

Regression cases cover ambiguous and Python-specific uses of “uv”, relevance versus sufficiency, empty and unavailable search, provider fallback, explicit and time-sensitive lookup, valid citations, curriculum access, career personalization, gRPC identity mismatch, profile updates during a conversation, shared cache isolation, and private web inputs. The suites also cover the existing market and curriculum tools.

## Deployment and limitations

Upgrade the backend database to Alembic revision `0006` and deploy the frontend, backend, and AdvisorService together. The runtime index and curriculum data require no changes for this release. To use a saved academic or career profile in generated answers, configure an eligible model in the active tier. Technical web fallback works with the configured providers. When public search is unavailable, the advisor can still answer established technical questions with a verification limitation.

Verification covered the build, automated suites, and a disposable database. Live model and search behavior depends on the deployment configuration and was outside this verification. The profile reflects the learner's declaration. The evidence checks and personal-text screening are bounded heuristics. The [audit](ADVISORSERVICE_CONTEXT_AND_RETRIEVAL_AUDIT.md) documents the current conversation storage and the work needed for durable memory.

Historical research outputs were preserved. The paused quality evaluation and the reserved held-out set were left untouched. Future measurements of this configuration should use the updated prompt versions and retrieval rules in their run manifest.
