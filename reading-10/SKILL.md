---
name: anchored-reading-notes
description: >
  Turn a paper into structured reading notes whose skeleton comes from the paper's
  own sections, where every note item cites paragraph ids and every number must
  appear in a cited paragraph. Use when someone needs a paper card, section-by-
  section notes, or a reusable note that can be traced back to a page — and when a
  generic summary would be worthless because it cannot be checked. Also use to
  audit existing notes for invented numbers and unanchored claims.
  中文触发词：文献总结与结构化笔记、论文卡片、章节笔记、研究问题/数据/方法/发现/局限、来源回链、可复用笔记。
---

# Anchored reading notes

A summary that could describe almost any paper is not a summary. This skill makes
two things structural:

1. **The skeleton is the paper's.** Sections come from the parsed heading tree.
   A note that does not map to a real heading is rejected.
2. **Every note item is anchored.** Paragraph ids, and any number in a note must
   appear inside one of the paragraphs it cites.

So the notes cannot carry a figure the paper never reported, and a reviewer can
jump from any claim to a block on a page.

## 1. Workflow

```bash
python3 /skills/weekly-skill/scripts/notes.py prepare --input /input/paper.pdf --case /input/case.json
#   -> prints the real section list, so you note against the paper, not a template
# model writes work/notes.json
python3 /skills/weekly-skill/scripts/notes.py validate     # exit 0 = no blockers, no majors
python3 /skills/weekly-skill/scripts/notes.py emit --case /input/case.json
```

Outputs, `/app/output`: `result.json`, `notes.json`, `report.md`.

## 2. Note shape

```json
{
  "paper_card": {
    "research_question": "…", "data": "…", "method": "…",
    "findings": "…", "limitations": "…"
  },
  "card_anchors": {
    "research_question": ["p0003"], "data": ["p0009"], "method": ["p0007"],
    "findings": ["p0003", "p0009"], "limitations": ["p0011"]
  },
  "sections": [
    {"heading_pid": "p0008", "title": "Results",
     "purpose": "…", "method": "…", "result": "41.2 ROUGE-L vs 41.0 …",
     "conclusion": "…", "anchor_pids": ["p0009"]}
  ]
}
```

`page` is optional and filled from the pid, but if present it must agree.

## 3. Gates

| Gate | Rule | Severity |
| --- | --- | --- |
| `card_missing_field` | one of the five card fields is empty | blocker |
| `card_unanchored` | a card field has no supporting pid | blocker |
| `anchor_missing` | a cited pid is not in the paragraph model | blocker |
| `page_mismatch` | a stated page differs from the heading's page | blocker |
| `section_unanchored` | a section note cites no paragraph | blocker |
| `number_not_in_anchor` | a number in the note is absent from every cited paragraph | blocker |
| `section_not_a_heading` | the cited pid is not a section heading | major |
| `anchor_too_thin` | every anchor is a short line, so nothing is grounded in prose | major |
| `section_empty` | a section note has none of purpose/method/result/conclusion | major |
| `duplicate_section` | two notes for the same title | major |
| `section_coverage` | under 60% of body paragraphs fall under a noted section | major |
| `section_missing_title` | a note has no title | minor |

`success` requires zero blockers **and** zero majors.

## 4. Why `number_not_in_anchor` matters

It is the one check that catches the most common failure of LLM notes: a correct
sounding finding with a number that belongs to a different paper, or to the
model's memory of a related one. A note may cite several paragraphs; the number
only has to appear in one of them, which keeps legitimate synthesis possible
while making invention visible.

## 5. Failure behaviour

| Situation | Behaviour |
| --- | --- |
| no text layer | `prepare` reports it; notes cannot be verified, `status: partial` with the reason |
| a heading is a figure label | it still becomes a "section" in the tree; `section_not_a_heading` catches notes pinned to a non-heading block |
| body paragraphs before the first heading | they are not covered; `section_coverage` reports the ratio rather than silently ignoring them |
| the model wants to note a paper-level caveat | put it in `limitations` with its own pid |

## 6. Example

`examples/` has a clean fixture (`passed`, 0 issues) and a faulty one:

```
clean : passed=True  blockers=0 majors=0 sections=4/5
faulty: passed=False blockers=2 majors=1
        number_not_in_anchor  findings claims "50% of the memory" / "12% of wall-clock",
                               neither in any cited paragraph
        section_not_a_heading p0003 is a body block
        section_unanchored    that section note cites nothing
```

## 7. Limits

- `number_not_in_anchor` checks numerals only; a qualitative claim can still be
  misattributed, and the reviewer list says so.
- Section boundaries inherit the parser's heading detection; an unnumbered
  heading may be missed.
- Card fields are free text. The gate enforces anchoring and numbers, not truth of
  interpretation.
