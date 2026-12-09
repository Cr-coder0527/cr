---
name: bilingual-paper-translator
description: >
  Translate a scientific paper PDF into a term-locked, paragraph-aligned
  bilingual output with page anchors and a machine-checkable quality report.
  Use when someone asks to translate a research paper, build a 中英对照/双语
  对照 version of a PDF, keep a consistent 术语表 across a long document, or
  produce a verified 文献翻译 deliverable where every translated paragraph can
  be traced back to a page and every lost number, citation or term is reported
  instead of silently dropped. Also use when a translation needs a review list
  of exactly which paragraphs a human must check.
---

# Bilingual paper translator

A runbook for turning one research PDF into a **verified** bilingual document:
paragraph-addressable, term-locked, and honest about what could not be read.

The claim this skill makes is narrow and testable: *a glossary that a program
enforces beats a glossary a prompt suggests, and an anchor plus a gate beats a
smooth-sounding paragraph.* Everything below exists to make that claim
falsifiable.

---

## 1. When this applies

Use it when the deliverable is a translation of real paper material and someone
will check it. Typical triggers:

- "translate this paper / 帮我翻译这篇论文 / 出一份中英对照"
- "keep the terminology consistent across the whole document"
- "I need to know which paragraphs are unreliable"
- a case directory with a PDF plus an `output_contract` that asks for a
  translation, a term table, evidence and a run status

Do **not** use it for: slide decks, marketing copy, or single short sentences.
It is built for long, structured, multi-column scientific prose.

---

## 2. What it produces

Written to `/app/output` (override with `OUTPUT_DIR`):

| File | What it is |
| --- | --- |
| `result.json` | The machine-readable deliverable: case id, status, per-paragraph bilingual records with page anchors, glossary, verification summary, uncertainty list, change log, and every field the case's `output_contract` asked for |
| `bilingual.md` | The same content as a human-readable side-by-side document, grouped by page |
| `glossary.csv` | The locked term table that was actually enforced |
| `verification.json` | Every gate, every issue, with paragraph ids |
| `manual_review.md` | The hand-over list: paragraphs a human must read |
| `paras.jsonl` | The paragraph model (ids, pages, roles) so the run can be re-checked |

Intermediate state lives in `/app/work`.

---

## 3. Budget, and why batching is part of the method

The harness typically allows **64 model requests, 900 seconds, 16384 tokens per
response**. A 12-page two-column paper yields roughly 300–500 translatable
paragraphs. That does not fit one-paragraph-per-request, so batching is not an
optimisation, it is a requirement.

Rules that keep the run inside budget:

1. **Batch 8–12 paragraphs or ~1200 source characters, whichever comes first.**
   Never batch across pages if a page has more than 3 tables.
2. **Translate in priority order.** `title` → `section_heading` → `body` →
   `caption` → `table_header` → `table_row`. Headings and captions are cheap and
   carry the document's skeleton; body is the bulk.
3. **Never spend a request on `reference`, `footnote` or `figure_text`.** Those
   roles are carried verbatim and reported as structural elements. A bibliography
   is bibliographic data, not prose to translate.
4. **Stop translating before you run out.** If the remaining budget is under 4
   requests, stop, mark the run `partial`, and list the uncovered paragraph ids.
   A complete 70% with an honest status scores better than a fabricated 100%.
5. **Repair, do not restart.** The repair loop re-sends only the paragraphs named
   by the gates.

---

## 4. Quick start

```bash
# 0. see what the environment actually has (never assume)
python3 scripts/probe_env.py --input /input/case.json

# 1. deterministic half: extract, repair reading order, segment, mine terms
python3 scripts/run_all.py prepare --input /input/paper.pdf --case /input/case.json

# 2. author the locked glossary (one model request over glossary_candidates.csv)
#    then translate in batches into work/translations.jsonl
#    (see sections 5 and 6)

# 3. gates
python3 scripts/run_all.py check --target-lang zh

# 4. emit the deliverables
python3 scripts/run_all.py emit --case /input/case.json
```

