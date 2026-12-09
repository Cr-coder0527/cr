# Output contract

`result.json` is the graded artifact. This file documents its schema, and how the
skill maps a case's `output_contract` onto it without inventing anything.

## 1. Top-level shape

```json
{
  "schema": "bilingual-translation-result/v1",
  "case_id": "…",
  "status": "success | partial | failed",
  "status_reason": "…",
  "generated_at": "2026-12-09T10:00:00+00:00",

  "source": { … },
  "target_lang": "zh",
  "translation": { … },
  "glossary": [ … ],
  "structural_elements": { … },
  "verification": { … },
  "verification_issues": [ … ],
  "uncertainty": [ … ],
  "change_log": [ … ],

  "output_contract": { … },
  "output_contract_status": { … },
  "deliverables": { … },
  "runtime_notes": [ … ]
}
```

## 2. `status`

| Value | Meaning | When |
| --- | --- | --- |
| `success` | full coverage, zero blockers | `coverage_ratio == 1.0` and `verification.severity.blocker == 0` |
| `partial` | usable output with named gaps | blockers remain, coverage < 1, or the text layer was thin |
| `failed` | nothing usable | no paragraphs extracted, or zero paragraphs translated |

`status_reason` always says which condition fired. The enum deliberately has no
`complete`/`done` value: this skill never claims a translation is finished, only
that the mechanical gates did not fire.

## 3. `source`

Returned from the extraction report, never re-derived:

| Field | Meaning |
| --- | --- |
| `path` | absolute path of the material actually read |
| `backend` | which extractor ran (`pdfplumber`, `fitz`, `pypdf`, `pdftotext`, `text`) |
| `page_count`, `char_count` | measured, not estimated |
| `has_text_layer` | false when chars/page fell below the threshold |
| `layout_hint` | `two_column_likely` / `single_column_likely` |
| `two_column_pages` | pages whose reading order was actually repaired |
| `table_blocks` | table regions reconstructed |
| `dropped_running_lines` | running headers, footers and page numbers removed |

A reviewer can reproduce the run from these six fields alone.

## 4. `translation.paragraphs[]`

One object per source paragraph, in reading order:

```json
{
  "pid": "p0042",
  "page": 3,
  "role": "body",
  "source": "原文……",
  "target": "译文……",
  "translated": true,
  "anchor": {"page": 3, "role": "body", "top": 245.7, "x0": 50.1, "font_size": 9.96},
  "status": "translated",
  "evidence": "source page 3, body block at y=245.7",
  "uncertainty": {"what": "…", "why": "…"}
}
```

- `pid` + `page` + `anchor` are the identity of the block. They are the reason a
  reviewer can go back to the PDF.
- `translated: false` marks a verbatim structural role. `target` then equals the
  source, and `status` is `verbatim` or `skipped_structural`.
- `uncertainty` is optional and copies through to the top-level list.

## 5. `glossary[]`

The locked table that was enforced, as parsed from `glossary.csv`:

```json
[{"source_term": "residual learning", "target_term": "残差学习",
  "pos": "n", "scope": [], "notes": "…"}]
```

An entry with an empty `target_term` is a term the run could not settle. It is
kept in the output on purpose: a visible gap is information.

## 6. `structural_elements`

Roles that were deliberately not translated, summarised rather than dumped:

```json
{"reference": {"count": 108, "examples": [{"pid": "p0613", "page": 12, "text": "[1] …"}]}}
```

Bibliographies, footnotes and labels inside figures live here.

## 7. `verification`

The gate summary, exactly as `verify.py` produced it. Key fields:

| Field | Meaning |
| --- | --- |
| `passed` | bool — no blockers **and** coverage met the threshold |
| `coverage_ratio` | translated / translatable |
| `severity` | `{blocker, major, minor}` counts |
| `gates` | per-gate severity counts |
| `length_ratio_median` | sanity check on the whole run |

`passed: true` means "the mechanical gates did not fire". It is not a quality
score and must never be presented as one.

## 8. Mapping a case's `output_contract`

The platform's field names are not fixed, so the emitter is adaptive.

1. `case_id` is copied verbatim from the case file (`case_id`, `caseId`, `id` or
   `task_id` — first match wins).
2. `output_contract` is echoed under the same key.
3. For each declared field, the emitter looks for a canonical match:

| Canonical | Contract aliases recognised |
| --- | --- |
| `translation` | `translation`, `bilingual`, `bilingual_paragraphs`, `paragraphs`, `translated_paragraphs`, `main_result`, `result` |
| `glossary` | `glossary`, `terms`, `term_table`, `term_glossary` |
| `evidence` | `evidence`, `sources`, `citations`, `anchors`, `evidence_map` |
| `uncertainty` | `uncertainty`, `uncertainties`, `unknowns`, `limitations` |
| `verification` | `verification`, `checks`, `quality`, `self_check` |
| `change_log` | `change_log`, `changes`, `repairs`, `revisions` |
| `status` | `status`, `run_status` |

4. A declared field with no match is written as `null`, and
   `output_contract_status[field]` records
   `"not produced by this skill; left null rather than invented"`.

That last rule is the important one. Fabricating a plausible value for an unknown
contract field would be the easiest way to look complete and the fastest way to
fail review.

## 9. `deliverables`

Relative paths of the companion files, so a consumer does not have to guess:

```json
{"bilingual_markdown": "bilingual.md", "glossary_csv": "glossary.csv",
 "verification_json": "verification.json", "manual_review_markdown": "manual_review.md",
 "paragraph_model_jsonl": "paras.jsonl"}
```

## 10. What is deliberately absent

- no model name, token count or timing — the platform records those, and a
  self-reported number would be unverifiable
- no benchmark score, no "accuracy", no percentage quality claim
- no hidden test results
- no credentials, paths into the author's home directory, or absolute paths
  outside `/app` and `/input`

## 11. Minimal validity check

```bash
python3 - <<'PY'
import json
r = json.load(open("/app/output/result.json"))
assert r["case_id"], "case_id missing"
assert r["status"] in {"success", "partial", "failed"}
assert r["translation"]["paragraph_count"] == len(r["translation"]["paragraphs"])
assert all(p.get("pid") and p.get("page") is not None for p in r["translation"]["paragraphs"])
assert r["verification"]["passed"] == (r["verification"]["severity"].get("blocker", 0) == 0)
print("result.json valid:", r["status"], r["translation"]["translated_count"], "paragraphs")
PY
```
