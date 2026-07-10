# Semantic Plan Training Preparation Design

## Purpose

Define the preparation phase that must happen before the first real semantic
plan fine-tuning run.

This phase exists because the project has already completed:

- the `SemanticPlan` contract
- the gold/SFT dataset foundation
- the plan-level scorer and baseline

but does not yet have:

- a training-ready dataset bundle at the intended scale
- a locked training input/output format
- a concrete training configuration contract
- a clear artifact layout for the first fine-tuning run

This phase is the bridge between "we have data and scoring" and "we can launch
training on purpose."

## Position In The Roadmap

This is **Phase 4: Training Preparation** in the corrected execution roadmap.

It comes after:

1. contract foundation
2. dataset foundation
3. scorer and baseline

It comes before:

5. fine-tuning
6. shadow mode integration with a real fine-tuned model
7. V1.1 retrieval enhancement in `extract_keywords`

## Current Project Status

The repository already contains:

- a first-stage gold foundation at roughly the intended 150-sample scale
- train/dev/test seed splits
- labeling and augmentation guidance
- a plan-level scorer and baseline fixtures

The repository does **not** yet contain:

- an accepted augmented training pool at 1000+ scale
- a locked training manifest for a real run
- a formal training config contract
- a stable output directory convention for checkpoints, exported adapters, and
  training metadata

Therefore the next step is not "integrate the fine-tuned model." The next step
is "prepare the project to create the first fine-tuned model artifact."

## Goal

Produce a training-ready preparation layer for the first semantic-plan SFT run.

At the end of this phase, the project should be able to say:

```text
we know exactly which data enters training
we know how that data is shaped
we know which config drives the run
we know where the run outputs will live
we can start training without inventing conventions mid-flight
```

## Scope

In scope:

- expanding the accepted SFT data pool beyond the first gold foundation
- defining the accepted training dataset bundle format
- defining train/dev/test dataset usage rules
- defining training config fields and storage location
- defining artifact output layout for the first run
- defining pre-training quality gates and go/no-go checks
- defining the run manifest needed for reproducibility

Out of scope:

- executing the actual fine-tuning job
- runtime model client integration
- shadow mode invocation
- `extract_keywords` integration
- retrieval/ranking changes
- SQL chain changes
- changing the `SemanticPlan` schema itself

## Design Principles

### 1. Gold remains the correctness anchor

Human-reviewed gold data is the reference standard.

Augmented data provides scale, not authority. The preparation phase must not
flatten the distinction between:

- human gold
- accepted augmented SFT data
- unreviewed or rejected generated data

### 2. Accepted data only

Only reviewed and accepted samples may enter the training bundle.

This phase must not create a workflow where "whatever was generated" quietly
flows into training.

### 3. Reproducibility over convenience

A training run must be reproducible from:

- a dataset manifest
- a training config
- a run identifier

The project should not rely on "latest file in a folder" or manually remembered
dataset mixes.

### 4. Conservative first run

The first real training run should optimize for learning whether the pipeline is
healthy, not for maximizing scale at any cost.

That means:

- clean accepted data
- explicit split rules
- explicit config
- inspectable outputs

### 5. No fake completion

This phase should not pretend that training has started just because a config
file exists. The deliverable is training readiness, not training success.

## Deliverables

This phase should produce five concrete deliverables.

### A. Accepted Training Data Bundle

A training-ready dataset bundle that combines:

- gold train data
- accepted augmented train data
- stable dev set
- stable test set

The bundle should have a manifest that answers:

- which files were used
- how many samples came from each source
- which review status was required
- when the bundle was created

### B. Training Format Contract

A formal contract for the training record shape.

This contract should define:

- one sample per JSONL line
- which fields are kept in the training source record
- how each sample is rendered into the model’s supervised input/output format
- whether any auxiliary metadata is excluded from the actual training text

### C. Training Config Contract

A config file or config schema that defines the first run’s required knobs.

This should include at minimum:

- base model identifier
- max sequence length
- batch size / gradient accumulation
- learning rate
- epoch count or max steps
- eval cadence
- save cadence
- output directory
- random seed

### D. Artifact Layout Contract

A stable directory layout for run outputs.

This should cover:

- run manifests
- resolved training config
- dataset manifest
- checkpoints
- exported adapter or model artifact
- training metrics
- evaluation summaries

### E. Pre-Run Gate

A deterministic checklist that decides whether the first run is allowed to
start.

This is the go/no-go boundary between preparation and actual training.

## Data Preparation Design

### Existing Foundation

The current data foundation should be treated as:

- first-stage gold foundation: effectively complete
- split seed: complete
- augmentation policy: defined
- large accepted augmented pool: not complete

### Immediate data target

This phase should not require the final 1500-2000 accepted sample scale before
the first training run is allowed.

Instead it should define two thresholds:

#### Threshold 1: First training-ready pool

The first training-ready bundle should target:

```text
accepted total training pool: ~800-1000 samples
```

This should include:

- gold train seed
- accepted augmented batches

This threshold is enough for the first meaningful run.

#### Threshold 2: Expansion pool

Later expansion can target:

```text
accepted total training pool: ~1500-2000 samples
```

That belongs to later iteration, not as a blocker for the very first run.

### Accepted sources

Allowed sources for the first training bundle:

- approved gold data
- approved augmented batches

Not allowed:

- raw generated augmentation output without review
- rejected batches
- dev/test data copied into train

