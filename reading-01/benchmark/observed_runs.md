# Corpus measurements

Numbers, not impressions. `eval/measure.py` runs the real pipeline over eight
openly distributed papers and reports metrics that can be recomputed from the
output. This file is the evidence behind every claim in `SKILL.md`.

```bash
python3 eval/measure.py --corpus corpus --backend pdfplumber --out eval/pdfplumber.json
python3 eval/measure.py --corpus corpus --backend purepdf     --out eval/purepdf.json
```

## Corpus

| Paper | Layout | Why it is in the set |
| --- | --- | --- |
| Attention (1706.03762) | mostly single column | long prose, big bibliography |
| ResNet (1512.03385) | two column | classic CVPR, architecture tables |
| EfficientNet (1905.11946) | two column | many result tables |
| LoRA (2106.09685) | two column | tables with space-joined cells |
| Mask R-CNN (1706.02677) | two column | figures over text |
| Adam (1412.6980) | mixed | equation-dense; text inside Form XObjects |
| GPT-3 (2005.14165) | single column | 75 pages, long-document behaviour |
| SAM (2304.02643) | two column | 30 pages, figure-label dense |

## Metrics

| Metric | Meaning | Better |
| --- | --- | --- |
| `glued_rate` | 25+ char tokens: lost word spacing | lower |
| `vowel_less_rate` | 3+ letter tokens with no vowel: wrong encoding | lower |
| `tiny_rate` | body paragraphs under 40 chars: shattered paragraphs | lower |
| `span_rate` | body paragraphs crossing the gutter: merged columns | lower |
| `chars` | extracted characters | higher (vs a reference backend) |

## Result: the primary backend (pdfplumber)

| Paper | chars | glue | vowelless | paras | tiny | span | 2col pages |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| adam | 42,916 | 0.000 | 0.003 | 346 | 0.21 | 0.120 | 6 |
| attention | 40,249 | 0.000 | 0.005 | 349 | 0.18 | 0.000 | 2 |
| efficientnet | 44,451 | 0.001 | 0.004 | 469 | 0.02 | 0.076 | 10 |
| gpt3 | 237,457 | 0.000 | 0.006 | 1112 | 0.12 | 0.006 | 2 |
| lora | 83,429 | 0.002 | 0.004 | 644 | 0.37 | 0.000 | 4 |
| maskrcnn | 60,134 | 0.001 | 0.008 | 377 | 0.04 | 0.017 | 11 |
| resnet | 59,882 | 0.001 | 0.008 | 572 | 0.03 | 0.008 | 11 |
| sam | 167,442 | 0.001 | 0.003 | 1203 | 0.08 | 0.042 | 28 |

## Result: the dependency-free fallback (purepdf)

This backend exists so the skill still works in a sandbox with no PDF library
and no poppler. It must be judged against the primary backend, not in isolation.

| Paper | chars | vs primary | glue | vowelless | paras | tiny |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| adam | 41,611 | 97% | 0.000 | 0.005 | 227 | 0.32 |
| attention | 38,304 | 95% | 0.000 | 0.005 | 272 | 0.15 |
| efficientnet | 41,802 | 94% | 0.000 | 0.005 | 480 | 0.06 |
| gpt3 | 236,462 | 100% | 0.000 | 0.007 | 1035 | 0.23 |
| lora | 81,864 | 98% | 0.002 | 0.005 | 667 | 0.44 |
| maskrcnn | 58,525 | 97% | 0.001 | 0.009 | 704 | 0.06 |
| resnet | 57,175 | 95% | 0.001 | 0.009 | 847 | 0.07 |
| sam | 163,539 | 98% | 0.001 | 0.004 | 2073 | 0.06 |

**Coverage:** the fallback extracts 719,282 characters against 735,960 for the
primary backend — **97.7%** of the text, with the same word-spacing quality
(`glued_rate` 0.0006 vs 0.0007).

## What the iteration actually changed

Every entry below was found by measuring, not by reading code.

| Round | Finding | Change | `tiny_rate` |
| --- | --- | --- | ---: |
| 0 | baseline | — | 0.358 |
| 1 | equations, bylines and CID fragments were classified as body prose | added `equation`, `equation_number`, `byline` roles | 0.282 |
| 2 | bare numbers and compact cells were body as well | added `table_cell`; small-type label rule | 0.193 |
| 3 | displayed equations arrive as many 3-character runs | `merge_math_runs` stitches them | 0.144 |
| 4 | table headers on tabular pages stayed body | page-scoped tabular rule | 0.132 |
| 5 | the stdlib reader silently returned 39 characters for Adam | Form XObject recursion + a hard floor that fails loudly | (fallback) |
| 6 | a right-to-left column jump merged two columns | bidirectional x-origin guard | (correctness) |

## What was rejected, and why

Relaxing the paragraph rules when geometry is estimated cut `tiny_rate` from
0.175 to 0.06 on the fallback — and merged both columns of every CVF page into
4,000-character blocks, because an estimated right edge makes cross-column lines
look contiguous. A fragment is an annoyance; merged columns are wrong output. The
strict rules stayed on and the comment in `segment.py` records the measurement.

## Known limits

- The fallback cannot measure a gutter (no glyph widths), so on two-column pages
  it reports `two_column_pages` from line edges only and leaves `span_rate` at 0,
  which means the column-integrity gate cannot fire there. `extraction.json`
  says `geometry_estimated: true` and the report carries a warning.
- Some words split across two text runs without a hyphen still join with a
  space ("it tive"); detecting that needs glyph widths.
- Rotated text and text drawn as vector paths remain invisible to every backend.
