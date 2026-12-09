# Academic editing report

- status: **success** — all deterministic gates passed
- edits applied: 5
- words: 95 → 95

## Gates

No gate fired: every edit is a literal span, the patch applies exactly, and no number, citation, negation or hedge changed.

## Edits

### e1 · agreement

- before: the cost grow quadratically
- after:  the cost grows quadratically
- reason: subject-verb agreement: cost is singular

### e2 · tense

- before: Previous work reduce this cost
- after:  Previous work reduced this cost
- reason: past tense for reported prior work

### e3 · agreement

- before: both approach lose
- after:  both approaches lose
- reason: plural noun after both

### e4 · agreement

- before: sparse attention reach 41.2 ROUGE-L
- after:  sparse attention reaches 41.2 ROUGE-L
- reason: subject-verb agreement

### e5 · concision

- before: but we did not measure this directly
- after:  although we did not measure this directly
- reason: concessive conjunction reads more precisely

## Reviewed text

Dense attention compares every pair of tokens, so the cost grows quadratically with length. Previous work reduced this cost by truncating the context or by hashing tokens into buckets, but both approaches lose the ability to relate distant spans that share no surface form.

On the GovReport benchmark sparse attention reaches 41.2 ROUGE-L against 41.0 for dense attention while running in 38% of the wall-clock time. Memory use drops from 16 GB to 5 GB at 32k tokens.

We believe sparse attention may improve throughput on commodity hardware, although we did not measure this directly.