`run_all.py all --input ... --case ...` runs prepare, check and emit in one go
after the translation file exists.

---

## 5. Runbook

### Step 0 — read the case, do not assume it

```bash
python3 - <<'PY'
import json
case = json.load(open("/input/case.json"))
print(json.dumps(case, ensure_ascii=False, indent=2)[:4000])
PY
```

Take three things from it and nothing else:

- `case_id` — must be copied into `result.json` verbatim.
- `output_contract` — the field names the case actually grades. The emitter maps
  them; you do not need to guess them.
- the input path to the material. If `case.json` does not name a path, look in
  `/input` for the PDF. **Read the real file. Never infer content from a filename
  or from the topic label.**

`task.md` is a description of the task, not of this paper. Read it for the
contract, never as evidence about the source.

### Step 1 — deterministic prepare

```bash
python3 scripts/run_all.py prepare --input <the pdf> --case /input/case.json
```

This runs, in order:

| Script | What it does | Why it matters |
| --- | --- | --- |
| `extract.py` | text layer per page, glyph geometry, backend fallback chain | spacing in typeset PDFs is a *gap*, not a space character; `page.extract_words()` mangles it |
| `segment.py` | running header/footer removal, two-column reading-order repair, table row blocks, paragraph reconstruction, role classification | this is where "串栏" and "漏段" are actually fixed |
| `glossary.py candidates` | term candidates with counts and pages | gives the model a bounded list instead of asking it to invent terminology |

Read the printed summary. Two numbers decide the rest of the run:

- `translatable paragraphs` — your workload, drives the batching plan
- `two_col_pages` — if this is 0 on a paper you know is two-column, the reading
  order was not repaired and the output must say so

If `prepare` reports `has_text_layer: false`, stop and go to §8.

### Step 2 — build the locked glossary

The glossary is the spine of the skill. Build it from
`work/glossary_candidates.csv`, which already carries occurrence counts and
pages.

Write `work/glossary.csv` with this header:

```csv
source_term,target_term,pos,scope,notes
residual learning,残差学习,n,,He et al. standard rendering
identity mapping,恒等映射,n,,contrast with 残差映射
plain network,普通网络,n,,as opposed to residual
```

Rules:

1. **Only lock terms you can defend.** A term locked incorrectly propagates to
   every occurrence. When unsure, leave `target_term` empty: it is then reported
   as `glossary_unresolved` rather than silently guessed.
2. **One rendering per term, document-wide.** That is the whole point; variants
   are what a base agent drifts into.
3. Use `scope` (semicolon-separated pids) only when a term genuinely has a
   different meaning in a specific passage.
4. 20–60 terms is the useful range for a paper. More than that and the prompt
   cost eats the budget.
5. Put the glossary **verbatim** in every translation request. Do not summarise
   it, do not say "follow the glossary": paste the applicable rows.

### Step 3 — translate in batches

Write `work/translations.jsonl`, one JSON object per line, one line per
paragraph:

```json
{"pid":"p0042","page":3,"role":"body","target":"……","status":"translated","evidence":"page 3, body block at y=245.7"}
```

Field rules:

- `pid` and `page` must come from `paras.jsonl`; they are the anchor.
- `status` is one of `translated`, `partial`, `skipped_structural`, `uncertain`.
  Never leave it out — the gate reports a missing status.
- `evidence` is one short human-readable pointer. The gate does not grade it, a
  reviewer uses it.
- If a paragraph cannot be rendered honestly, translate what you can, set
  `status: "partial"`, and put the doubt in `uncertainty`.

Prompt skeleton for one batch (keep it this short; long prompts cost budget and
invite drift):

```
You are translating scientific prose from {source_lang} to {target_lang}.

Locked glossary — use these renderings exactly, never a variant:
{the applicable glossary rows, verbatim}

Rules:
- Preserve every number, unit, citation marker, figure/table/equation reference
  and Greek symbol exactly as it appears. Do not convert units.
- Keep the negation and the hedging strength of each sentence.
- Do not merge or split paragraphs. Return one target per pid, same order.
- If a sentence cannot be rendered faithfully, translate the rest and mark the
  paragraph partial. Never invent content that is not in the source.

Paragraphs:
{pid}\t{source text}
...
Return JSON lines: {"pid": "...", "target": "..."}
```

