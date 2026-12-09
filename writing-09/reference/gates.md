# Gates

One rule does the heavy lifting: every number must come from the supplied
material. The rest is completeness.

## Sourcing

**`value_not_in_source` (blocker).** A numeric value in a step or a parameter must
match a numeric token in the concatenated material (config, log, notes).

Token, not substring. A substring test accepts `4` because it occurs inside
`3e-4`, and accepts `1` because it occurs in `1e-4` — which makes the check
decorative. Non-numeric values (dataset names, optimizer names) may match as
substrings.

**`param_missing_source` (major).** Each parameter names the file it came from.
Without that column the table cannot be audited, only read.

## Completeness

| Gate | Rule | Severity |
| --- | --- | --- |
| `step_missing_field` | step needs id, operation, input, output | blocker |
| `param_missing_value` | parameter needs a value | blocker |
| `no_steps` | at least one step | blocker |
| `section_missing` | steps, parameters, reproducibility present | major |
| `reproducibility_incomplete` | environment, command, versions present | major |
| `duplicate_step_id` | ids unique | major |
| `placeholder_left` | no `TODO`, `<…>`, 待补 | major |
| `duplicate_parameter` | same name+value once | minor |
| `no_unknowns_reported` | at least the gaps are declared | minor |

`no_unknowns_reported` is minor because a genuinely complete section exists. It is
still always reported: a methods section with zero declared gaps is unusual enough
to be worth a second look.

## Blind spots

- The haystack is text. A value stored only in a binary checkpoint cannot be
  verified and will be flagged — which is correct, but noisy for such cases.
- Unit knowledge is absent: `3e-4` and `0.0003` are different tokens. Write values
  the way the config writes them.
- Correctness of the procedure is not judged; only completeness and provenance.
- A config file the case does not ship cannot be referenced, even if it exists in
  the author's repository.
