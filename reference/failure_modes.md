# Failure modes

The governing rule: **an unread paragraph must look unread.** Silent guessing is
the only unrecoverable failure, because nothing downstream can detect it.

Each row below is a condition the pipeline can actually detect, the signal it
uses, and the behaviour it must produce.

---

## 1. No text layer (scanned PDF)

**Signal** — `extraction.json` has `chars_per_page < 120`, so
`has_text_layer: false`.

**Behaviour**

1. If the runtime declares an OCR tool (`tesseract`, `ocrmypdf`, or the platform's
   `ocr-tool`), run it and record the OCR pass in `source`.
2. If not, do **not** translate. Emit `status: "partial"` with a reason naming the
   pages and listing them in `uncertainty`.
3. Never synthesise page text from the title, the abstract visible in a
   screenshot, or the filename.

**What a reviewer sees** — `source.has_text_layer: false`, `chars_per_page`, and
the affected pages. That is actionable; a plausible translation of a PDF that was
never read is not.

---

## 2. Encrypted or password-protected PDF

**Signal** — every backend raises; `extraction.json.attempts` lists each failure,
typically `encrypted PDF and empty password failed`.

**Behaviour** — `status: "failed"`, `error` carries the real message, and the run
stops. Do not try password lists, and do not fall back to a different file.

---

## 3. No PDF backend available

**Signal** — `probe_env.py` reports every module missing and `pdftotext` absent;
`attempts` shows `No module named …` for each.

**Behaviour** — report it. Do not attempt to parse PDF bytes by hand: a
hand-rolled reader produces mojibake that is worse than no output, because it
looks like text.

---

## 4. Two-column reading order not repaired

**Signal** — `segmentation.json` has `two_column_pages: 0` while
`extraction.json` has `layout_hint: "two_column_likely"`.

**Cause** — the gutter could not be measured: a figure occupies the middle of
every page, or the backend returned no geometry (`pypdf`, `pdftotext`).

**Behaviour** — continue, but:

- set `status: "partial"`;
- `status_reason` names the condition;
- because the columns may interleave, every paragraph containing a suspicious
  short-word run is listed in `manual_review.md`.

**Do not** present interleaved text as a clean translation. Interleaved prose
reads fluently and is wrong, which is the worst possible combination.

---

## 5. Equations submerged in prose

**Signal** — a `body` paragraph with a high ratio of symbols to letters, or a
`figure_text` block adjacent to a numbered equation.

**Behaviour** — carry the formula text verbatim, mark the paragraph
`status: "partial"`, and list it for manual review. A formula is preserved or
reported, never reconstructed: inventing `f(x) = …` from layout is fabrication.

---

## 6. Figure labels captured as text

**Signal** — `role: "figure_text"` (small type, not at the foot of the page).

**Behaviour** — excluded from translation by design and summarised under
`structural_elements`. On figure-dense papers this can be a large share of
extracted blocks (a 30-page figure-heavy paper produced 721 such blocks), which
is exactly why they must not consume translation budget.

---

## 7. Running headers and footers leaking into body text

**Signal** — a line repeated on ≥ 3 pages inside the top 8.5% or bottom 8.5% of
the page, or a bare page number.

**Behaviour** — removed before segmentation and counted in
`segmentation.dropped_line_count`, with the removed lines listed so a reviewer can
check the rule did not eat real content.

---

## 8. Margin stamps and line numbers

**Signal** — a glyph run shorter than four characters, entirely left of the
char-weighted text-block edge.

**Behaviour** — dropped. The rule is deliberately narrow: long rows are never
clipped, because a paragraph legitimately starting near the block edge must not
lose characters. (An earlier, wider version of this rule silently deleted the
first two letters of ordinary paragraphs — a good example of why the guard is
narrow.)

---

## 9. Terminology disagreement

**Signal** — `glossary_unresolved`, or a `glossary_violation` that survives two
repair rounds.

**Behaviour** — leave the term open and say so. Preferred order: re-translate with
the row quoted verbatim → correct the rendering in place → unlock the term with a
note. Never resolve it by deleting the source term from the translation.

---

## 10. Budget exhausted

**Signal** — fewer than 4 model requests remain before translating all
translatable paragraphs.

**Behaviour**

1. translate in priority order (`title` → `section_heading` → `body` → `caption`
   → tables);
2. stop with budget still in hand;
3. `status: "partial"`, and `verification_issues` lists the uncovered pids via the
   `coverage` gate;
4. write `change_log` with a `budget_exhausted` entry naming the last pid.

A complete, verified 70% with an honest status is worth more than a 100% claim
that cannot be checked.

---

## 11. Service failure mid-run

**Signal** — a batch request times out or errors.

**Behaviour** — skip the batch, record it in `change_log`, continue with the next
batch. A failed batch is a named gap, not a reason to abandon the whole document.
Re-attempt at most once per batch.

---

## 12. `case.json` has an unfamiliar shape

**Signal** — no `case_id`, no `output_contract`, or a contract whose field names
are unknown.

**Behaviour** — the emitter is adaptive:

- `case_id` is taken from `case_id`, `caseId`, `id` or `task_id`;
- unknown contract fields are written as `null` with
  `output_contract_status[field]` explaining why;
- the canonical payload is emitted regardless.

Inventing a value for an unrecognised field is the fastest way to look complete
and the easiest thing for a reviewer to disprove.

---

## 13. Fewer than five paragraphs extracted

**Signal** — `segmentation.warnings` contains "very few paragraphs extracted".

**Behaviour** — treat as a probable text-layer problem: go back to §1 rather than
translating four paragraphs and reporting `success`.

---

## Severity of the failure, not of the gate

A useful distinction when writing `status_reason`:

| Failure | `status` |
| --- | --- |
| no text layer, but OCR or a stated gap | `partial` |
| no backend, encrypted, nothing extracted | `failed` |
| order unrepaired on some pages | `partial` |
| blockers remain after repair | `partial` |
| unknown contract fields | does not change `status`; recorded per field |

`success` requires full coverage and zero blockers. Nothing else qualifies.
