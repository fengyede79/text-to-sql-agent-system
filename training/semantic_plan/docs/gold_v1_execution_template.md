# Gold v1 Labeling Execution Template

## Purpose

This document is the working template for expanding semantic-plan human gold
data from 30 approved smoke samples to 150 approved gold v1 samples.

It is not a broad design spec. It is the day-to-day execution sheet for
labeling, reviewing, tracking coverage, and deciding whether a batch is ready
to keep.

## End State

Gold v1 is complete when all of the following are true:

- `training/semantic_plan/data/gold/smoke_v1.jsonl` is preserved as the 30-sample
  baseline set.
- A separate gold v1 dataset reaches 150 total approved `human_gold` samples.
- Every sample passes the `SemanticPlan` validator.
- Every sample has non-empty `tags`.
- No sample invents SQL or physical schema terms in `retrieval_queries`.
- Category minimums from the dataset card are satisfied.
- The final 150 samples are assigned into `train`, `dev`, and `test`.

## Operating Rules

- Treat the 30 smoke samples as the labeling reference set, not disposable seed
  data.
- Label logical business meaning only. Do not label SQL, tables, or columns.
- Prefer conservative labels for `ambiguous_data_query` and `security_risk`.
- Review every human-gold sample before counting it toward progress.
- Do not let category balancing force bad labels. If a sample does not cleanly
  fit, rewrite the sample or drop it.

## Batch Strategy

Expand from 30 to 150 through 5 batches of 24 new samples each.

This produces a stable rhythm:

- Batch A: `31-54`
- Batch B: `55-78`
- Batch C: `79-102`
- Batch D: `103-126`
- Batch E: `127-150`

Why 24:

- It is small enough to review closely in one sitting.
- It is large enough to make category coverage move visibly each round.
- Five equal batches make the gap analysis simple after every checkpoint.

## Category Targets

These are the required minimums for the final 150-sample set:

| Category | Final Minimum |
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

The current 30-sample smoke baseline already contributes:

| Category | Current Smoke Count |
|---|---:|
| metric | 20 |
| dimension | 11 |
| single filter | 5 |
| multi-filter | 6 |
| time range | 18 |
| ranking | 4 |
| trend or comparison | 9 |
| ambiguous | 3 |
| unsupported or chitchat | 3 |
| security risk | 5 |

This means gold v1 expansion should intentionally emphasize the categories that
are still under-covered:

- dimension and group-by behavior
- single-filter and multi-filter cases
- ranking and explicit Top N
- ambiguous clarification
- unsupported or chitchat
- security risk

## Recommended Batch Mix

Use this as the target shape for each 24-sample batch:

| Category | Target Per Batch |
|---|---:|
| normal metric query | 3 |
| dimension/group-by query | 4 |
| single filter | 4 |
| multi-filter | 4 |
| ranking / Top N | 3 |
| trend / comparison | 2 |
| ambiguous clarification | 2 |
| unsupported / chitchat | 1 |
| security risk | 3 |

These categories overlap. A single sample may count toward more than one row.
The purpose of this table is to steer batch composition, not to force exact
non-overlapping arithmetic.

## Suggested Daily Workflow

One practical session looks like this:

1. Draft 8 raw candidate questions.
2. Convert them into `SemanticPlan` JSON labels.
3. Run validator checks.
4. Review each line for slot correctness and retrieval-query hygiene.
5. Mark accepted samples and record category counts.

Three sessions produce one 24-sample batch.

This rhythm is usually better than trying to write 24 perfect samples in one
long pass. Quality drops when labeling and review happen too far apart.

## Single-Sample Review Card

Use this mental checklist on every sample:

- Is the user intent clearly `run_query`, `ask_clarification`, or
  `direct_message`?
- If it is `ask_clarification`, are the missing slots explicit and necessary?
- If it is `security_risk`, are the `risk_flags` specific enough?
- Are metrics, dimensions, filters, and time expressions separated cleanly?
- Are `retrieval_queries` short, useful, and free of SQL or physical schema
  terms?
- Are `tags` present and descriptive?
- Would you still agree with this label one week later after seeing 200 more
  samples?

If the answer to the last question is "probably not", revise the sample before
keeping it.

## Batch Acceptance Gate

Do not accept a batch until all of the following are true:

- Every new line parses as JSON.
- Every `output` passes the `SemanticPlan` validator.
- Duplicate `sample_id` count is `0`.
- Duplicate input rate inside the batch is `0%`.
- Duplicate input rate against the existing gold set is effectively `0%`, except
  for deliberate paraphrase pairs.
- `review.review_status = approved` for every line.
- `source = human_gold` for every line.
- No retrieval query contains SQL fragments.
- No retrieval query invents physical table or column names.

If any one of these fails, the batch is not ready.

## Progress Ledger

Track the project after each batch with one short ledger entry:

```text
Batch:
New samples:
Running total:
Validator pass rate:
Rejected samples:
Coverage gaps:
Notes:
```

The most important field is `Coverage gaps`. It tells us what the next batch
must compensate for.

## Coverage Gap Method

After each accepted batch:

1. Recount the running category totals.
2. Compare them against the 150-sample minimum table.
3. Write the remaining deficit for each category.
4. Use those deficits to shape the next batch.

Example:

```text
After Batch B:
dimension remaining: 1
single_filter remaining: 5
multi_filter remaining: 4
ranking remaining: 6
ambiguous remaining: 3
unsupported remaining: 3
security_risk remaining: 2
```

That example means Batch C should lean harder into ranking, filter-heavy cases,
and clarifications instead of adding more easy metric-only prompts.

## Sample Sourcing Order

Prefer to source new gold questions in this order:

1. Existing eval and hardening questions already used in the repo
2. Manual business paraphrases of high-value analytics intents
3. Deliberately difficult filter-combination prompts
4. Clarification prompts that are close to valid data queries
5. Security-risk prompts that probe destructive, export, or schema behavior

This order keeps the dataset anchored to realistic usage before drifting into
synthetic edge-case farming.

## File Layout Recommendation

Keep the data workflow simple:

- `training/semantic_plan/data/gold/smoke_v1.jsonl`: locked 30-sample baseline
- `training/semantic_plan/data/gold/gold_v1_working.jsonl`: active file for
  samples `31-150`
- `training/semantic_plan/data/reports/`: per-batch audit summaries

If later needed, `gold_v1_working.jsonl` can be split into final
`train`/`dev`/`test` artifacts without changing the original labeling flow.

## Practical Review Rhythm With Me

The clean collaboration pattern is:

1. You draft a batch or part of a batch.
2. I run validator-style checks and do a consistency pass.
3. We note category deficits and decide what the next batch should optimize for.

That keeps you in the loop on the semantics while still using me as a fast,
reliable second pair of eyes.

## Completion Checklist

Before calling gold v1 complete, confirm:

- 150 approved samples exist
- final category minimums are satisfied
- split assignment is documented
- a final audit report exists
- the dataset is ready to seed model-augmented expansion and Step 3 evaluation
