# V4 regression results

| Local verification | Result |
|---|---|
| `.venv/Scripts/python.exe -m pytest -q evaluation/phase4` | 55 passed |
| `.venv/Scripts/python.exe -m pytest -q tests` with `PYTHONPATH=src;.` | 182 passed |
| Protected V3 rejection replay | All 27 hash-matched bodies rejected by the original V3 validator and by the V4 decoder as received. Zero repaired or reused. |
| V4 packet and cohort freeze | 216 development packets, six compatibility responses, 36 corrective responses and 18 independent confirmation responses |
| Human fallback dry check | 216 full reviewer rows and 48 starter rows verified. The pipeline returned 0/47 rated questions with the unfilled template. |
| Full-stage guard without a credential | Refused with the expected prerequisite error. No request. |
| Live smoke compatibility | Groq accepted the nested strict schema and returned a valid numeric pair on the first request. The second request received a daily-quota 429. The live null branch and E029 sentinel remain pending. |

Tests exercise paired counts, nullable assessment, zero values, negative numbers, booleans, missing and unexpected keys, count ordering, IDs, N/A scores, the primary formula and staged gates. The existing suites also exercise provider failures, checkpoint recovery, duplicate detection, attribution and paired statistics. All test ratings are fixtures. No test ratings were written into research results.

[Archived rejection replay](archived_rejection_replay.json) · [Live compatibility smoke test](V4_SMOKE_TEST_REPORT.md)
