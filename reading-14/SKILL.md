---
name: nano-assertion-builder
description: >
  Split a paper's conclusions into atomic, independently checkable assertions and
  bind each one to a literal evidence quote with its page and paragraph anchor.
  Use when a paper must become machine-readable claims — building
  nanopublications, an evidence table, a claim-verification set, or any output
  where "the model says the paper claims X" is not acceptable and the paper text
  must be greppable against the claim. Also use to audit a set of claims for
  invented numbers, fabricated quotes and unsupported assertions.
  中文触发词：Nanopublication、微型出版物、断言拆解、证据绑定、来源元数据、可机器读取结构、断言校验。
---

# Nanopublication builder

An assertion is only worth recording if someone can check it. This skill makes
that check mechanical.

## 1. The rule everything follows

> The evidence quote attached to an assertion must be a **literal substring** of
> the paragraph it cites, after whitespace and ligature normalisation.

A page number proves nothing on its own — a model can attach a plausible page to
a sentence the paper never wrote. A substring either exists in the text layer or
it does not.

On top of that, three checks catch the failure that survives a real quote:

| Check | What it catches |
| --- | --- |
| `number_not_in_evidence` | a claim with a number the quote does not contain |
| `weak_support` | a real quote that does not actually support the claim |
| `not_atomic` | two claims smuggled into one assertion |

## 2. Workflow

```bash
# 1. build the paragraph model the pids refer to (deterministic, no model)
python3 /skills/weekly-skill/scripts/build.py prepare --input /input/paper.pdf --case /input/case.json

# 2. model writes work/assertions.json (or .jsonl) — one object per assertion

# 3. check every assertion against the model
python3 /skills/weekly-skill/scripts/build.py validate            # exit 0 = no blockers

# 4. emit deliverables, mapped onto the case output_contract
python3 /skills/weekly-skill/scripts/build.py emit --case /input/case.json
```

Outputs in `/app/output`: `result.json`, `nanopubs.jsonl`, `report.md`.

## 3. Assertion shape

```json
{
  "id": "a01",
  "text": "Residual learning makes substantially deeper networks easier to train.",
  "predicate": "enables",
  "subject": "residual learning framework",
  "object": "training of substantially deeper networks",
  "pid": "p0001",
  "page": 1,
  "quote": "We present a residual learning framework to ease the training of networks that are substantially deeper than those used previously.",
  "source": {
    "title": "Deep Residual Learning for Image Recognition",
    "authors": ["Kaiming He", "Xiangyu Zhang", "Shaoqing Ren", "Jian Sun"],
    "year": 2016,
    "id": "arXiv:1512.03385"
  }
}
```

`page` is optional (the model fills it from the pid) but if present it must agree.
`source` must carry at least one of title / doi / id, or the chain cannot be
followed.

## 4. Controlled predicate vocabulary

Free-text predicates make a claim corpus unqueryable, so the skill ships twelve
and rejects the rest:

`improves`, `outperforms`, `reduces`, `increases`, `causes`, `enables`, `uses`,
`requires`, `limitation_of`, `consistent_with`, `contradicts`, `measured_on`.

An out-of-vocabulary predicate is `major`, not a blocker: the assertion is still
checkable, it just cannot be joined to other corpora until it is remapped.

## 5. Gates

| Gate | Rule | Severity |
| --- | --- | --- |
| `missing_field` | one of id/text/predicate/subject/object/pid/quote is empty | blocker |
| `pid_missing` | the cited pid is not in the paragraph model | blocker |
| `page_mismatch` | stated page differs from the pid's page | blocker |
| `evidence_not_literal` | quote is not a substring of the cited paragraph | blocker |
| `number_not_in_evidence` | a number in the claim is absent from the quote | blocker |
| `weak_support` | under 35% of the claim's content appears in the quote | major |
| `predicate_out_of_vocab` | predicate not in the vocabulary | major |
| `not_atomic` | more than one sentence, or clauses joined by and/but/而/且 | major / minor |
| `duplicate_assertion` | same normalised claim already present | major |
| `duplicate_id` | id reused | major |
| `source_missing` / `source_incomplete` | no provenance chain | major |
| `too_long` | assertion over 400 characters | minor |

`success` requires zero blockers **and** zero majors.

## 6. How support is measured

`weak_support` compares the claim against its own quote, so a claim cannot cite
a passage that happens to be on the same page:

- every number in the claim must appear in the quote;
- for Chinese, character bigram containment; for Latin text, word-set
  containment;
- the ratio must reach 35%.

This is deliberately crude. It is a **floor**, not a judgement of validity: it
catches a claim paired with an unrelated passage, and it lets a nuanced claim
through. Precision about scientific entailment is left to the reviewer, and the
skill says so rather than pretending.

## 7. Failure behaviour

| Situation | Behaviour |
| --- | --- |
| no text layer | `prepare` reports it; evidence quotes cannot be verified, so `status: partial` and the reason says why |
| pid not in model | blocker; never silently re-anchor to a nearby paragraph |
| quote spans a paragraph boundary | `evidence_not_literal` fires; the fix is to cite the right pid, not to loosen the check |
| model cannot split a sentence cleanly | mark it `not_atomic` and leave it; a wrongly split claim is worse than a coarse one |

## 8. Example

`examples/` contains a clean three-assertion set (`passed`, 0 issues) and an
eight-assertion set with seeded faults. Observed:

```
faulty:  blockers=4  issues=6
         number_not_in_evidence  a04, a06, a07
         evidence_not_literal    a08
         weak_support            a05, a07
clean:   blockers=0  issues=0
```

The faulty set is the important one: it proves each gate fires on the fault it
owns, rather than the report passing everything.

## 9. Limits

- `weak_support` measures lexical overlap, not entailment. A paraphrase can pass
  while a logically equivalent rewording fails.
- Assertion **granularity** remains a model judgement; the skill detects the
  clear cases (two sentences, clause conjunctions) and reports the rest.
- Quotes are checked against the extracted text layer, so a scan without one
  cannot be validated at all.
