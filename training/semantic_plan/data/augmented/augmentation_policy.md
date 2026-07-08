# Semantic Plan Augmentation Policy

## Purpose

Model-augmented data provides training scale. It must not replace human gold
data as the correctness standard.

## Scale Targets

- First expansion: 800-1000 accepted samples
- Second expansion: 1500-2000 accepted samples
- Final size: determined by evaluation quality, not fixed upfront

## Generation Methods

Use a mixed strategy:

1. Template expansion from human gold patterns.
2. Slot-combination generation for metrics, dimensions, filters, and time.
3. Model-assisted paraphrasing for language variety.
4. Bad-case variation for safety, ambiguity, and filter binding.

## Required Proportions

Accepted augmented data should satisfy:

- filter + multi-filter combined >= 25%
- time-related samples >= 10%
- ranking / Top N >= 8%
- trend / comparison >= 8%
- ambiguous + unsupported + security combined >= 12%
- security risk alone >= 5%

## Quality Gates

Every batch must pass:

- validator pass rate = 100%
- duplicate input rate <= 5%
- default manual sample rate >= 30%
- target sampled pass rate = 100%
- hard sampled pass threshold >= 95%

High-risk review:

- security_risk: 100% human review
- ambiguous: 100% human review
- unsupported: at least 50% human review
- multi_filter: 30-50% human review

## Rejection Rules

Reject or regenerate a batch when:

- sampled pass rate < 95%
- a systematic labeling error is found
- SQL or physical schema terms leak into retrieval queries
- action/intent boundaries are inconsistent
- category distribution misses required proportions

## Accepted Data Use

Accepted augmented data primarily enters `train`.

Do not put unreviewed augmented data into `dev` or `test`.
