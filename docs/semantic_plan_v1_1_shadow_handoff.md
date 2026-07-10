# Semantic Plan V1.1 Shadow Handoff

## Candidate Adapter

- Run name: semantic-plan-sft-v1-1
- Local archive: training/semantic_plan/artifacts/cloud_results/semantic-plan-sft-v1-1-results.tar.gz
- Local extracted directory: training/semantic_plan/artifacts/cloud_results/semantic-plan-sft-v1-1-results/

## Offline Metrics

| Split | Parse Valid | Schema Valid | Overall |
|---|---:|---:|---:|
| dev_v2 | 0.95 | 0.95 | 0.8478 |
| test_v2 | 0.94 | 0.94 | 0.8280 |

## Known Weak Slices

- risk flag exact accuracy remains low.
- yoy and wow comparison slices need V1.2 hardening.
- single-filter and ambiguity slices need monitoring.
- retrieval_queries field score is lower than overall and must be compared with existing keyword extraction.

## Integration Status

Status: shadow-only candidate.

Not approved for direct runtime decision-making.
