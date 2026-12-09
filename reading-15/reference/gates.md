# Gates

The graph is only as good as the two rules that bind it to the text.

## Binding rules

**`label_not_in_evidence` (blocker).** The normalised node label must appear in the
node's cited paragraph (its evidence quote plus the paragraph text). This is the
gate that stops domain knowledge leaking into the graph: if the paper never writes
"BERT", there is no BERT node.

**`evidence_not_literal` (blocker).** The edge's quote must be a literal substring
of the paragraph it cites, under the shared normalisation (ligatures expanded,
dashes folded, line-break hyphenation removed, whitespace collapsed).

**`edge_endpoints_absent` (major).** At least one endpoint's label must appear in
the edge's evidence or paragraph. Both missing usually means the edge was attached
to the wrong sentence.

## Structural rules

| Gate | Rule | Severity |
| --- | --- | --- |
| `node_unanchored` | node without a pid, or a pid outside the model | blocker |
| `edge_unanchored` | edge without pid/quote | blocker |
| `edge_dangling` | source or target does not exist | blocker |
| `query_dangling` | a query answer cites an unknown node | blocker |
| `duplicate_node_id` | id reused | major |
| `duplicate_label` | two nodes share a normalised label | major |
| `alias_collision` | an alias already belongs to another node | major |
| `node_type_out_of_vocab` / `edge_type_out_of_vocab` | outside the vocabulary | major |
| `too_few_queries` | under three queries | major |
| `query_unanswered` | no answer and not marked `uncertain` | major |
| `many_orphans` | over 30% of nodes carry no edge | minor |

## Why vocabularies are enforced

A free-text relation label (`is related to`, `improves`, `better than`) cannot be
queried or joined. Twelve edge types and nine node types are enough to express the
relations in a methods paper, and rejecting anything else keeps the graph
machine-usable. An out-of-vocabulary label is `major`, not `blocker`: the edge is
still anchored, it just needs remapping.

## Blind spots, stated

- Anchoring proves the sentence exists, not that it entails the relation. Over-
  reading a correct quote is not caught.
- Cross-paper alignment is out of scope; `aliases` is the hook, not a solution.
- Diagram-only relations (arrows in a figure) are invisible to a text-layer parser.
- `many_orphans` is a shape signal, not an error: a paper with one central method
  legitimately produces a star graph with few orphans and a survey can produce many.
