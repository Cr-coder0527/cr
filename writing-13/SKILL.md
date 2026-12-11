---
name: latex-build-checker
description: >
  Lint a LaTeX source set for the failures that compile silently — unbalanced braces,
  mismatched environments, undefined \ref and \cite, duplicate labels, tabular column
  drift — and compile it when a TeX engine is installed, recording the engine, rounds
  and commands for reproducibility. Use before submitting a LaTeX manuscript, after
  editing a table or cross-reference, or when a build "worked" but produced ?? in the
  PDF.
  中文触发词：LaTeX 写作与编译、公式与编号、表格列宽、交叉引用与参考文献、模板适配、编译错误定位。
---

# LaTeX build checker

LaTeX's dangerous failures are the quiet ones. An undefined `\ref` prints `??` and
the build succeeds. A duplicated `\label` silently points at the first one. A
`tabular` row with one `&` too many shifts every column. An odd number of `$` turns
the rest of the document into math mode. None of these stop the compile.

So the checks are built around silence, and compilation is a bonus, not the
foundation.

## 1. Workflow

```bash
# 0. ALWAYS start here: write a complete, compilable main.tex from the case
#    material. This guarantees a valid deliverable even if the model does nothing.
python3 /skills/weekly-skill/scripts/tex.py bootstrap --case /input/case.json --bib work/refs.bib

# 1. improve the prose with the model (optional, but this is where quality comes from)
# 2. gate it
python3 /skills/weekly-skill/scripts/tex.py lint    --tex work/main.tex --bib work/refs.bib
python3 /skills/weekly-skill/scripts/tex.py compile --tex work/main.tex --bib work/refs.bib   # optional
python3 /skills/weekly-skill/scripts/tex.py emit    --tex work/main.tex --bib work/refs.bib --case /input/case.json
```

Outputs, `/app/output`: `result.json`, `main.tex`, `build_report.json`,
`report.md`.

## 1b. Why bootstrap first

A LaTeX task fails hardest when nothing compilable exists: the reviewer opens the
package and finds no `.tex`. `bootstrap` writes a complete `article` with the case
title, one section per heading found in the material, and a bibliography hook —
then lint and compile have something real to check. The model then rewrites prose
on top; if it produces nothing, the deliverable still stands.

## 2. Gates

| Gate | Rule | Severity |
| --- | --- | --- |
| `brace_unbalanced` | `{` and `}` do not balance, respecting `\{` `\}` | blocker |
| `environment_unbalanced` | `\begin{x}` has no matching `\end{x}`, or closes a different environment | blocker |
| `math_unbalanced` | odd number of unescaped `$` on a line, or `\[`/`\]` counts differ | blocker |
| `undefined_reference` | `\ref`/`\eqref`/`\autoref`/`\pageref` with no matching `\label` | blocker |
| `undefined_citation` | `\cite` key absent from the supplied `.bib` | blocker |
| `include_missing` | `\input`/`\include`/`\includegraphics`/`\bibliography` target not in the package | blocker |
| `compile_error` | a real `! …` error from the engine log | blocker |
| `duplicate_label` | the same `\label` twice | major |
| `tabular_column_mismatch` | a row's cell count differs from the column spec | major |
| `template_missing` | `\documentclass`, `\begin{document}` or `\end{document}` absent | major |
| `compile_warning` | `Reference/Citation … undefined` in the log | major |
| `unused_label` | a label is never referenced | minor |

`success` requires zero blockers **and** zero majors.

## 3. Compilation, honestly

Two passes are run, because cross-references need a second pass to settle. If no
engine is on `PATH`, the skill **does not claim a compile**: the report says
`attempted: false`, gives the reason, and the status reason reads

> static gates passed; no TeX engine was available, so compilation was not performed
> and is not claimed.

That sentence is deliberately in the output. A "compiled successfully" claim from a
runtime without LaTeX is exactly the kind of unverifiable assertion this suite
avoids.

## 4. Reproducibility record

`result.reproducibility` always contains:

| Field | Meaning |
| --- | --- |
| `engine` | the engine that ran, or `unavailable on this runtime` |
| `engine_checked` | the list of engines probed |
| `compile_rounds` | how many passes were run |
| `commands` | the exact command line, or `not run` |
| `bibliography` | which `.bib` files were supplied |

Enough for someone else to rebuild the same artefact.

## 5. Failure behaviour

| Situation | Behaviour |
| --- | --- |
| no TeX engine | lint still runs in full; status reason states compilation was not performed |
| bibliography absent | `undefined_citation` is skipped (it cannot be resolved without keys) rather than firing on every citation |
| a figure file is missing | `include_missing` blocker; the fix is to ship the figure, not to drop the `\includegraphics` |
| `\end{document}` inside a conditional | the environment stack reports it; conditional parsing is out of scope and the report says so |

## 6. Example

```
clean : passed=True  blockers=0 majors=0  (3 minor unused_label)
        status_reason: "static gates passed; no TeX engine was available, so
                        compilation was not performed and is not claimed"
faulty: passed=False blockers=5 majors=2
        brace_unbalanced         \usepackage{booktabs  (missing brace)
        environment_unbalanced   \begin{table} never closed
        environment_unbalanced   \begin{document} never closed
        undefined_reference      \ref{eq:ghost}
        undefined_citation       \cite{ghost2021}
        duplicate_label          \label{eq:router} twice
        tabular_column_mismatch  4 cells against a 3-column spec
```

## 7. Limits

- Static lint does not evaluate macro expansion; a `\newcommand` that expands to
  unbalanced braces is caught only by a real compile.
- Conditional blocks are not interpreted.
- Font and package versions are recorded only to the extent the engine reports
  them; a full TeX Live version pin is the template's responsibility.
