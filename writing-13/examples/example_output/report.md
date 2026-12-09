# LaTeX build report

- status: **success** — static gates passed; no TeX engine was available, so compilation was not performed and is not claimed
- engine: `unavailable` · compile rounds: 0
- source: `main.tex`

## Gates

- `unused_label`: minor 3

### Issues

- **minor** `unused_label` sec:intro — label is never referenced
- **minor** `unused_label` sec:method — label is never referenced
- **minor** `unused_label` sec:results — label is never referenced

## Reproducibility

- **engine**: unavailable on this runtime
- **engine_checked**: latexmk, pdflatex, xelatex, lualatex
- **compile_rounds**: 0
- **commands**: not run
- **bibliography**: refs.bib
- **notes**: two passes are required for cross-references to settle
