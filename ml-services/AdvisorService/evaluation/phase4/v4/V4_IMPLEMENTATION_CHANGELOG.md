# V4 implementation changelog

- Added `quality_v4_schema.py` with the nullable count object and lossless translation to canonical counts.
- Added `quality_v4.py` with a separate lock, checkpoint, frozen smoke cohort and staged guard. Reuses V3 packets and the common runner.
- Factored out span resolution in `quality_v3_schema.py` and reused the publication functions in `quality_v3_report.py`. Preserved V3 manifests, journals and ZIP on disk.
- Added `test_quality_v4.py` covering count constraints, exact evidence, stage gates and human triad matching. Inherited evaluation tests continue to cover checkpoint recovery, duplicate prevention, attribution and the paired statistics.
- Added `quality_human_analysis.py` for questionnaire-independent, blinded answer-quality analysis with same-reviewer paired triads.
