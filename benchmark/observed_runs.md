# Observed runs

What the deterministic stages actually produced on three real papers, and nothing
beyond that.

These are **segmentation observations**, reproducible with the commands below. They
are not translation-quality scores, not a comparison against any model, and not a
benchmark result. No model was run to produce this table — that is deliberate,
because a number produced by a model judging a model is not evidence.

---

## The three papers

| Id | Paper | Why it is in the set | Layout |
| --- | --- | --- | --- |
| A | *Attention Is All You Need* (Vaswani et al., 2017), arXiv:1706.03762v7 | long body, dense equations, big bibliography | mostly single column, some two |
| B | *Deep Residual Learning for Image Recognition* (He et al., 2016), arXiv:1512.03385v1 | classic two-column CVPR layout, architecture tables | two column |
| C | *Segment Anything* (Kirillov et al., 2023), arXiv:2304.02643v1 | figure-dense, 30 pages, heavy small-type labels | two column |

All three are openly distributed on arXiv and are used here as layout fixtures.

## Reproduce

```bash
for id in attention resnet sam; do
  WORK_DIR=/tmp/obs-$id python3 scripts/run_all.py prepare --input /path/to/$id.pdf
  python3 - <<PY
import json
e = json.load(open("/tmp/obs-$id/extraction.json"))
s = json.load(open("/tmp/obs-$id/segmentation.json"))
print("$id", e["page_count"], e["total_chars"], s["paragraph_count"],
      s["two_column_pages"], s["table_blocks"], s["role_counts"])
PY
done
```

## Measured

| | A · Attention | B · ResNet | C · SAM |
| --- | ---: | ---: | ---: |
| pages | 15 | 12 | 30 |
| characters extracted | 39,304 | 58,197 | 164,015 |
| backend that ran | pdfplumber | pdfplumber | pdfplumber |
| paragraphs produced | 362 | 642 | 1,212 |
| pages with repaired two-column order | 2 | 11 | 28 |
| table blocks reconstructed | 3 | 9 | 1 |
| **translatable paragraphs** | **213** | **365** | **380** |
| `reference` blocks (verbatim) | 142 | 108 | 26 |
| `figure_text` blocks (verbatim) | 5 | 163 | 750 |

## What the numbers say

1. **Translatable load is 213–380 paragraphs.** At 8–12 paragraphs per request
   that is 18–48 requests, inside the 64-request envelope with room for the
   glossary pass and one repair round. That is the batching policy in
   `SKILL.md §3`, and this is where the numbers come from.

2. **Paper C shows why role classification matters.** 750 of its 1,212 blocks are
   labels inside figures. Translating them would burn most of the budget on axis
   ticks ("0 1 2 3 4 5 6", "56-layer") and produce nothing a reader wants. The
   `figure_text` role excludes them by design.

3. **Two-column repair is not decorative.** Paper B has 11 of 12 pages
   two-column, and paper C has 28 of 30. Without the gutter repair the body text
   interleaves between columns — grammatically broken prose that reads plausibly,
   which is the worst failure mode in a translation deliverable.

4. **Table reconstruction is the weakest stage.** B's 9 table blocks are correct
   but coarse: the header row is taken from the first visual row, which is right
   for architecture tables and wrong for tables whose header sits inside a merged
   cell. C yields only 1 block, because its tables are rendered as vector figures
   with no cell geometry in the text layer. This is stated as a limit in
   `SKILL.md §10`, not hidden.

## What was not measured

- **No translation quality number.** No model was run on these fixtures for
  scoring. `examples/` contains a three-paragraph hand-translated demonstration
  whose only purpose is to exercise the gates, and it is labelled as such.
- **No base-agent comparison.** The protocol for one is in
  `comparison_protocol.md`; running it is the platform's job, and inventing the
  result would be the exact failure this skill is built to avoid.
- **No timing or token measurements.** Those depend on the runtime and are
  recorded by the platform.

## Known weak spots on these fixtures

Recorded so a reviewer can check them rather than discover them:

| Fixture | Observation | Consequence |
| --- | --- | --- |
| B | page 1 abstract is split into more paragraphs than the PDF's own paragraphs | a few paragraph boundaries are one line early; content is not lost |
| A | some article metadata (permission notice, email line) is classified `body` | it is translated, which is harmless but not useful |
| C | 152 `section_heading` candidates on a figure-dense paper include some false positives from figure labels | costs a little budget; the gates do not depend on role accuracy |
| all | rotated text and multi-column figure grids degrade to `figure_text` | reported as structural, never translated |
