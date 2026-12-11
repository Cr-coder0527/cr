---
name: academic-edit-patch
description: >
  Edit academic prose as an exact patch: every change is a literal source span plus
  a replacement, with a type and a reason, and the revised text is the source with
  the edits applied. Use when polishing a manuscript, fixing grammar/tense/article
  errors, improving register, or auditing an edit for changed numbers, dropped
  negations, weakened hedging and paraphrased "before" text. Also use when someone
  needs a tracked-changes record they can check line by line.
  中文触发词：学术语言润色、语法与句法修正、术语一致、学术语气、语义保持、修改记录、逐处理由。
---

# Academic edit patch

Editing a manuscript with a model is easy. Editing it without silently changing
the science is the actual problem.

A model asked to "polish" a paragraph returns smoother prose in which *not
significant* became *significant*, *may improve* became *improves*, and `3.57%`
became `3.6%`. The result reads better, so nobody checks.

This skill models editing as a **patch**, which makes those changes visible:

* each edit names an exact span of the source;
* the revised document is the source **with the edits applied** — not a second
  independent generation;
* numbers, citations, negation and hedging are compared across every edit.

## 1. Workflow

```bash
python3 /skills/weekly-skill/scripts/edit.py prepare --input /input/manuscript.txt --case /input/case.json
# model writes work/edits.json
python3 /skills/weekly-skill/scripts/edit.py check       # exit 0 = no blockers, no majors
python3 /skills/weekly-skill/scripts/edit.py emit --case /input/case.json
```

Outputs, `/app/output`: `result.json`, `revised.md`, `edits.json`, `report.md`.

## 2. Edit shape

```json
{
  "edits": [
    {"id": "e1", "type": "agreement",
     "original": "the cost grow quadratically",
     "replacement": "the cost grows quadratically",
     "reason": "subject-verb agreement: cost is singular"}
  ],
  "revised": "…optional; if given it must equal source+edits…"
}
```

`start` is optional — the position is resolved from `original`. If two edits share
the same `original`, the second one is reported as an overlap rather than guessed.

## 3. Controlled edit types

`grammar`, `agreement`, `article`, `preposition`, `punctuation`, `spelling`,
`tense`, `syntax`, `terminology`, `register`, `clarity`, `concision`,
`transition`, `style`.

Everything except `terminology` is expected to preserve meaning exactly, which is
why the preservation gates apply to all of them.

## 4. Gates

| Gate | Rule | Severity |
| --- | --- | --- |
| `span_not_in_source` | `original` is not a literal substring of the source | blocker |
| `edit_overlap` | two edits cover the same characters | blocker |
| `patch_failed` | the edits cannot be applied in order | blocker |
| `number_changed` | the multiset of numbers differs across an edit | blocker |
| `citation_changed` | citation markers differ across an edit | blocker |
| `polarity_changed` | negation count differs across an edit | blocker |
| `edit_missing_original` | an edit has no `original` | blocker |
| `hedge_weakened` | hedging/attribution dropped, making the claim stronger | major |
| `number_order_changed` | same numbers, different order (swaps referents) | major |
| `type_out_of_vocab` | edit type outside the controlled list | major |
| `reason_missing` | no stated reason | major |
| `revised_mismatch` | supplied `revised` ≠ source+edits | major |
| `no_edits` | the list is empty | minor |

`success` requires zero blockers **and** zero majors. `revised_mismatch` exists so
a stale hand-edited "after" text cannot diverge from the patch that is supposed to
have produced it.

## 5. Why the patch model beats "rewrite the paragraph"

| Rewrite | Patch |
| --- | --- |
| before/after shown as two prose blobs | each change is one span, addressable |
| "the model improved it" | the diff is reproducible by applying the edits |
| a dropped negation is invisible | negation count is compared per edit |
| no audit trail | type + reason per edit, reviewable |
| revised text can drift from the edits | the patch *is* the revised text |

## 6. Failure behaviour

| Situation | Behaviour |
| --- | --- |
| model paraphrases the "before" text | `span_not_in_source`; the fix is to copy the span, not to loosen the check |
| a sentence needs a real rewrite | split it into several span edits, or report it as an author decision |
| numbers must be reordered legitimately | `number_order_changed` is major; state the reason explicitly and accept the flag |
| source is a PDF | `prepare` parses it; paragraph joins are the paragraph model's, not the editor's |

## 7. Example

```
clean : passed=True  edits=5 blockers=0 majors=0
faulty: passed=False edits=5 blockers=4 majors=2
        polarity_changed      "did not measure" -> "measured"
        hedge_weakened        "may improve" -> "improves"
        span_not_in_source    "before" text paraphrased rather than copied
        polarity_changed      "lose the ability" -> "fail to retain" adds a negation
        number_order_changed  "41.2 against 41.0" -> "41.0 against 41.2"
```

## 8. Limits

- Preservation gates cover numbers, citations, negation and hedges — not every
  semantic relation. A change of causal direction with no marker word can pass.
- The patch requires edits to be spans of the source; a rewrite that cannot be
  expressed that way has to be reported as a judgement call.
- Register and clarity are not machine-checkable; only their structural
  consequences are.
