---
name: evidence-bound-knowledge-graph
description: >
  Build a knowledge graph from a paper in which every node is named in the text and
  every edge carries a literal evidence quote, then answer real queries over it and
  mark the ones the graph cannot answer. Use when a paper must become a queryable
  entity/relation structure, when claims about relations must be traceable to a
  sentence, or when auditing a graph for invented entities, dangling edges and
  relations inferred from co-occurrence rather than stated.
  中文触发词：文献知识图谱构建、实体关系抽取、别名归一、来源绑定、图谱查询、增量更新。
---

# Evidence-bound knowledge graph

A graph whose nodes are plausible words and whose edges are co-occurrence is a
diagram, not a knowledge base. Two rules hold this one down:

1. **A node must be named in the text.** Its label has to appear in the paragraph
   its evidence cites — so a concept the model knows from the field, but this paper
   never mentions, cannot become a node.
2. **An edge must quote a sentence.** The quote must be a literal substring of the
   cited paragraph, so "they appear in the same paragraph" cannot pass as a
   relation.

Queries are part of the deliverable. A graph that answers nothing has no value,
and a query the graph cannot answer must say `uncertain` rather than produce a
confident empty answer.

## 1. Workflow

```bash
python3 /skills/weekly-skill/scripts/graph.py prepare --input /input/paper.pdf --case /input/case.json
# model writes work/graph.json
python3 /skills/weekly-skill/scripts/graph.py validate        # exit 0 = no blockers, no majors
python3 /skills/weekly-skill/scripts/graph.py emit --case /input/case.json
```

Outputs, `/app/output`: `result.json`, `graph.json`, `report.md`.

## 2. Graph shape

```json
{
  "nodes": [
    {"id": "n_sparse", "label": "sparse attention", "type": "method",
     "aliases": ["sparse-attention"],
     "evidence": {"pid": "p0003", "quote": "We introduce sparse attention, …"}}
  ],
  "edges": [
    {"id": "e1", "source": "n_sparse", "target": "n_gov", "type": "evaluated_on",
     "evidence": {"pid": "p0009", "quote": "On the GovReport benchmark sparse attention …"}}
  ],
  "queries": [
    {"id": "q1", "question": "…", "answer_node_ids": ["n_gov", "n_rouge"],
     "answer": "GovReport, 41.2 ROUGE-L."},
    {"id": "q4", "question": "…", "uncertain": true,
     "answer": "Not reported in this excerpt."}
  ]
}
```

`page` is filled from the pid automatically.

## 3. Controlled vocabularies

Node types: `researcher`, `method`, `dataset`, `metric`, `task`, `concept`,
`conclusion`, `material`, `system`.

Edge types: `uses`, `evaluated_on`, `improves_over`, `outperforms`,
`compares_with`, `supports`, `contradicts`, `part_of`, `produces`, `requires`,
`limited_by`.

Direction matters: `source --type--> target` reads as a sentence, and the gate
checks that at least one endpoint's label appears in the edge's evidence.

## 4. Gates

| Gate | Rule | Severity |
| --- | --- | --- |
| `empty_graph` | no nodes | blocker |
| `node_missing_field` | node without id or label | blocker |
| `node_unanchored` | node with no evidence pid, or a pid not in the model | blocker |
| `label_not_in_evidence` | the label is absent from the cited paragraph | blocker |
| `edge_unanchored` | edge with no evidence pid/quote | blocker |
| `edge_dangling` | source or target node does not exist | blocker |
| `evidence_not_literal` | the quote is not a substring of the cited paragraph | blocker |
| `query_dangling` | a query answer cites an unknown node | blocker |
| `node_type_out_of_vocab` / `edge_type_out_of_vocab` | type not in the vocabulary | major |
| `duplicate_label` / `alias_collision` | two nodes for one object, or an alias already owned | major |
| `edge_endpoints_absent` | neither endpoint appears in the evidence | major |
| `too_few_queries` | fewer than three queries | major |
| `query_unanswered` | a query has no answer and is not marked `uncertain` | major |
| `many_orphans` | more than 30% of nodes carry no edge | minor |

`success` requires zero blockers **and** zero majors.

## 5. Alias merging

`duplicate_label` and `alias_collision` prefer *recorded* merging to silent
merging: put the variant in `aliases` on the surviving node. Two nodes with the
same normalised label are rejected because a downstream query would otherwise
return half an answer.

## 6. Failure behaviour

| Situation | Behaviour |
| --- | --- |
| no text layer | `prepare` reports it; labels cannot be verified, `status: partial` |
| a node is real but not in this excerpt | drop it; the graph is about this paper, not the field |
| a relation is only implied | do not assert it — record the observation under a `concept` node or omit it |
| a query cannot be answered | `uncertain: true` with a reason; never a confident empty answer |

## 7. Example

```
clean : passed=True  nodes=5 edges=4 blockers=0 majors=0
faulty: passed=False blockers=3 majors=3
        label_not_in_evidence   node "BERT" invented for a paper that never mentions it
        evidence_not_literal    edge quote rewritten rather than copied
        edge_dangling           edge points at a node that does not exist
        node_type_out_of_vocab  type "technique"
        duplicate_label         "Sparse  Attention" duplicates "sparse attention"
        too_few_queries         2 queries provided, 3 required
```

## 8. Limits

- Edge semantics are checked by vocabulary and anchoring, not by entailment: a
  correctly quoted sentence can still be over-read.
- Entity alignment across multiple papers is out of scope; this skill builds one
  paper's graph. The `aliases` field is the hook for later alignment.
- Figure-only relations (arrows in a diagram) are not captured.
