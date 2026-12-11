---
name: grounded-intro-related-work
description: >
  Draft an introduction and related-work section in which every citation resolves to
  the supplied library, every number comes from a supplied fact, every contribution
  points at a real evidence id, and uncited paragraphs must be declared as author
  judgement. Use when writing or auditing a paper's opening sections, when related
  work has become per-paper paraphrase rather than a comparison, or when empty
  "widespread attention" scaffolding needs to be caught before review.
  中文触发词：引言与相关工作写作、研究背景、相关工作分组比较、研究空白、贡献表述、引用覆盖。
---

# Grounded introduction and related work

Two failure modes dominate these sections, and both are invisible to a fluent
reader.

**Empty scaffolding.** "In recent years, X has attracted widespread attention" is
true of every paper in the field, so it establishes nothing. The rubric names the
opposite requirement: 立得住 — the background must point at a specific unresolved
problem.

**Unsupported assertion.** A related-work paragraph states what each prior method
does and where it fails, with no citation — or with a citation to a paper that is
not in the library at all.

## 1. Workflow

```bash
python3 scripts/intro.py prepare --input /input/facts.json --case /input/case.json
#   -> prints the fact ids, the evidence inventory and the library keys

# 0. ALWAYS start here: a schema-valid draft built from the supplied facts,
#    library and evidence ids. Never ship an empty draft.
python3 scripts/intro.py bootstrap

# 1. rewrite the prose with the model (this is where the quality comes from)
python3 scripts/intro.py check        # exit 0 = no blockers, no majors
python3 scripts/intro.py emit --case /input/case.json
```

Outputs, `/app/output`: `result.json`, `intro.json`, `report.md`.

## 2. Draft shape

```json
{
  "sections": [
    {"name": "introduction", "paragraphs": [
      {"id": "i1", "text": "… [1].", "citations": ["vaswani2017"], "fact_ids": ["f1"]},
      {"id": "i3", "text": "We introduce …", "citations": [],
       "fact_ids": ["f4"], "judgement": true}
    ]},
    {"name": "related_work", "paragraphs": [ … ]}
  ],
  "contributions": [
    {"id": "c1", "text": "…", "evidence_ids": ["sec:method", "eq:router"]}
  ]
}
```

`citations` holds library keys, not the literal `[1]`. `fact_ids` point into the
supplied fact sheet. `judgement: true` is the only way a paragraph may be
uncited.

## 2b. Why bootstrap first

A drafting task scores near zero when the model returns nothing usable. `bootstrap`
assembles the skeleton from material the case actually supplied — one introduction
paragraph per fact (carrying its `fact_id`), one related-work sentence per library
entry (carrying its citation key), one contribution per evidence id — so the
artifact is complete and every claim is already anchored. The model then rewrites
the prose; if it under-delivers, the structure survives.

## 3. Gates

| Gate | Rule | Severity |
| --- | --- | --- |
| `citation_undefined` | a citation key is not in the library | blocker |
| `fact_ref_undefined` | a `fact_ids` entry does not exist | blocker |
| `number_not_in_facts` | a number appears in no cited fact (nor anywhere in the sheet) | blocker |
| `contribution_without_evidence` | a contribution lists no evidence id | blocker |
| `evidence_id_unknown` | an evidence id is not in the supplied inventory | blocker |
| `untagged_claim` | a paragraph has no citation and is not `judgement: true` (blocker in related work) | major / blocker |
| `section_missing` / `section_empty` | introduction or related work absent/empty | major |
| `no_contributions` / `contribution_empty` | no contribution statements | major |
| `boilerplate_opener` | 近年来受到广泛关注 / has attracted widespread attention / plays an important role … | minor |
| `orphan_citation` | a library entry is never cited | minor |

## 4. Why citation markers are stripped before the number gate

A paragraph citing `[1]` contains the number 1. Counting it as a measurement makes
the gate fire on every citation — the skill would be useless. Citation brackets are
removed from the text before numbers are extracted, so only real measurements are
checked.

This was a real bug found while building the skill, and it is the kind of thing that
gets shipped when a gate is written but never run against a normal document.

## 5. Empty scaffolding

The rubric calls out the "widespread attention" shape by name, so a small pattern
set flags it in both languages:

- 近年来…受到广泛关注 / 发挥着重要作用 / 随着…的快速发展 / 越来越多的学者
- in recent years … widely/widespread / has attracted (widespread) attention /
  with the rapid development of / plays an important role / more and more researchers

`minor`, because a single transitional phrase is not a defect — but a paragraph
built entirely from them is exactly what the rubric rejects, and now it is visible.

## 6. Failure behaviour

| Situation | Behaviour |
| --- | --- |
| no library supplied | key checks are skipped rather than firing on every citation |
| no evidence inventory | evidence ids are not checked, and the report says the inventory was empty |
| a claim genuinely has no source | mark `judgement: true`; it then counts as author judgement, not as evidence |
| a number is synthesised from several facts | list all the fact ids it came from; the union is what must contain it |

## 7. Example

```
clean : passed=True  blockers=0 majors=0
faulty: passed=False blockers=5 majors=2
        citation_undefined          `ghost2023` not in the library
        fact_ref_undefined          fact id `f99`
        number_not_in_facts         "5% of the memory" appears in no fact
        evidence_id_unknown         `fig:missing`
        contribution_without_evidence  a contribution with no evidence id
        section_missing             related_work dropped
        untagged_claim              uncited related-work paragraph
        boilerplate_opener          近年来…广泛关注
        orphan_citation             `tay2021` never cited
```

## 8. Limits

- The fact sheet is assumed to be supplied by the case; the skill does not extract
  facts from the paper itself (the reading skills do that).
- Citation *appropriateness* — whether this source really supports this sentence —
  is not judged; only resolvability.
- The boilerplate list is a heuristic; a genuinely apt transition will not match it,
  and an unusual empty opener may pass.
