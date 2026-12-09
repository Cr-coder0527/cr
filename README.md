# bilingual-paper-translator

Translate a scientific paper into a **verifiable** bilingual document: term-locked,
paragraph-anchored, and honest about what could not be read.

The design premise is narrow: *a glossary a program enforces beats a glossary a
prompt suggests, and an anchor plus a gate beats a fluent paragraph.* Everything
here exists to make that testable.

---

## 60-second version

```bash
# 0. what does this runtime actually have?
python3 scripts/probe_env.py

# 1. deterministic: extract -> repair reading order -> segment -> mine terms
python3 scripts/run_all.py prepare --input /input/paper.pdf --case /input/case.json

# 2. model work: author work/glossary.csv, then translate into work/translations.jsonl
#    (prompt skeleton and batching policy: SKILL.md sections 3-5)

# 3. gates
python3 scripts/run_all.py check --target-lang zh        # exit 0 = no blockers

# 4. deliverables
python3 scripts/run_all.py emit --case /input/case.json
```

Outputs land in `/app/output`: `result.json`, `bilingual.md`, `glossary.csv`,
`verification.json`, `manual_review.md`, `paras.jsonl`.

## Requirements

- Python **3.9+**. Every script is standard library only.
- One PDF backend: `pdfplumber` (preferred, gives cell geometry), or `pymupdf`,
  or `pypdf`, or the `pdftotext` binary. `probe_env.py` tells you which is present.
- Optional: `tesseract` for scanned PDFs.

Nothing is installed at run time and no network access is required.

## Layout

```
SKILL.md                      operating runbook (read this first)
SUBMISSION.md                 what the work is and what was verified
scripts/
  common.py                   shared regexes, IO, normalisation
  extract.py                  PDF text layer -> work/pages.jsonl
  segment.py                  reading order + paragraphs + roles -> work/paras.jsonl
  glossary.py                 term candidates + glossary enforcement
  verify.py                   16 deterministic gates -> work/verification.json
  emit_result.py              deliverables -> out/result.json, out/bilingual.md
  run_all.py                  prepare / check / emit driver
  probe_env.py                capability report
reference/
  output_contract.md          result.json schema and how a case contract maps onto it
  term_lock_policy.md         when to lock a term, and when to leave it open
  quality_gates.md            every gate, its exact rule, and its blind spots
  failure_modes.md            the exception matrix
templates/
  glossary.csv                glossary format
  result.schema.json          JSON Schema for result.json
examples/                     a clean run and a faulty run, with real reports
benchmark/                    comparison protocol and observed segmentation metrics
```

## The two ideas worth remembering

**1. Paragraph ids are the unit of accountability.** `p0042`, page 3, y=245.7. A
reviewer can turn to the page. A gate can point at the paragraph. A repair round
can re-send exactly that one. Prose without anchors cannot be audited.

**2. Gates are re-runnable, so they can be argued with.** `verify.py` is 16 rules
in one file. If a rule is wrong, fix it there and re-run. No model sits between
the claim and the check.

## Checking the check

```bash
# clean run: 0 issues
# faulty run: 3 blockers + 5 major, each one the gate that owns it
cd examples && see README.md
```

## Status values

| `status` | Means |
| --- | --- |
| `success` | full coverage, zero blockers |
| `partial` | usable, with named gaps (uncovered pids, unrepaired pages, thin text layer) |
| `failed` | nothing usable (no text layer, encrypted, no backend) |

`success` never means "the translation is good". It means the mechanical gates
did not fire. The gates cannot see a mistranslation that keeps every number and
term — which is why every run also emits `manual_review.md`.

## Limits

Does not translate bibliographies, footnotes or figure-internal labels (carried
verbatim). Does not repair equations (preserved or reported). Does not score
itself. Table headers in merged cells are coarse; tables rendered as vector
figures degrade to text.

## Licence and attribution

Skill code: MIT. Fixtures in `benchmark/` are three openly distributed arXiv
papers, used as layout samples and cited in `benchmark/observed_runs.md`. The
excerpt in `examples/example_input.txt` is a short quotation for demonstration;
its Chinese rendering was written by hand for that example and is not a case
answer.