### Step 4 — gates, then repair

```bash
python3 scripts/run_all.py check --target-lang zh
```

Exit code 0 means no blockers and full coverage. Otherwise:

1. Open `work/manual_review.md`.
2. **Repair only the paragraphs the gates name.** Re-translate them with the same
   glossary and resend.
3. Re-run `check`. Repeat while blockers fall and budget remains.
4. Record each repair round in `work/changes.jsonl` — one line per round, what
   changed and why. The emitter copies it into the result's `change_log`.

Do not "fix" a blocker by editing the source text, and do not silence a gate by
deleting the paragraph.

### Step 5 — emit

```bash
python3 scripts/run_all.py emit --case /input/case.json
```

Then read `result.json` back and confirm:

- `case_id` matches the case file
- `status` matches what actually happened
- `translation.translated_count` equals the number of paragraphs you really
  translated
- `verification.passed` agrees with `verification.severity.blocker == 0`

---

## 6. The paragraph model

Every paragraph in `paras.jsonl` carries:

| Field | Meaning |
| --- | --- |
| `pid` | `p0001`… stable, assigned in reading order. This is the anchor name used everywhere else |
| `order` | 1-based reading order |
| `page` | 1-based PDF page index — the anchor a reviewer turns to |
| `role` | `title`, `byline`, `section_heading`, `body`, `caption`, `table_header`,
  `table_row`, `table_cell`, `equation`, `equation_number`, `reference`,
  `footnote`, `figure_text` |
| `text` | normalised source text (ligatures expanded, hyphenation de-joined) |
| `cells` | present on table rows: the individual cells, left to right |
| `top`,`x0`,`font_size` | geometry, so a reviewer can find the block on the page |

Roles drive the plan: translate the first six, carry the last three verbatim.

---

## 7. Verification gates

All gates are deterministic and re-runnable. Severities: `blocker` (meaning at
stake), `major` (reader could be misled), `minor` (completeness drift).

| Gate | Catches | Severity |
| --- | --- | --- |
| `coverage` | a translatable paragraph with no translation | blocker |
| `untranslated` | target identical to source | blocker |
| `number` | an Arabic numeral that did not survive | blocker |
| `citation` | `[12]`, `(Smith et al., 2020)` lost | blocker |
| `negation` | polarity flipped ("not significant" → positive) | blocker |
| `unit` | SI symbol dropped or silently converted | major |
| `percent` | % sign lost | major |
| `crossref` | `Fig. 3`, `Table 2`, `Eq. (4)` reference lost | major |
| `formula` | TeX delimiter or Greek symbol lost | major |
| `length_ratio` | paragraph collapsed (<0.15) or inflated (>1.7) | major / minor |
| `glossary_violation` | locked rendering missing where the term occurs | major |
| `glossary_unresolved` | a term with no locked target | major |
| `order` | duplicate or unknown pid | major |
| `hedge` | claim strength changed | minor |
| `status` | paragraph with no run status | minor |
| `page_anchor` | translation row without a page | minor |

Run one gate in isolation when a reviewer asks why something fired:

```bash
python3 scripts/verify.py --paras work/paras.jsonl \
  --translations work/translations.jsonl --json | head -60
```

Python 3.9+, standard library only.

---

## 8. Failure modes and what to do

