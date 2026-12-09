# Knowledge graph report

- status: **success** — all deterministic gates passed
- nodes: 5 · edges: 4 · queries: 4

## Gates

No gate fired.

## Nodes

- `n_sparse` **sparse attention** (method) — p0003
- `n_dense` **dense attention** (method) — p0005
- `n_gov` **GovReport** (dataset) — p0009
- `n_rouge` **ROUGE-L** (metric) — p0009
- `n_router` **router** (system) — p0007

## Edges

- `n_sparse` --evaluated_on--> `n_gov` *(p1)*
- `n_sparse` --produces--> `n_rouge` *(p1)*
- `n_sparse` --improves_over--> `n_dense` *(p1)*
- `n_sparse` --uses--> `n_router` *(p1)*

## Queries

- **Which benchmark was sparse attention evaluated on, and what score did it reach?**
  - answer nodes: ['n_gov', 'n_rouge']
- **How does sparse attention compare with dense attention on memory?**
  - answer nodes: ['n_dense', 'n_sparse']
- **Which component selects the attended positions?**
  - answer nodes: ['n_router']
- **Does the paper report training wall-clock per token?**
  - answer nodes: Not reported in this excerpt; the paper reports end-to-end wall-clock only.
