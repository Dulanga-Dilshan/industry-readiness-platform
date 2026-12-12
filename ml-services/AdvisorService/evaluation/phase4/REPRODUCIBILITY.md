# Phase 4 reproducibility

Run from AdvisorService with its locked Python environment. Existing development inputs and run journals belong in their original paths. The scripts verify the accepted freeze before mapping responses. The new instrument is IRP-AQ-1 and the judge prompt is IRP-AQ-judge-1. The manifests record SHA-256 values for the prompt, rubric, input packets, dataset files, frozen runtime and raw evaluation artifacts. The review sample, judge order, and bootstrap each use seed 20261209. The judge receives synthetic development material. Configuration labels, run names and provider identities are withheld from its packets.

For a native Windows checkout running the standalone freeze verifier with the virtual environment interpreter, set `$env:PYTHONPATH = 'src;.'` before `.venv/Scripts/python.exe evaluation/handover.py verify`. The two entries make the service package and mock backend importable. This verifier requires only local files.

```powershell
.venv/Scripts/python.exe evaluation/phase4/quality_data.py
.venv/Scripts/python.exe evaluation/phase4/quality_judge.py
.venv/Scripts/python.exe -m pytest -q evaluation/phase4/test_quality_evaluation.py
.venv/Scripts/python.exe evaluation/phase4/quality_analysis.py
```

The default judge command checks packets and emits CSV status without a provider request. Resume live scoring only with a confirmed free account and a process environment containing GROQ_API_KEY. Do not put the key in command arguments or package files.

```powershell
.venv/Scripts/python.exe evaluation/phase4/quality_judge.py --free-account-confirmed --interval 20.5 --max-minutes 65
.venv/Scripts/python.exe evaluation/phase4/quality_analysis.py --figures
.venv/Scripts/python.exe evaluation/phase4/quality_analysis.py --human reviewer-one.csv reviewer-two.csv
```

Keep the original manifest and JSONL journals in place when resuming. Scores already accepted by schema and excerpt validation are skipped. Each item has at most three attempts. Invalid outputs and exhausted or unattempted items retain blank scores. A trailing incomplete record is removed on recovery and the removal is journaled. Use a single scoring process for this checkpoint directory. Current run records include HTTP outcomes, elapsed time, request IDs where available, and provider model fingerprints when supplied.

The resumed analysis checks the original 74 ratings and 114 attempt records against the journal prefixes recorded in `resume_checkpoint.json`. The evaluator journals any numeric Groq retry-after interval and stops on a daily-quota response. The existing attempt limit counts requests at start, including rate-limited requests. Wait for the quota to become available before resuming eligible items. Cases at the attempt limit retain missing scores. The report groups local validation and provider JSON errors separately from quota responses.

The source audit also fences the 75-rating and 117-request snapshot with `audit_checkpoint.json`. The offline repair command adds `--repair-checkpoint` and uses no provider credential. A detached writer lock blocks concurrent judging or archive publication. Recovery fragments and redacted rejected outputs remain in the ignored private directory. The optional fourth-start grant requires explicit authorization and preserves the original attempt history. [Resumption and authorization](EVALUATION_RESUMPTION_PLAN.md)

The frozen evaluator configuration is Groq GPT-OSS 120B, low reasoning effort, temperature 0 and a 2,200 completion-token cap. This is independent of the Phase 3 generator and distinct from the smaller GPT-OSS checkpoint used in some Phase 2 runs. The hosted evaluator’s served build fingerprint may vary. The first-pass estimate uses byte-based conservative input estimates and developer reference rates. The free-account constraint took precedence over the paid estimate. There was no regeneration of AdvisorService responses. [Groq model and developer-plan reference](https://console.groq.com/docs/models)

For statistics, use question-level complete triads for tie-corrected Friedman with the chi-square approximation and at least ten triads. Pairwise Wilcoxon uses the exact conditional sign-permutation distribution over midranks, drops zero differences, and reports rank-biserial correlation. Holm covers the three primary contrasts with available tests. Percentile CIs use 10,000 bootstrap draws of question-level differences. Pairwise and triad denominators can differ. Treat incomplete-case estimates and small samples as exploratory and inspect missingness by arm. Phase 2 is descriptive and separate. The critical gate includes critical flags and recorded binary safety failures. The judge’s critical claims need genuine review.

The signed-rank test assumes the paired differences are symmetric under the null. Explicit sign permutations account for ties in absolute differences. The Friedman statistic uses a large-sample reference distribution and requires cautious interpretation with three conditions. [NIST signed-rank method](https://www.itl.nist.gov/div898/software/dataplot/refman1/auxillar/signrank.htm) · [SciPy reference on ties and permutations](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.wilcoxon.html)

Figure generation uses Matplotlib with an optional isolated installation. The publication exports include vector PDF and 300 dpi PNG. Peer review still requires the answer-quality scale and blinded datasets in the reviewer folder. The protected mapping is intended for analysis only. A paired quality plot appears only when at least one complete triad is available. Missing values produce blank cells and explicit counts. JSONL raw results and request logs are preserved separately from derived tables.

After the live judge stops, rebuild the figure and archive snapshot from the journals:

```powershell
uv pip install --target .venv/phase4-deps 'matplotlib==3.11.2' 'numpy==2.5.5'
$env:PYTHONPATH = '.venv/phase4-deps'
$env:MPLBACKEND = 'Agg'
.venv/Scripts/python.exe evaluation/phase4/quality_analysis.py --figures
.venv/Scripts/python.exe evaluation/phase4/quality_report.py --frontend-build-status passed
```

The example build status reproduces this snapshot. Supply the observed build status if re-verifying the frontend.

Use the access-controlled repository checkout matching the recorded freeze as the analysis workspace. The handover archive overlays the Phase 4 files and accepted earlier run logs in their repository paths. It omits the reserved question file and runtime assets. Distribute only the separate blinded reviewer archive to independent reviewers.

The frozen application inputs and original 0–2 rubric remain unchanged. Existing comparative operational and retrieval figures can be audited from the two accepted run exports. [Freeze](../handover/FREEZE.json) · [Raw prior runs](../handover/RAW_RUNS.md) · [Phase 4 run manifest](evaluator_manifest.json)
