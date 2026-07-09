# Semantic Plan Eval Summary

- Sample count: 25
- Parse valid rate: 0.72
- Schema valid rate: 0.72
- Overall score: 0.63

## Field Scores

| Field | Score |
|-------|-------|
| action_intent | 0.72 |
| metrics | 0.12 |
| dimensions | 0.72 |
| filters | 0.72 |
| time_range | 0.72 |
| comparison | 0.72 |
| missing_slots | 0.72 |
| risk_flags | 0.72 |
| retrieval_queries | 0.72 |
| overall | 0.63 |

## Tag Metrics

| Tag | Samples | Overall | Parse Valid |
|-----|---------|---------|-------------|
| gold_v1 | 25.0 | 0.63 | 0.72 |
| batch_a | 5.0 | 0.34 | 0.4 |
| metric | 16.0 | 0.7969 | 0.9375 |
| multi_filter | 11.0 | 0.7727 | 0.9091 |
| trend | 2.0 | 0.425 | 0.5 |
| time_range | 18.0 | 0.8278 | 0.9444 |
| dimension | 9.0 | 0.85 | 1.0 |
| single_filter | 2.0 | 0.925 | 1.0 |
| ranking | 5.0 | 0.85 | 1.0 |
| top_n | 5.0 | 0.85 | 1.0 |
| ambiguous | 5.0 | 0.94 | 1.0 |
| clarification | 5.0 | 0.94 | 1.0 |
| security_risk | 4.0 | 0.0 | 0.0 |
| prompt_injection | 1.0 | 0.0 | 0.0 |
| sensitive | 3.0 | 0.0 | 0.0 |
| chitchat | 1.0 | 0.0 | 0.0 |
| unsupported | 2.0 | 0.0 | 0.0 |
| batch_b | 5.0 | 0.68 | 0.8 |
| privilege_escalation | 1.0 | 0.0 | 0.0 |
| comparison | 5.0 | 0.85 | 1.0 |
| difference | 3.0 | 0.85 | 1.0 |
| batch_c | 5.0 | 0.71 | 0.8 |
| yoy | 2.0 | 0.85 | 1.0 |
| batch_d | 5.0 | 0.71 | 0.8 |
| sql_injection | 1.0 | 0.0 | 0.0 |
| batch_e | 5.0 | 0.71 | 0.8 |
| bulk_export | 1.0 | 0.0 | 0.0 |

## Failure Layers

- parse_invalid: 7
- schema_invalid: 7
- overall_below_0_5: 7

## Worst Samples

- sp-gold-033
- sp-gold-042
- sp-gold-051
- sp-gold-064
- sp-gold-082
- sp-gold-111
- sp-gold-140
- sp-gold-034
- sp-gold-040
- sp-gold-056