### Split policy

This phase should lock the rule:

- `train`: gold train seed + accepted augmented data
- `dev`: human-reviewed stable dev only
- `test`: human-reviewed stable test only

No augmented data should enter `dev` or `test` in this phase.

### Quality gates

The existing dataset quality rules remain in force and must be made operational
as a pre-training requirement:

- validator pass rate = 100%
- duplicate input rate <= 5%
- no SQL fragments in `retrieval_queries`
- no invented physical schema names
- sampled augmented pass rate >= 95%
- target sampled augmented pass rate = 100%

For the first run, the practical recommendation is stricter:

- do not start if any accepted batch is known to contain systematic label drift
- do not start if category coverage is visibly skewed relative to policy

## Training Record Format

The source dataset record remains the Step 2 JSON structure with:

- `sample_id`
- `input`
- `output`
- `tags`
- `source`
- `review`

That is the canonical storage format.

The training phase should derive a supervised rendering from that source shape.

### Canonical source record

```json
{
  "sample_id": "sp-core-001",
  "input": "最近7天各门店销售额排名",
  "output": {
    "action": "run_query",
    "intent": "data_query",
    "normalized_query": "最近7天各门店销售额排名",
    "metrics": ["销售额"],
    "dimensions": ["门店"],
    "filters": [],
    "time_range": {"text": "最近7天", "normalized": null, "grain": "day"},
    "comparison": {"type": "ranking", "direction": "desc", "limit": null, "text": "排名"},
    "missing_slots": [],
    "retrieval_queries": ["销售额", "门店", "最近7天", "门店销售额排名"],
    "risk_flags": [],
    "confidence": 0.9,
    "reason": "normal_business_ranking_query"
  },
  "tags": ["core", "ranking", "metric", "dimension"],
  "source": "human_gold",
  "review": {
    "review_status": "approved",
    "reviewer": "human",
    "notes": ""
  }
}
```

### Training rendering rule

For SFT, each training sample should render:

```text
input: user query
target: strict JSON SemanticPlan only
```

The rendered target must:

- be valid strict JSON
- omit comments and prose
- match the Step 1 validator contract

The model is being trained to output the semantic plan, not a wrapper message.

### Metadata handling

Fields such as:

- `sample_id`
- `tags`
- `source`
- `review`

should stay in dataset records and manifests, but do not need to appear in the
training text shown to the model.

## Training Config Design

This phase should define a resolved training config contract, even if exact
hyperparameters are later adjusted slightly.

The config should be versioned and stored in-repo.

Recommended top-level fields:

```yaml
run_name: semantic-plan-sft-v1
base_model: <base-model-id>
dataset_manifest: <path>
train_file: <path>
dev_file: <path>
test_file: <path>
max_seq_len: <int>
per_device_batch_size: <int>
gradient_accumulation_steps: <int>
learning_rate: <float>
num_train_epochs: <int>
warmup_ratio: <float>
weight_decay: <float>
eval_steps: <int>
save_steps: <int>
logging_steps: <int>
seed: <int>
output_dir: <path>
```

This phase does not need to lock the perfect numbers forever. It must lock the
shape, location, and meaning of the config.

## Artifact Layout Design

The first training run needs a predictable artifact structure.

Recommended layout:

```text
training/semantic_plan/
  runs/
    semantic-plan-sft-v1/
      manifest.json
      dataset_manifest.json
      training_config.yaml
      checkpoints/
      exports/
      metrics/
      eval/
```

### Required files per run

Each run directory should contain:

- `manifest.json`
  - run id
  - timestamp
  - git commit
  - operator / note
- `dataset_manifest.json`
  - source files
  - accepted counts
  - source composition
- `training_config.yaml`
  - resolved config used for the run
- metrics outputs
- exported model artifact location

This ensures later shadow integration can point to a real run artifact rather
than an ad hoc file.

## Pre-Run Gate

Before the first fine-tuning run starts, the project should pass all of the
following:

### Data gate

- accepted train pool is at least the first-run target scale
- dev and test are fixed and human-reviewed
- all accepted samples pass validator
- no known schema leakage in `retrieval_queries`

### Coverage gate

- category distribution is broadly aligned with dataset policy
- security, ambiguity, filters, ranking, and time are all represented
- no single template family dominates the augmented pool excessively

### Reproducibility gate

- dataset manifest exists
- training config exists
- output directory convention exists
- run naming convention exists

### Eval gate

- scorer can run against dev/test artifacts without ad hoc format conversion

Only after these pass should the project move into actual training.

## Non-Goals

This phase will not:

- prove that the model quality is good
- guarantee the first training run succeeds
- determine the final best hyperparameters
- integrate the model into runtime
- let semantic plans affect retrieval

It only guarantees that the project is ready to start the first run in a
controlled, reviewable way.

## Recommended Next Step After This Phase

Once this phase is complete, the project should move directly to:

**Phase 5: Fine-Tuning**

That means:

- building the first locked training bundle
- running the first SFT job
- exporting the resulting model artifact

Only after a real artifact exists should the project move to runtime shadow
integration.

## Deliverable Summary

This phase defines the missing pre-training layer between data/scoring and the
first real fine-tuning run.

Its output is:

1. an accepted training bundle contract
2. a supervised rendering contract
3. a training config contract
4. an artifact layout contract
5. a pre-run go/no-go checklist

That is the correct next step for the semantic plan fine-tuning project.
