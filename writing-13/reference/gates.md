# Gates

Every gate targets a failure that a successful compile does not report.

## Structure

| Gate | Rule | Severity |
| --- | --- | --- |
| `brace_unbalanced` | `{`/`}` must balance, ignoring `\{` `\}` | blocker |
| `environment_unbalanced` | `\begin{x}` must close with `\end{x}` in stack order | blocker |
| `math_unbalanced` | even number of unescaped `$` per line; `\[` count equals `\]` | blocker |

The environment check is a stack, not a count, so `\end{table}` closing
`\begin{document}` is reported as the mismatch it is.

## References

| Gate | Rule | Severity |
| --- | --- | --- |
| `undefined_reference` | every `\ref`/`\eqref`/`\autoref`/`\pageref` has a `\label` | blocker |
| `undefined_citation` | every `\cite` key exists in a supplied `.bib` | blocker |
| `duplicate_label` | a label appears once | major |
| `unused_label` | a label is referenced somewhere | minor |

`undefined_citation` is skipped entirely when no `.bib` is supplied: without keys
every citation would fail, which is noise rather than a finding.

## Tables

`tabular_column_mismatch` (major): a row's `&` count must equal the column count in
the spec. Rule commands (`\toprule`, `\midrule`, `\bottomrule`, `\hline`,
`\endhead`, `\endfoot`) occupy their own row and are stripped before counting —
otherwise every booktabs table reports a false positive.

Column counting handles `l c r p m b X` and ignores `|` and `@{…}`.

## Packaging

`include_missing` (blocker): `\input`, `\include`, `\includegraphics`,
`\bibliography` and `\addbibresource` targets must exist relative to the main file.
A package that only builds on the author's machine is not a deliverable.

## Template

`template_missing` (major): `\documentclass`, `\begin{document}`, `\end{document}`.
Cheap, and it catches a fragment pasted together as if it were a document.

## Compile

If an engine is present, it is run twice with `-interaction=nonstopmode
-halt-on-error`; the log is scanned for `!` errors and for `Reference/Citation …
undefined` warnings. If no engine is present, nothing is claimed.

## Blind spots

- No macro expansion: a `\newcommand` producing unbalanced braces is only caught by
  a real compile.
- Conditional blocks (`\if…\fi`) are not interpreted, so a conditional
  `\end{document}` is reported as an environment mismatch.
- Package and font versions come from the engine, when there is one; pinning TeX
  Live is the template's job.
- Visual quality is not checked at all.
