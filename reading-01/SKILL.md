---
name: paper-structure-parser
description: >
  Parse a scientific PDF into an addressable structure model: ordered blocks with
  page and bounding box, section hierarchy, table cell grids, figure and table
  captions, and an itemised loss report. Use when a paper PDF must be turned into
  machine-usable structure — fixing two-column reading order, recovering table
  rows, mapping sections to pages, or answering "which page and which block does
  this text come from". Also use when an agent needs a trustworthy paragraph
  index before summarising, translating, extracting or quoting a PDF.
  中文触发词：文献文档解析、科研 PDF 解析、双栏阅读顺序、表格与题注提取、章节层级识别、页面块锚点、页眉页脚剔除。
---

# Paper structure parser

Turns a paper PDF into a model you can point at: **every block has a pid, a page,
a role and a bounding box**, and every loss is reported.

The skill exists because the usual failure is silent. `pdfplumber` and friends
return a stream of text that looks complete; the damage — two columns glued into
one sentence, a running head inside the abstract, a table flattened into
nonsense — is invisible until someone reads the whole paper again.

---

## 1. Use it when

- a PDF must become structured data before any downstream step;
- reading order on a two-column paper matters;
- tables, captions or section hierarchy need to be addressable;
- someone will ask "where exactly is this text?" and the answer must be a page
  plus a block, not "somewhere in the paper".

Not for: PDFs to be edited, forms, or slides.

## 2. What it produces

`/app/output`:

| File | Content |
| --- | --- |
| `result.json` | the structure model plus the gate report, mapped onto the case `output_contract` |
| `structure.json` | the same model without gates — for downstream consumers |
| `paras.jsonl` | the paragraph index (one JSON object per paragraph) |
| `report.md` | human summary: role distribution, gates, section tree |

## 3. Run

> **Script paths.** The harness installs this skill at `/skills/weekly-skill`. The
> commands below use that absolute path so they work from any working directory.
> If the skill is mounted elsewhere, substitute the real root.

```bash
python3 /skills/weekly-skill/scripts/parse.py --input /input/paper.pdf --case /input/case.json
```

Deterministic, standard library plus one PDF backend. No model calls at all: a
parse has a right answer, and asking a model to produce it would only make it
unverifiable.

## 3b. Final contract gate

Before delivery, check that the artifact speaks the case's language:

```bash
python3 /skills/weekly-skill/scripts/check_result_contract.py \
  --case /input/case.json --result /app/output/result.json --check-files
```

It verifies `case_id`, that every field the case declares is present, that the
status uses the agreed vocabulary (`success`, `success_with_warnings`, `partial`,
`failed`), and that every file listed under `deliverables` exists and is non-empty.
It does not re-read the paper — it checks the artifact against the contract.

`parse.py` also writes an honest stub `result.json` before it starts, so a run cut
off by the execution budget still carries the contract fields and a truthful
status instead of leaving nothing behind.

## 4. The block model

```json
{
  "pid": "p0042",
  "order": 42,
  "page": 3,
  "role": "body",
  "text": "…",
  "char_count": 214,
  "bbox": {"x0": 50.1, "x1": 286.4, "top": 245.7, "bottom": 286.1},
  "font_size": 9.96,
  "cells": ["3x3 conv, 64", "3x3 conv, 128"]
}
```

Roles: `title`, `section_heading`, `body`, `caption`, `table_header`,
`table_row`, `footnote`, `figure_text`, `reference`. `cells` appears only on
table rows.

`sections` is a tree built from numbered headings; `tables` groups each header
with its rows; `captions` lists figure/table captions with their label.

## 5. How reading order is repaired

Four steps, all geometric:

1. **Gutter measurement.** Ink is counted per *row*, not per glyph, over the middle
   half of the text block. A figure crossing the middle occupies a few rows;
   body text occupies most of them, so a real gutter survives a wide figure.
2. **Row segmentation.** Glyphs are grouped into visual rows by vertical overlap —
   not by distance to a running centroid, which drifts after a few superscripts
   and then swallows the next line.
3. **Column split.** A row is cut at the gutter only if it has no ink within 6 pt
   of it. A row that runs continuously across the gutter is a full-width block
   (abstract, caption, equation) and must not be torn in two.
4. **Paragraph rebuild.** Consecutive rows merge into a paragraph unless the gap,
   the indent (1–2.5 ems, measured against the previous line), a font-size change
   or a horizontal non-overlap says otherwise.

Running heads and page numbers are removed first: a line repeated on ≥3 pages
inside the top or bottom 8.5% band, or a bare page number.

## 6. Gates

Every gate is re-runnable and severity-tagged.

| Gate | Rule | Severity |
| --- | --- | --- |
| `text_layer` | chars/page below threshold → the parse cannot be trusted | blocker |
| `page_coverage` | a page with text produced no block | major / minor |
| `page_anchor` | a block without page or bbox | blocker |
| `order` | non-monotonic order or page sequence, duplicate pid | blocker / major |
| `column_span_review` | a paragraph straddles the gutter — full-width block or merged columns | minor |
| `heading_hierarchy` | heading level jumps by more than one | minor |
| `table_integrity` | row cell count differs from header, or empty cells | minor |
| `running_head` | repeated header text survived into a body block | major |
| `char_retention` | fewer than 94% of extracted characters survive | major |

`success` requires zero blockers **and** zero majors. A minor leaves the run at
`success` but the affected pids are listed in `uncertainty` so a reviewer sees
them without re-reading the report.

## 7. Failure behaviour

| Situation | Behaviour |
| --- | --- |
| no text layer | `column_span`/`text_layer` blocker, `status: partial`, pages listed; never invent text |
| encrypted PDF | every backend reports the error in `attempts`; `status: failed` |
| no backend installed | `probe_env.py` says so; `status: failed`; never hand-parse bytes |
| gutter unmeasurable | the page is treated as single column; `column_span_review` will surface suspicious blocks |
| table without cell geometry (vector figure) | rows carry one cell; `table_integrity` reports it |

## 8. Example

```bash
WORK_DIR=/tmp/demo OUTPUT_DIR=/tmp/demo/out \
  python3 /skills/weekly-skill/scripts/parse.py --input examples/example_paper.pdf --case examples/example_case.json
```

Observed on the fixtures in `benchmark/`:

| Fixture | pages | blocks | sections | tables | captions | issues |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Attention (single column) | 15 | 362 | 15 | 3 | 10 | 0 |
| ResNet (two column) | 12 | 642 | 33 | 9 | 22 | 2 minor |

## 9. Limits

- Rotated text and multi-column figure grids degrade to `figure_text`.
- Equations are preserved as text within a body block; sub/superscript markers are
  inline, not structured.
- A table whose header is a merged cell is grouped coarsely (first visual row).
- Section numbers that are words (`Introduction`) get `number: null`.
