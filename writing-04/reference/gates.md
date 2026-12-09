# Gates

The relation is checked in both directions, plus against the manuscript's own
reference list.

## Body → library

| Gate | Rule | Severity |
| --- | --- | --- |
| `citation_unresolved` | a `[n]` in the body is mapped to no reference | blocker |
| `citation_dangling` | a citation's key is absent from the library | blocker |
| `marker_not_in_text` | a declared marker does not occur in the body | blocker |

## Library → body

| Gate | Rule | Severity |
| --- | --- | --- |
| `orphan_reference` | an entry is never cited | major |
| `numbering_gap` | numeric markers skip a value | major |

## Library ↔ manuscript reference list

| Gate | Rule | Severity |
| --- | --- | --- |
| `reference_list_missing` | cited number absent from the document's own list | blocker |
| `reference_list_orphan` | listed number never cited | major |

This pair is what makes the skill useful on a real submission: a library can be
perfectly self-consistent and still disagree with the PDF it describes.

## Identity

| Gate | Rule | Severity |
| --- | --- | --- |
| `reference_missing_key` / `duplicate_key` | missing or reused key | blocker |
| `duplicate_reference` | equal DOI, or equal normalised title + year | major |
| `missing_metadata` | title, authors or year empty | major |
| `type_out_of_vocab` | type outside the allowed set | major |
| `doi_format` | DOI not `10.\d{4,9}/…` | minor |

Normalisation for title comparison removes case, punctuation and all whitespace,
which is what makes "Attention Is All You Need" and "Attention is all you need"
collide. Merging is *reported*, never performed silently.

## Export

| Gate | Rule | Severity |
| --- | --- | --- |
| `bibtex_unbalanced` | braces do not balance | blocker |
| `bibtex_unknown_type` | unknown `@type` | minor |

## Blind spots

- Author-year markers are collected but not matched to entries; a numeric style
  manuscript is fully checked, an author-year one only partly.
- Duplicates whose titles differ substantively (translated titles, abbreviated
  venue names) are not detected.
- "Does this citation actually support this sentence" is a semantic question and
  is out of scope — the report says so rather than implying otherwise.
