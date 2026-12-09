# Structured reading notes

- status: **success** — all deterministic gates passed
- sections noted: 4

## Paper card

**research_question** — Can attention cost sub-quadratic cost be reduced without losing long-document quality?

**data** — Three long-document benchmarks, including GovReport.

**method** — A learned router selects the top 64 positions per query; trained jointly with the main model.

**findings** — Matches dense attention quality at 31% of the memory and 38% of the wall-clock time.

**limitations** — Degrades when evidence is spread uniformly across a very long document.

## Sections

### Introduction  *(p1, p0004)*
- **purpose**: Establish that dense attention scales quadratically and that truncation or hashing loses distant relations.
- **result**: Dense attention is quadratic in length.
- **conclusion**: Prior reductions sacrifice distant-span relations.
- **anchors**: p0005

### Method  *(p1, p0006)*
- **purpose**: Describe the routing mechanism.
- **method**: Each query is scored against a learned router and the top 64 positions are kept; the router trains jointly.
- **conclusion**: No separate distillation step is needed.
- **anchors**: p0007

### Results  *(p1, p0008)*
- **purpose**: Report quality, speed and memory.
- **result**: 41.2 ROUGE-L vs 41.0, at 38% wall-clock; memory 16 GB to 5 GB at 32k tokens.
- **conclusion**: Quality is preserved while cost falls.
- **anchors**: p0009

### Limitations  *(p1, p0010)*
- **purpose**: State when the method fails.
- **conclusion**: Fails when relevant evidence is spread uniformly across the document.
- **anchors**: p0011

## Gates

No gate fired.
