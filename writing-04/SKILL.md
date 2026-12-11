---
name: citation-reconciler
description: >
  Reconcile a manuscript's in-text citations with its reference library: resolve
  every marker, find orphan and dangling entries, detect duplicates across preprint
  and proceedings versions, check numbering continuity, validate metadata and
  export BibTeX. Use when a paper needs its bibliography verified before
  submission, after inserting or deleting references, when numbering has drifted,
  or when the same work appears twice under different metadata.
  中文触发词：参考文献与引用管理、引用插入位置、编号更新、文献去重、BibTeX 导出、正文与文末一致性。
---

# Citation reconciler

Every long manuscript drifts in two directions at once: a `[27]` in the body with
no entry, and an entry 12 nobody cites. After a deletion, numbering skips. After a
copy-paste, the same paper appears twice — once as a preprint, once as the
proceedings version, with different casing and no shared identifier.

This skill checks the relation **in both directions** and exports a library that
another tool can consume.

## 1. Workflow

```bash
python3 scripts/refs.py prepare --input /input/manuscript.txt --case /input/case.json
#   -> writes work/body.txt and work/references_block.txt, prints what it found

# 0. ALWAYS start here: build the library from the manuscript's own reference
#    list, so a complete and self-consistent deliverable exists before any model
#    work. Authors that cannot be split safely are marked `authors_unknown`.
python3 scripts/refs.py bootstrap

# 1. review and correct entries with the model
python3 scripts/refs.py check     # exit 0 = no blockers, no majors
python3 scripts/refs.py emit --case /input/case.json
```

Outputs, `/app/output`: `result.json`, `references.bib`, `library.json`,
`report.md`.

## 2. Library shape

```json
{
  "references": [
    {"key": "vaswani2017", "type": "inproceedings", "title": "Attention is all you need",
     "authors": ["A. Vaswani", "N. Shazeer"], "year": 2017, "venue": "NeurIPS",
     "doi": "10.5555/3295222.3295349"}
  ],
  "citations": [
    {"marker": "[1]", "key": "vaswani2017", "numbers": [1]}
  ]
}
```

`numbers` lets the skill match numeric bracket markers; `marker` is the literal
string that must appear in the body.

## 3. Gates

| Gate | Rule | Severity |
| --- | --- | --- |
| `citation_unresolved` | a bracket marker in the body maps to no reference | blocker |
| `citation_dangling` | a citation points at a key not in the library | blocker |
| `marker_not_in_text` | a declared marker does not occur in the body | blocker |
| `reference_missing_key` / `duplicate_key` | missing or reused citation key | blocker |
| `reference_list_missing` | cited number absent from the document's own reference list | blocker |
| `bibtex_unbalanced` | braces do not balance in the exported BibTeX | blocker |
| `orphan_reference` | an entry is never cited | major |
| `duplicate_reference` | same DOI, or same normalised title+year | major |
| `missing_metadata` | title / authors / year empty | major |
| `numbering_gap` | numeric markers skip a value | major |
| `reference_list_orphan` | listed in the bibliography but never cited | major |
| `type_out_of_vocab` | entry type outside the allowed set | major |
| `doi_format` | DOI does not match `10.\d{4,9}/…` | minor |
| `bibtex_unknown_type` | an `@type` the parser does not know | minor |

`success` requires zero blockers **and** zero majors.

## 3b. Why bootstrap first

The deliverable here *is* the library. `bootstrap` parses the manuscript's own
reference list into numbered entries, maps every in-text marker onto a key, and
records authors as `authors_unknown` when the split is unsafe. That gives a
complete, checkable library on the first run; the model then corrects titles,
authors and venues. An entry whose authors were guessed is worse than one honestly
marked unknown.

## 4. Duplicate detection

Two independent signals, because neither is enough alone:

- **DOI equality** — precise, but most entries have no DOI.
- **Normalised title + year** — case, punctuation and spacing removed, so
  "Attention Is All You Need" (2017) and "Attention is all you need" (2017) are the
  same work.

The pair catches the common real case: the same paper entered once from arXiv and
once from the proceedings. Merging is reported, never done silently — the library
the model supplied is what gets emitted.

## 5. Both directions, on purpose

Checking only "does every marker resolve" leaves orphan entries invisible.
Checking only "is every entry cited" leaves body markers pointing at nothing.
The skill runs both and also compares against the document's own reference list,
so a library that is internally consistent but inconsistent with the manuscript is
still reported.

## 6. Failure behaviour

| Situation | Behaviour |
| --- | --- |
| manuscript has no reference section | `has_reference_block: false`; body-side checks still run |
| reference list numbering is not `[n]` | the parser falls back to `n.` form; if neither matches, entries are indexed by order |
| author-year style manuscript | markers are collected but cannot resolve to numeric numbers; the library check still runs |
| a work is genuinely cited twice under two keys | `duplicate_reference` is major; merge them and say why |

## 7. Example

```
clean : passed=True  refs=3 citations=3 blockers=0 majors=0
faulty: passed=False refs=5 citations=4 blockers=5 majors=7
        citation_unresolved     body cites [5], no such entry
        reference_list_missing  [5] absent from the reference list too
        citation_dangling       citation key `zaheer2020x` does not exist
        marker_not_in_text      the [3] it replaced is no longer in the body
        duplicate_reference     preprint + proceedings of the same 2017 paper
        orphan_reference        two entries never cited
        missing_metadata        `year` empty
        type_out_of_vocab       `website`
        numbering_gap           [3, 4] skipped
```

## 8. Limits

- Author-year resolution is collected, not matched to entries; numeric style is
  fully checked.
- Duplicate detection cannot see two entries whose title words differ (translated
  titles, abbreviated conference names).
- The BibTeX exporter emits `misc` when the type is unknown, so a downstream
  build will not fail, but the report flags it.
