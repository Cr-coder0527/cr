# Gates

Four mechanical rules, plus a small heuristic aimed directly at the rubric's
"empty scaffolding" clause.

## Sourcing

| Gate | Rule | Severity |
| --- | --- | --- |
| `citation_undefined` | every `citations` key exists in the supplied library | blocker |
| `fact_ref_undefined` | every `fact_ids` entry exists in the fact sheet | blocker |
| `number_not_in_facts` | every number appears in a cited fact, or anywhere in the sheet | blocker |
| `evidence_id_unknown` | every contribution evidence id exists in the inventory | blocker |
| `contribution_without_evidence` | every contribution lists at least one evidence id | blocker |

**Citation markers are stripped before numbers are extracted.** A paragraph citing
`[1]` contains the number 1; without stripping, the number gate fires on every
citation and becomes noise. This was a real defect found by running the gate against
a normal document.

## Structure

| Gate | Rule | Severity |
| --- | --- | --- |
| `untagged_claim` | an uncited paragraph must carry `judgement: true` | major (blocker in related work) |
| `section_missing` / `section_empty` | both sections present and non-empty | major |
| `no_contributions` / `contribution_empty` | contribution statements exist | major |
| `orphan_citation` | every library entry is cited | minor |

Related work is held to a stricter standard than the introduction because an
uncited related-work paragraph is almost always an unsourced claim about someone
else's method.

## Empty scaffolding (minor)

Patterns flagged in both languages:

- Chinese: 近年来…受到广泛关注, 发挥着重要作用, 随着…的快速发展, 越来越多的学者
- English: in recent years … widely, has attracted (widespread) attention,
  with the rapid development of, plays an important role, more and more researchers

Minor, because one transition phrase is not a defect. But a paragraph built only
from these is exactly what the rubric rejects, and flagging makes it visible before
review.

## Blind spots

- Whether a source actually supports a sentence is not checked — only that the key
  resolves.
- The fact sheet comes from the case; this skill does not extract facts from the
  paper.
- A synthesised sentence may draw numbers from several facts; the gate takes the
  union, so a number taken out of context across two facts can pass.
- The boilerplate list is finite and English/Chinese only.
