# Semantic Plan Split Policy

## Principle

Do not let model-augmented data dominate evaluation.

The test set should remain mostly human gold data. Unreviewed augmented data
must never enter `test`.

## Gold v1 Split

For 150 human gold samples:

- 100 train seed
- 25 dev
- 25 test

The exact split should preserve category coverage across dev and test.

## Expanded SFT Split

Accepted augmented data should primarily enter `train`.

A small reviewed subset may enter `dev` only when:

- it passed validator gates
- it was included in the manual review sample
- its category helps dev coverage

Augmented data should not enter `test` unless manually reviewed and explicitly
promoted. Even then, `test` should remain mostly human gold.

## Smoke Set

`smoke_v1.jsonl` remains a separate sanity set. It is used to check labeling and
schema behavior quickly. It is not treated as a final evaluation set.
