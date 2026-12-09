# Nanopublication report

- papers grounded: 1
- assertions: 3
- predicate distribution: {"enables": 1, "measured_on": 2}

**status:** `success` — all deterministic gates passed

## Gates

No gate fired.

## Assertions

- **a01** `residual learning framework` → `enables` → `training of substantially deeper networks`  *(p1, p0001)*
  - claim: Residual learning makes substantially deeper networks easier to train.
  - evidence: “We present a residual learning framework to ease the training of networks that are substantially deeper than those used previously.”
- **a02** `residual nets` → `measured_on` → `152 layers depth`  *(p1, p0002)*
  - claim: Residual nets reach a depth of 152 layers, 8x deeper than VGG nets.
  - evidence: “we evaluate residual nets with a depth of up to 152 layers, 8x deeper than VGG nets”
- **a03** `ensemble of residual nets` → `measured_on` → `3.57% error on ImageNet`  *(p1, p0002)*
  - claim: An ensemble of residual nets achieves 3.57% error on the ImageNet test set.
  - evidence: “An ensemble of these residual nets achieves 3.57% error on the ImageNet test set.”
