---
name: methods-from-config
description: >
  Draft a methods and experiments section in which every numeric value is checked
  against the supplied config, log and notes, every step declares input/operation/
  output, and the reproduction record plus the unknowns list are mandatory. Use when
  a methods section must be written from real experiment artifacts, when a paper is
  being prepared for submission and the numbers must match the run, or when auditing
  a draft for invented hyperparameters.
---

# Methods from config

The most expensive sentence in a paper is a wrong hyperparameter. "Trained for 300
epochs with learning rate 1e-4" reads as reproducibility and is not: the run used
200 epochs and 3e-4, and no reader can tell.

This skill makes the prose converge on the artifacts instead of the other way
round:

> every numeric value in the steps or the parameter table must match a numeric
> token in the supplied material.

The material is the concatenated text of the case's config, log and notes, built
once at `prepare` time. A value the model believes but the files do not contain
stays **missing** and is reported.

## 1. Workflow

```bash
python3 /skills/weekly-skill/scripts/methods.py prepare --input /input/bundle --case /input/case.json
#   -> prints how many numbers are available and a sample
# model writes work/methods.json
python3 /skills/weekly-skill/scripts/methods.py check        # exit 0 = no blockers, no majors
python3 /skills/weekly-skill/scripts/methods.py emit --case /input/case.json
```

Outputs, `/app/output`: `result.json`, `methods.json`, `report.md`.

## 2. Draft shape

```json
{
  "steps": [
    {"id": "s2", "operation": "Initialise the model with hidden_dim 512 and 8 heads.",
     "input": "config.yaml", "output": "model with 41.2M parameters"}
  ],
  "parameters": [
    {"name": "learning_rate", "value": "3e-4", "source": "config.yaml"}
  ],
  "reproducibility": {
    "environment": "8x A100 40GB, CUDA 12.2, PyTorch 2.4.1",
    "command": "python train.py --config config.yaml --seed 1337",
    "versions": "PyTorch 2.4.1, flash-attn 2.6.3"
  },
  "unknowns": ["The low-resource ablation was not run."]
}
```

## 3. Gates

| Gate | Rule | Severity |
| --- | --- | --- |
| `value_not_in_source` | a number in a step or parameter is not a token in the material | blocker |
| `step_missing_field` | a step lacks id / operation / input / output | blocker |
| `param_missing_value` | a parameter has no value | blocker |
| `no_steps` | no procedure written | blocker |
| `param_missing_source` | a parameter does not say which file it came from | major |
| `section_missing` | steps / parameters / reproducibility absent | major |
| `reproducibility_incomplete` | environment, command or versions missing | major |
| `duplicate_step_id` | step id reused | major |
| `placeholder_left` | `TODO`, `<…>`, 待补 left in the draft | major |
| `duplicate_parameter` | same name and value twice | minor |
| `no_unknowns_reported` | no gaps declared | minor |

`success` requires zero blockers **and** zero majors.

## 4. Why numeric matching is token-based

The obvious implementation — "is this value a substring of the files?" — accepts
`4` because it occurs inside `3e-4`, and accepts `1` because it occurs in `1e-4`.
That defeats the entire purpose. Numeric values must therefore match a **numeric
token** extracted with the shared number grammar; non-numeric values (e.g. a
dataset name) may be matched as substrings.

This distinction caught a real case while the skill was being built: a fabricated
`grad_accum: 4` passed the substring test and failed the token test.

## 5. The unknowns list

`unknowns` is not decoration. A methods section with no declared gaps is rare, and
the absence is usually a sign that an inconvenient question was smoothed over. The
gate is only `minor` because a genuinely complete section exists — but it is always
reported, and the report says why.

## 6. Failure behaviour

| Situation | Behaviour |
| --- | --- |
| a value is in the code but not the config | it is not in the material, so it is reported; add the file to the case bundle rather than asserting the number |
| two runs disagree | both values exist in the log; record which run the table refers to |
| the run used a value the log does not print | say so in `unknowns`; never reconstruct it from memory |
| no config was supplied at all | `prepare` reports zero files; the section can still be drafted but every number will be flagged |

## 7. Example

```
clean : passed=True  steps=4 params=7 blockers=0 majors=0
faulty: passed=False steps=4 params=9 blockers=6 majors=3
        value_not_in_source     step says lr 1e-3 and 300 epochs; config says 3e-4 / 200
        value_not_in_source     learning_rate 1e-3
        value_not_in_source     grad_accum 4 (config has no such key)
        value_not_in_source     dropout 0.1 (no such key)
        step_missing_field      a step has no `output`
        param_missing_source    dropout does not name its file
        reproducibility_incomplete  `command` missing
        placeholder_left        "TODO: confirm warmup schedule"
        no_unknowns_reported    the draft lists no gaps
```

## 8. Limits

- The haystack is text; a value stored only in a binary checkpoint cannot be
  checked and will be flagged.
- Token matching knows nothing about units: `3e-4` and `0.0003` are different
  tokens even though they are the same rate. Write the value as the file writes it.
- Whether the steps are *correct* is not checked — only whether they are complete
  and sourced.
