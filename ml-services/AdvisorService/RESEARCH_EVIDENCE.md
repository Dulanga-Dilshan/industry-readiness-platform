# Evidence register
Sources: PROJECT_HANDOVER_UPDATED.md sections 1, historical job analysis and 9; three cleaned student CSVs (83/88/90); Industry_Supervisor_Survey_Cleaned.csv (20); curriculum_with_practical_skills(1).yaml; AdvisorService README.md; original knowledge_base.zip. Student and industry tables recomputed from cleaned files; 5 capped at 4 for student maturity only; nonnumeric not-learned/not-relevant excluded. Estimated entries cannot be identified. Academic responses pending. Historical job figures are handover-reported, not independently verified. No raw participant records included. Technical learning guidance is proposed, not survey evidence.

## Integration review

The update package contains the Markdown evidence and evaluation specifications. The source CSVs, original curriculum mapping YAML, and handover are required for independent verification. The review cross-checked the reported supervisor totals against cluster counts and rounded means. The supplied semester list contains 50 distinct modules and 135 listed credits, with 28 modules carrying mapped skills. The runtime curriculum validates against its glossary but is an example program with five modules. An exact case-insensitive comparison found 112 of 126 distinct handbook skill labels absent from that glossary. The handbook mapping remains provisional.

The owner authorized indexing for development and RAG evaluation after review. The content review left four documents in draft.

| Document | Reason |
|---|---|
| `faq-general` | Retains an explicit research-verification note on certification guidance. |
| `faq-platform-usage` | Contains an unresolved demand-dashboard placeholder. |
| `tool-docker` | Retains an unverified claim about frequency in job postings. |
| `tool-postman` | Retains an unverified claim about which roles mention Postman in job postings. |

## Phase 2 review

The owner supplied the University of Vavuniya BICT Honours 2020/2021 runtime YAML. All 50 module codes, names, credits, and semester placements agree with the handbook-derived semester coverage document. The integration retained the supplied topics, levels, clusters, and optional flags. All 126 original skill labels remain attached to their source modules. This cross-check establishes consistency across the supplied files. Academic review of the competency mapping remains pending.

The market mapping recognizes 17 handbook labels as 16 canonical skills. It uses existing exact matches and five reviewed aliases. HTML and CSS share the classifier's HTML/CSS label. Automated Testing maps to Test Automation. VLAN maps to Routing & Switching in the module whose supplied coverage explicitly includes routing and switching. The `reactnative` spelling maps to React Native. The other 109 labels remain as handbook evidence. Examples include Data Warehousing and Neural Networks, whose broader classifier groups would overstate coverage if taken as equivalent. See the [scraper classifier](../Scraper/src/classifier/skills.py) and the [runtime mapping](curriculum/curriculum.yaml).

The four draft documents passed the second review and were approved for development and RAG evaluation. The certification FAQ now directs students to individual requirements. The platform FAQ was checked against the frontend. The Docker and Postman guides removed posting-frequency claims and cite their primary documentation. [Market performance](../../frontend/src/routes/market-performance/+page.svelte) · [Job board](../../frontend/src/routes/jobs/+page.svelte) · [Docker container guide](https://docs.docker.com/learn/content/what-is-a-container/) · [Postman request guide](https://learning.postman.com/docs/use/send-requests/create-requests/request-basics/)
