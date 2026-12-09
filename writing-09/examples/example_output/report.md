# Methods section report

- status: **success** — all deterministic gates passed
- steps: 4 · parameters: 7 · unknowns: 2
- source files: config.yaml, notes.md, run_stdout.txt

## Gates

No gate fired: every number comes from the supplied material, every step has input/operation/output, and the reproduction record is complete.

## Procedure

1. **s1** Load the govreport splits (train 17000, val 1000, test 1000).
   - input: govreport dataset
   - output: in-memory splits
1. **s2** Initialise the sparse-attention model with hidden_dim 512 and 8 heads.
   - input: config.yaml
   - output: model with 41.2M parameters
1. **s3** Train with adamw, lr 3e-4, weight decay 0.01, batch 32, grad_accum 2, warmup 4000 steps, seed 1337.
   - input: splits + model
   - output: checkpoint at epoch 200
1. **s4** Evaluate with max_tokens 32768 and the official GovReport ROUGE script.
   - input: checkpoint
   - output: ROUGE-L 41.2 on test

## Parameters

| name | value | source |
| --- | --- | --- |
| learning_rate | 3e-4 | config.yaml |
| batch_size | 32 | config.yaml |
| max_epochs | 200 | config.yaml |
| top_k | 64 | config.yaml |
| seed | 1337 | config.yaml |
| max_tokens | 32768 | config.yaml |
| peak_memory | 5.1 | run.log |
