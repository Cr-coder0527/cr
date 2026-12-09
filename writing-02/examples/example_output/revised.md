Dense attention compares every pair of tokens, so the cost grows quadratically with length. Previous work reduced this cost by truncating the context or by hashing tokens into buckets, but both approaches lose the ability to relate distant spans that share no surface form.

On the GovReport benchmark sparse attention reaches 41.2 ROUGE-L against 41.0 for dense attention while running in 38% of the wall-clock time. Memory use drops from 16 GB to 5 GB at 32k tokens.

We believe sparse attention may improve throughput on commodity hardware, although we did not measure this directly.
