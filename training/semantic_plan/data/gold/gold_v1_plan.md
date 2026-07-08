# Gold v1 Labeling Plan

## Objective

Create 150 human-reviewed semantic plan samples as the first serious gold
dataset.

## Milestones

1. Expand `smoke_v1.jsonl` from 10 seed samples to 30 smoke samples.
2. Review the 30 smoke samples for schema and labeling consistency.
3. Expand to 150 gold v1 samples.
4. Split gold v1 into 100 train seed, 25 dev, and 25 test.

## Minimum Coverage for 150 Gold v1

| Category | Minimum Count |
|---|---:|
| normal metric query | 20 |
| dimension/group-by query | 18 |
| single filter | 18 |
| multi-filter | 18 |
| time range | 15 |
| ranking / Top N | 15 |
| trend / wow / mom / yoy | 12 |
| ambiguous clarification | 10 |
| unsupported / chitchat | 8 |
| security risk | 12 |

Categories can overlap.

## Review Policy

All gold samples require:

- human labeling or human confirmation
- `SemanticPlan` validator pass
- no invented physical table or column names
- no SQL in retrieval queries
- non-empty tags
- review status = approved

## Data Sources

Use:

- existing final eval suite questions
- targeted hardening cases
- bad-case analysis documents
- manually written business query variants
- manually written security and ambiguity variants

## Completion Definition

Gold v1 is complete when:

- 150 samples exist
- every sample passes validation
- every sample is human approved
- minimum coverage table is satisfied
- split assignment is documented
