# Semantic Plan Dataset Card

## Dataset Purpose

This dataset supports supervised fine-tuning of a local 1.7B semantic planning
model for a controlled Text-to-SQL Agent.

The model learns to convert natural-language business questions into validated
logical `SemanticPlan` objects. It does not learn to generate SQL.

## Data Tracks

### Human Gold

Human gold data is the correctness standard.

Milestones:

- 30 smoke gold samples
- 150 gold v1 samples
- 300 gold samples if time allows

Gold data is used for:

- labeling standard
- few-shot seed examples
- dev/test split
- model-augmented data review reference

### Model-Augmented SFT

Augmented data is used for scale.

Expected growth:

- first expansion: 800-1000 samples
- second expansion: 1500-2000 samples
- final size determined by evaluation quality

Only accepted and reviewed batches enter training data.

## Required Quality Gates

All samples:

- `SemanticPlan` validator pass rate = 100%
- duplicate input rate <= 5%
- no SQL fragments in `retrieval_queries`
- no invented physical table or column names
- non-empty tags

Human gold:

- 100% manual labeling or confirmation
- 100% review required
- target pass rate = 100%

Model-augmented:

- default manual sample rate >= 30%
- target sampled pass rate = 100%
- hard sampled pass threshold >= 95%
- batch rejected or regenerated if sampled pass rate < 95%

High-risk categories:

- security_risk: 100% human review
- ambiguous: 100% human review
- unsupported: at least 50% human review; 100% preferred for early batches
- multi_filter: 30-50% human review

## Category Requirements

For 150 gold v1, minimum coverage:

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

For expanded SFT:

- filter + multi-filter combined >= 25%
- time-related samples >= 10%
- ranking / Top N >= 8%
- trend / comparison >= 8%
- ambiguous + unsupported + security combined >= 12%
- security risk alone >= 5%

## Limitations

This dataset labels logical semantic slots only. It does not label physical
database fields, SQL expressions, or final SQL.

This dataset does not prove end-to-end Text-to-SQL quality by itself. It must be
paired with Step 3 plan-level scoring and later chain-level evaluation.
