# Phase 4 resumption

**Ready for authorized V1 resumption.** Audit baseline is 75 accepted ratings and 117 attempts. Of the 141 unscored responses, 139 are eligible under the existing three-start limit. The last observed provider response was a daily-quota 429 on December 9 at 14:07:18 local time with a 495-second retry-after. Current account capacity was not probed. Confirm permission and quota before attempting a live run.

| Exhausted review | Recorded sequence | Proposed recovery |
|---|---|---|
| E029 / Phase 2 C / `f02925a3d4d1` | Minute quota, provider JSON rejection, daily quota | One explicitly authorized additional request after quota is available. Two starts were rate-limited, and the previous JSON rejection remains in the journal. |
| E077 / Phase 3 A / `f22b8451a542` | Local invalid rating without detailed diagnostics, then two source-applicability rejections | Leave missing unless an additional V1 attempt is authorized. A V2 test belongs to a separate experimental journal. |

From the AdvisorService directory, use the default `quality_judge.py` command to verify and export offline. Use `--repair-checkpoint` only when verification identifies an interruption. Repair itself cannot contact the provider. It quarantines torn fragments, verifies historical prefixes and records an interrupted outcome or the already committed score. Never manually edit journals or reset counters.

After external execution is authorized and quota is available, use the documented live command with the process environment's Groq credential. The runner honors a recorded daily retry-after and skips accepted and exhausted IDs. Temporary failures back off. A daily limit or a permanent HTTP failure ends the run and keeps the checkpoint.

A separately authorized fourth start requires a local JSON file under `.phase4-private/` containing `authorization_reference` with the owner's actual decision, `evaluator_manifest_sha256` from the current V1 manifest and `review_ids` containing only the named exhausted reviews. Pass its path as `--recovery-authorization` with the authorized live command. The journal retains all previous attempts and records the grant hash. A review with four starts is exhausted even if the same grant file is reused. The grant does not override the quota or validation rules. Do not create an authorization record without the owner's approval.

Future rejected evaluator text is saved with credential redaction in the ignored local `.phase4-private/rejected_outputs.jsonl` file. Keep this file under restricted workspace access and share only redacted aggregate diagnostics. Fragment quarantine files also stay local. Historical failed output bodies were never recorded and cannot be recovered from the journals.

After any authorized execution, regenerate the scores, comparisons, coverage, reports and handover using the reproducibility instructions. Preserve the blinded archive and genuine review files. Hold the 25 reserved questions for their independent approval process. [Reproducibility](REPRODUCIBILITY.md) · [Cost and provider options](EVALUATION_COST_AND_PROVIDER_OPTIONS.md)
