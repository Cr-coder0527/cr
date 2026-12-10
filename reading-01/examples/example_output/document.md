# example_input.txt

- pages: 1 · characters: 640
- backend: text · layout: single_column_likely
- sections: 2 · tables: 0 · captions: 0


---

## Page 1

Sparse Attention for Long Documents
Abstract
Long documents exceed the quadratic attention budget of a standard transformer. We introduce sparse attention, which attends to a fixed set of positions chosen by content rather than by distance. On three long-document benchmarks sparse attention matches dense attention quality while using 31% of the memory.
1. Introduction
Dense attention compares every pair of tokens, so the cost grows quadratically with length. Previous work reduced this cost by truncating the context or by hashing tokens into buckets, but both approaches lose the ability to relate distant spans that share no surface form.