| Situation | Detection | Correct behaviour |
| --- | --- | --- |
| Scanned PDF, no text layer | `has_text_layer: false`, `chars_per_page` very low | Use the runtime's OCR tool if the environment declares one; otherwise emit a `partial` result that states no text layer was available and **list the pages**. Never invent page text. |
| Encrypted PDF | backend raises, `attempts` shows every failure | Report `status: failed` with the real error. Do not guess a password. |
| Backend unavailable | `attempts` lists `No module named …` for each | Fall through to the next backend; report which one actually ran. |
| Two-column order unrepaired | `two_col_pages == 0` on a known two-column paper | Say so in `status_reason`; the columns may interleave. Output stays honest rather than pretending. |
| Equations submerged in prose | `figure_text` and short `body` blocks near formulas | Carry the formula text verbatim, mark the paragraph `partial`, list it in `manual_review.md`. |
| Figure labels captured as text | `figure_text` role | Excluded from translation by design; summarised under `structural_elements`. |
| Lexicon disagreement | `glossary_unresolved` issues | Leave the term empty and report it; a wrong lock is worse than a visible gap. |
| Budget exhausted | remaining requests < 4 | Stop, `status: partial`, enumerate uncovered pids. |

The rule behind the table: **an unread paragraph must look unread.** Silent
guessing is the only unrecoverable failure.

---

## 9. Minimal example

Input — a text file works exactly like a PDF for the deterministic half:

`examples/example_input.txt`

```
Deep residual learning reformulates the layers as learning residual functions
with reference to the layer inputs, instead of learning unreferenced functions.
On the ImageNet dataset we evaluate residual nets with a depth of up to 152
layers—8× deeper than VGG nets [41] but still having lower complexity.
```

Locked glossary — `examples/example_glossary.csv`:

```csv
source_term,target_term,pos,scope,notes
residual function,残差函数,n,,
residual net,残差网络,n,,
```

Call:

```bash
WORK_DIR=/tmp/demo INPUT_DIR=/tmp/demo OUTPUT_DIR=/tmp/demo/out \
  python3 scripts/run_all.py prepare --input examples/example_input.txt --case /tmp/demo/case.json
# author the glossary, translate, then:
WORK_DIR=/tmp/demo OUTPUT_DIR=/tmp/demo/out python3 scripts/run_all.py check --target-lang zh
```

Illustrative output (abridged, **this is an example, not a case result**):

```json
{
  "case_id": "example-0001",
  "status": "success",
  "translation": {
    "paragraph_count": 2,
    "translated_count": 2,
    "paragraphs": [
      {"pid": "p0001", "page": 1, "role": "body",
       "source": "Deep residual learning reformulates the layers …",
       "target": "深度残差学习将各层重构为学习相对于层输入的残差函数……",
       "evidence": "source page 1, body block at y=0.0",
       "status": "translated"}
    ]
  },
  "verification": {"passed": true, "gates": {"number": {}, "citation": {}}}
}
```

The full worked example, including a deliberately faulty translation that trips
three gates, is in `examples/README.md`.

---

## 10. What this skill does not do

- **It does not know the right translation of anything.** It extracts, orders,
  locks, checks and reports. The rendering comes from the model.
- **It does not score itself.** There is no benchmark number in the output.
  `verification.passed` means "the mechanical gates did not fire", not "the
  translation is good".
- **It does not translate bibliographies, footnotes or figure-internal labels.**
  They are carried verbatim and reported as structural elements.
- **It does not repair equations.** A formula is preserved or reported, never
  reconstructed.
- **It is not a PDF layout engine.** It handles two-column prose, tables with
  cell geometry and running headers well; complex multi-column figure grids and
  rotated text degrade gracefully into `figure_text` and uncertainty entries.

---

## 11. File map

```
SKILL.md                      this runbook
scripts/common.py             shared regexes, IO, normalisation
scripts/extract.py            PDF text layer -> pages.jsonl
scripts/segment.py            reading order + paragraphs + roles -> paras.jsonl
scripts/glossary.py           candidate mining + glossary enforcement
scripts/verify.py             deterministic gates -> verification.json
scripts/emit_result.py        deliverables -> result.json, bilingual.md
scripts/run_all.py            prepare / check / emit driver
scripts/probe_env.py          what the runtime actually has
reference/output_contract.md  result.json schema and contract mapping
reference/term_lock_policy.md when to lock a term, and when not to
reference/quality_gates.md    every gate with its exact rule
reference/failure_modes.md    the exception matrix in full
templates/                    glossary and result templates
examples/                     a runnable example, with a failing case
benchmark/                    how the base-vs-skill comparison was set up
```
