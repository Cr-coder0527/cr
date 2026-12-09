# Gates

Editing is a patch. Every gate below exists because a rewrite hides one of these
changes.

## Application gates (blocker)

| Gate | Rule |
| --- | --- |
| `span_not_in_source` | `original` must be a literal substring of the source |
| `edit_overlap` | two edits may not cover the same characters |
| `patch_failed` | the edits must apply in position order without a gap |
| `edit_missing_original` | an edit without `original` cannot be applied or checked |

Positions are resolved from the text, then sorted by position — *not* by list
order or span length, because a short edit later in a paragraph would otherwise be
applied first and push the cursor past an earlier one.

## Preservation gates

| Gate | Rule | Severity |
| --- | --- | --- |
| `number_changed` | the multiset of numbers must be identical across the edit | blocker |
| `citation_changed` | `[12]`, `(Smith et al., 2020)` markers must be identical | blocker |
| `polarity_changed` | negation count must be identical | blocker |
| `hedge_weakened` | hedging/attribution count must not decrease | major |
| `number_order_changed` | same multiset but different order | major |

`number_order_changed` exists because `41.2 against 41.0` → `41.0 against 41.2`
passes a multiset check while swapping which system scored what.

`hedge_weakened` is major, not blocker: dropping *may* strengthens the claim, which
is a scientific problem but not a numbers problem. It is still reported on every
occurrence.

## Authoring gates

| Gate | Rule | Severity |
| --- | --- | --- |
| `type_out_of_vocab` | type outside the 14 allowed values | major |
| `reason_missing` | no stated reason | major |
| `revised_mismatch` | supplied `revised` ≠ source + edits | major |
| `no_edits` | empty edit list | minor |

`revised_mismatch` is the gate that keeps two artifacts from drifting: if someone
edits the "after" text by hand, the patch no longer produces it and the report says
so.

## Blind spots, stated

- A change of causal direction with no marker word (*X correlates with Y* → *X
  drives Y*) passes every gate.
- Terminology edits legitimately change words; only numbers and citations are
  protected there.
- Register and clarity are not measurable; the skill reports structural facts and
  lets a reviewer judge style.
- If a paragraph needs a true rewrite rather than span edits, the honest move is
  to say so and let a human write it — not to widen the patch model.
