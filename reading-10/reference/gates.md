# Gates

Two rules carry the design: the skeleton must come from the paper, and every
number must appear where the note says it came from.

`success` requires zero blockers **and** zero majors. A major is something a
reviewer would object to, so it cannot sit next to a success claim.

## Anchoring

| Gate | Rule | Severity |
| --- | --- | --- |
| `card_unanchored` | a card field has no supporting pid | blocker |
| `anchor_missing` | a cited pid is not in the paragraph model | blocker |
| `section_unanchored` | a section note cites no paragraph | blocker |
| `anchor_too_thin` | *every* anchor is shorter than 40 characters | major |

`anchor_too_thin` exists because a note anchored only to `ResNet-101` or a heading
has nothing to verify against. One substantial anchor is enough; the gate only
fires when nothing is substantial.

## Numbers

`number_not_in_anchor` (blocker): every numeral in `paper_card.*`, `result`,
`conclusion` and the section fields must appear, after normalisation, in at least
one of the paragraphs the note cites.

Consequences worth stating:

- citing several paragraphs is fine, so legitimate synthesis across a section
  still passes;
- the check is on numerals only, so a qualitative misattribution is not caught;
- `31%` and `31 %` normalise the same, `31` and `31.0` do not.

## Structure

| Gate | Rule | Severity |
| --- | --- | --- |
| `section_not_a_heading` | the cited pid is not a `section_heading` block | major |
| `duplicate_section` | two notes share a normalised title | major |
| `section_empty` | a section note has none of purpose/method/result/conclusion | major |
| `section_coverage` | under 60% of body paragraphs sit under a noted section | major |
| `page_mismatch` | stated page differs from the heading's page | blocker |
| `section_missing_title` | a note has no title | minor |

`section_coverage` is computed by walking the parsed heading tree: each body
paragraph belongs to the heading above it. It catches the "summary of the intro
only" shape without requiring a note for every heading.

## Blind spots

- Understanding is not checked. A note can be perfectly anchored and wrong in
  interpretation.
- Unnumbered headings may be classed as body, which lowers `section_coverage`
  without any real defect — the ratio is reported so a reader can judge.
- Card fields are free text; only anchoring and numerals are enforced.
