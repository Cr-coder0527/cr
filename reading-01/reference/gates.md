# Gates

Every gate is a rule, not a judgement. Given the same PDF and the same backend it
produces the same verdict, which is why a reviewer can argue with it.

`success` requires **zero blockers and zero majors**. A major finding is
something a reviewer would object to, so it cannot coexist with a success claim.

| Gate | Rule | Severity | Blind spot |
| --- | --- | --- | --- |
| `text_layer` | `chars_per_page` below threshold | blocker | a scan with a thin but real text layer passes; report `chars_per_page` alongside |
| `page_coverage` | a page with text yields no block | major (1 page: minor) | a legitimately blank page counts as missing |
| `page_anchor` | every block has `page` and `bbox` | blocker | anchors exist but may point at a coarse box |
| `order` | `order` monotonic, pages non-decreasing, pids unique | blocker / major | monotonic order can still be *wrongly* ordered within a page |
| `column_span_review` | paragraph straddles the measured gutter | minor | cannot distinguish a full-width abstract from merged columns; reported, not failed |
| `heading_hierarchy` | heading level jumps by more than one | minor | unnumbered headings get `number: null` and cannot be checked |
| `table_integrity` | row cell count differs from header by more than 1, or empty cells | minor | a table rendered as a vector figure has no cells at all |
| `running_head` | removed header text reappears in a body block | major | headers that vary per page (alternating left/right) may not be detected as repeats |
| `char_retention` | kept characters / extracted characters < 0.94 | major | padding added elsewhere can mask real loss |

## Why there is no "quality score"

A parse either points at the page or it does not. Adding a 0–100 score would mean
asking a model to grade a deterministic artifact, and the number would be
unreproducible. `verification.issue_count` and the gate table are the honest
substitute: they say exactly what fired, where, and why.

## Interpreting the report

| Observation | Reading |
| --- | --- |
| `text_layer` blocker | stop; OCR or declare partial |
| `char_retention` major | text was dropped between extraction and the model — investigate before using |
| `column_span_review` minors | read those pids against the page; they are the only place order could be wrong |
| many `heading_hierarchy` minors | the paper uses unnumbered or irregular headings; the tree is still usable but not authoritative |
| `table_integrity` minors | cell geometry was partial; the row text is intact but the grid is not |
