# Gates

The suite has one non-negotiable rule and three sharp checks on top of it.

## The rule: `evidence_not_literal` (blocker)

> `norm_quote(quote)` must be a substring of `norm_quote(paragraph[pid].text)`.

Normalisation: ligatures expanded (ﬁ → fi), curly quotes and en/em dashes folded,
line-break hyphenation removed (`informa- tion` → `information`), lowercased,
whitespace collapsed. The same normalisation is applied to both sides, so a quote
copied from a PDF text layer matches even when the layer hyphenates.

Why blocker: a fabricated quote is the one failure that makes the whole record
worthless, and it is invisible to a fluent reader.

## `number_not_in_evidence` (blocker)

Every number in the assertion text must appear in the evidence quote.
Catches the most common fabrication: the sentence is real, the number was added.

## `weak_support` (major)

At least 35% of the claim's content must appear in the quote.

- numbers: all, or the ratio is halved;
- Chinese text: character-bigram containment;
- Latin text: word-set containment.

This is a **floor, not an entailment judgement**. It catches a claim attached to
an unrelated passage. It does not catch a subtle misreading, and the report never
claims otherwise.

## `not_atomic` (major / minor)

Major when the claim contains more than one sentence; minor when it joins
clauses with `and / but / while / whereas / 并且 / 而 / 但 / 且`.

Sentence splitting ignores a period between digits, so `3.57%` is not a boundary,
and requires whitespace plus a capital or CJK character after the terminator.

## `predicate_out_of_vocab` (major)

Twelve allowed predicates, listed in `scripts/build.py`. Free-text predicates
cannot be joined across papers, so an unknown one is reported rather than
silently accepted. Major, not blocker: the assertion is still checkable.

## The rest

| Gate | Severity | Note |
| --- | --- | --- |
| `missing_field` | blocker | any of id/text/predicate/subject/object/pid/quote |
| `pid_missing` | blocker | pid absent from the paragraph model |
| `page_mismatch` | blocker | stated page ≠ model page |
| `duplicate_assertion` | major | same normalised claim twice |
| `duplicate_id` | major | id reused |
| `source_missing` / `source_incomplete` | major | no title, doi or id to follow |
| `too_long` | minor | over 400 characters |

## Blind spots, stated

- Lexical overlap is not entailment; a paraphrase can pass, a correct rewording
  can fail.
- Assertion granularity is a model judgement; only the clear cases are caught.
- Quotes can only be verified against a text layer, so a scan without one yields
  no verifiable assertions at all.
- The vocabulary is domain-neutral; a specialised corpus will need its own.
