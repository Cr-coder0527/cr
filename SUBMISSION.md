# SUBMISSION

**Question:** 阅读03 · 文献翻译 — a Skill an Agent can call to translate scientific
literature.
**Deliverable:** `bilingual-paper-translator` — a term-locked, paragraph-anchored,
self-checking translation pipeline.
**Format:** text only. No PDFs, no Office binaries, no credentials, no pre-made
answers.

---

## 好任务 — the real problem

Reading a foreign-language paper and translating it are two different jobs, and
general agents conflate them. Given a 15-page PDF and "translate this", a capable
agent returns fluent, confident prose — and that is precisely the problem:

1. **It summarises instead of translating.** Long documents hit the token budget,
   so paragraphs get merged, compressed or quietly dropped.
2. **Terminology drifts.** "residual learning" becomes 残差学习 on page 2, 残差式学习
   on page 5 and 剩余学习 on page 9. Each sentence is defensible; the document is
   not.
3. **Numbers and citations rot.** `152 layers` becomes `125`, `[41]` disappears,
   `3.57%` loses its sign. No reader notices, and the translated claim is now
   false.
4. **Two-column layouts interleave.** Text is read across the gutter, producing
   grammatically perfect sentences assembled from two unrelated columns.
5. **Nothing is checkable.** There is no page anchor, no term table, no statement
   of what could not be read. A reviewer has to re-read the whole paper to find
   out.

That last point is what makes this a worthwhile task rather than a convenience:
the output *looks* finished whether or not it is. The work is not "translate
text" — it is **make the translation auditable**.

## 好作品 — what the skill does

A five-stage pipeline where the model is asked only to do the two things a rule
cannot do, and everything else is deterministic and re-runnable.

```
PDF ──► extract ──► segment ──► glossary lock ──► translate ──► gates ──► result.json
        (text layer) (reading   (term table)      (batched)      (16 rules)  bilingual.md
                     order,                                                              glossary.csv
                     paragraphs,                                                         manual_review.md
                     roles)                                                              verification.json
```

**The deterministic half** (`prepare`, no model calls):

| Script | Job | Why it is a rule, not a prompt |
| --- | --- | --- |
| `extract.py` | rebuild words from glyph gaps; try `pdfplumber` → `fitz` → `pypdf` → `pdftotext` | typeset PDFs carry no space characters; `extract_words()` returns `Providedproperattribution` |
| `segment.py` | measure the page gutter from glyph ink, repair two-column order, drop running heads, group table cells, rebuild paragraphs, classify roles | this is where 串栏 and 漏段 are actually fixed |
| `glossary.py` | mine term candidates with counts and pages, then **enforce** the locked table | a glossary a program checks is not the same object as a glossary a prompt mentions |
| `verify.py` | 16 gates: coverage, numbers, units, percent, citations, cross-refs, formula, negation, hedge, length, glossary, order, status, anchors | "the translation is faithful" is not evidence; "57/57 numerals survived, 0 violations" is |
| `emit_result.py` | assemble `result.json`, adapt to whatever `output_contract` the case declares | unknown fields are set to `null` with a note, never invented |

**The model does two bounded jobs**: choose the locked rendering for a term (one
request over the candidate list), and translate batches of 8–12 paragraphs with
the glossary pasted in verbatim. The budget policy in `SKILL.md §3` keeps a
12-page paper inside 64 requests / 900 s, and stops with budget in hand rather
than claiming 100%.

**Interface**

```bash
python3 scripts/run_all.py prepare --input /input/paper.pdf --case /input/case.json
# model: author glossary.csv, then translate into translations.jsonl
python3 scripts/run_all.py check  --target-lang zh     # exit 0 = no blockers
python3 scripts/run_all.py emit   --case /input/case.json
```

Input: a PDF at `/input`, plus `case.json`. Output: `result.json`,
`bilingual.md`, `glossary.csv`, `verification.json`, `manual_review.md`,
`paras.jsonl` — all under `/app/output`.

**What makes it more than a prompt wrapper**

- *Anchors are structural*: every paragraph has a `pid`, a page and a y-position
  taken from geometry, so "which paragraph is this and where did it come from" is
  never a model's opinion.
- *Gates are falsifiable*: each rule is one line in `reference/quality_gates.md`
  and re-runnable by a reviewer with no model in the loop.
- *The repair loop is targeted*: gates name paragraph ids, and only those are
  re-sent — a failing document converges instead of being regenerated.
- *Honesty is a first-class output*: `status: partial` plus a list of uncovered
  pids is a valid deliverable; a complete-looking translation of a scan that was
  never read is not.

**Conditions and limits** (stated, not hidden): Python 3.9+, standard library
only for all scripts; at least one PDF backend on the system; designed for
scientific prose in two-column or single-column layout. It does not translate
bibliographies, footnotes or figure labels; it does not repair equations; it does
not score itself. Tables with merged-cell headers are reconstructed coarsely, and
figure-rendered tables degrade to text.

## 好效果 — what was actually verified

Two things were measured, both reproducible. **No model-quality score is claimed**,
because one was never produced.

**1. The gates work.** `examples/` runs the same three paragraphs twice: clean and
with seven seeded faults. The clean run passes with zero issues. The faulty run
produces exactly the seven expected findings — and each one is the gate that owns
it:

| Seeded fault | Gate | Severity |
| --- | --- | --- |
| `152` → `125` | `number` | blocker |
| `[41]` removed | `citation` | blocker |
| source copied verbatim | `untranslated` | blocker |
| `3.57%` → `3.57` | `percent` | major |
| `residual learning` → `残差式学习` | `glossary_violation` | major |
| truncated paragraph | `length_ratio` | major |
| plural form `residual nets` | `glossary_violation` | major |

Result: `passed=false, blockers=3, major=5`. A quality report that never fires
proves nothing, so this is the first thing to check.

**2. The pipeline holds on real layouts.** Three openly distributed papers, all
reproducible with the command in `benchmark/observed_runs.md`:

| | Attention (15p) | ResNet (12p) | SAM (30p) |
| --- | ---: | ---: | ---: |
| paragraphs produced | 362 | 642 | 1,212 |
| two-column pages repaired | 2 | 11 | 28 |
| table blocks rebuilt | 3 | 9 | 1 |
| translatable load | 213 | 365 | 380 |
| figure labels excluded | 5 | 163 | 750 |

The load column is the practical result: 213–380 translatable paragraphs fits
18–48 requests at 8–12 per batch, so the budget policy is grounded in measurement
rather than guesswork. SAM's 750 excluded figure labels are the other result —
translating axis ticks would have consumed most of the run and produced nothing
usable.

**3. The comparison that is *not* claimed.** A base-agent vs skill-agent
comparison is specified in `benchmark/comparison_protocol.md` — six metrics, all
recomputable from two output files, with the requirement that the base agent gets
the same model, budget and tools. It is not filled in here, because the platform
runs the formal comparison and a self-reported score would be the exact failure
mode this skill exists to prevent. What is claimed is narrower and checkable:
*the skill's output can be measured this way at all; an unanchored block of
translated prose cannot.*

---

## File map

```
SKILL.md                      the runbook
SUBMISSION.md                 this file
README.md                     install, run, layout
GITHUB_URL.txt                public repository link
scripts/                      extract, segment, glossary, verify, emit, run_all, probe_env
reference/                    output contract, term-lock policy, gates, failure modes
templates/                    glossary and result-schema templates
examples/                     clean run + faulty run, with real reports
benchmark/                    comparison protocol + observed segmentation metrics
```

`README.md` has the 60-second version; `SKILL.md` has the operating detail;
`reference/` has the exact rules.
