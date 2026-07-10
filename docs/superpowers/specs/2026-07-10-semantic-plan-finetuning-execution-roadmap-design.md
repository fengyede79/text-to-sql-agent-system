# Semantic Plan Fine-Tuning Execution Roadmap Design

## Purpose

Re-state the semantic plan fine-tuning project in the order it should actually
be executed.

The earlier design docs correctly describe the target architecture, but the
labels "Step 4 / Step 5 / Step 6" can create confusion because "shadow mode
integration" sounds like it should happen immediately after the scorer, even
though a real shadow integration requires a fine-tuned model artifact to exist
first.

This document separates:

- architecture milestones
- execution order
- current project status
- immediate next step

## Why The Original Ordering Feels Confusing

The prior semantic-plan specs describe this sequence:

1. contract foundation
2. gold data / SFT dataset foundation
3. scorer and baseline
4. model client and shadow mode
5. fine-tuning and fine-tuned evaluation
6. V1.1 retrieval enhancement in `extract_keywords`

Architecturally, that is understandable: the runtime integration surface is
defined before the feature affects the real chain.

Operationally, however, Step 4 contains two different things:

- the runtime scaffold needed for shadow mode
- the actual act of plugging in a fine-tuned model

Those are not the same moment in execution.

If the fine-tuned model does not exist yet, "start Step 4" sounds premature,
because the most visible part of Step 4 — invoking the fine-tuned planner in
shadow mode — cannot happen yet.

## Corrected Execution Roadmap

The execution roadmap should be treated as:

### Phase 1: Semantic Plan Contract

Goal:
Define what a valid semantic plan is.

Includes:

- schema
- parser
- validator
- keyword builder
- fail-closed contract behavior

Status:
Completed.

### Phase 2: Gold Data And Dataset Foundation

Goal:
Define what a correct semantic plan looks like on real queries, and establish
the dataset format, labeling guide, review workflow, and split structure.

Includes:

- gold dataset schema
- labeling guide
- smoke set
- gold v1 working set
- train/dev/test split
- augmented-data policy

Status:
Completed for the first-stage foundation.

Current interpretation:

- first 150-sample-scale foundation is effectively in place
- large-scale augmentation to 1000+ is not yet complete

### Phase 3: Scorer And Baseline

Goal:
Create an offline semantic-plan evaluation loop before any runtime integration
is allowed to influence retrieval.

Includes:

- semantic plan scorer
- eval runner
- baseline fixtures
- baseline reports

Status:
Completed.

### Phase 4: Training Preparation

Goal:
Prepare the project to actually run fine-tuning.

This is the step that should come next in real execution order.

Includes:

- expand augmented SFT data beyond the first gold foundation
- finalize train/dev/test usage policy
- confirm data quality gates and sampling audit rules
- define training input/output format
- define training config, script entrypoint, and artifact layout

Non-goal:
This phase does not require runtime integration yet.

Status:
Not complete.

This is the immediate next step.

### Phase 5: Fine-Tuning

Goal:
Run the first real supervised fine-tuning round for the semantic plan model.

Includes:

- choose base model checkpoint
- build the actual training dataset bundle
- run training
- export a callable model artifact

Status:
Not started.

### Phase 6: Shadow Mode Runtime Integration

Goal:
Integrate the fine-tuned semantic planner into the runtime in a reversible,
non-authoritative way.

Important distinction:
This phase is not "define the idea of shadow mode." It is the point where a
real fine-tuned model artifact is available and can be invoked.

Includes:

- planner client / facade
- strict output validation
- confidence gate
- shadow logging
- fallback behavior
- no retrieval behavior change yet

Status:
Not started.

Precondition:
A callable fine-tuned model must already exist.

### Phase 7: V1.1 Retrieval Enhancement

Goal:
Let validated semantic-plan output affect `extract_keywords` in the real chain.

Includes:

- `retrieval_queries`
- semantic metrics
- semantic dimensions
- semantic filter texts
- merge with jieba keywords and raw query

Status:
Not started.

Preconditions:

- a fine-tuned model exists
- shadow evaluation is acceptable
- runtime tail and retrieval-entry observability are sufficient

## Current Project Status

The project should currently be described as:

```text
contract foundation: done
dataset foundation: done (first-stage)
scorer + baseline: done
training preparation: next
fine-tuning: not started
shadow integration with real fine-tuned model: not started
V1.1 retrieval enhancement: not started
```

More concretely:

- the first-stage gold foundation is already present at roughly the intended
  150-sample scale
- the scorer/baseline loop already exists
- the SQL tail has recently been hardened so later model comparisons are less
  polluted by runtime instability
- the project does not yet have a real fine-tuned semantic-plan model artifact

Therefore, the team should not speak as if shadow invocation of the fine-tuned
planner is already the next executable action.

## Immediate Next Step

The immediate next step is:

**Phase 4: Training Preparation**

That means the project should now focus on:

1. scaling dataset volume beyond the first 150-sample foundation
2. building or approving the first augmented batches
3. locking training format and training config
4. preparing the first actual fine-tuning run

Only after that should the project move into:

- Phase 5 fine-tuning
- Phase 6 real shadow mode integration

## Recommended Language For Future Discussion

To avoid confusion, use this wording:

- Do say: "The next step is training preparation."
- Do say: "Shadow mode integration with the fine-tuned model comes after the
  first training artifact exists."
- Do not say: "We are now directly connecting the fine-tuned model," unless the
  model has actually been trained and exported.

## Deliverable Summary

This roadmap corrects the execution order to:

1. contract
2. dataset foundation
3. scorer/baseline
4. training preparation
5. fine-tuning
6. shadow mode integration with real fine-tuned model
7. V1.1 retrieval enhancement

That is the sequence the project should now use in planning, review, and
复盘 discussions.
