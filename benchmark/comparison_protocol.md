# Comparison protocol

How to produce a fair base-agent vs skill-agent comparison for a translation task,
and what may legitimately be claimed from it.

The rule that governs this document: **the platform provides and runs the formal
comparison.** This skill does not produce its own whiteboard, hidden tests or
scores. What is described here is a reproducible *local* protocol a reviewer can
re-run, plus the honest limits of what such a run proves.

---

## 1. What must be held constant

Any difference that is not the skill has to be removed, or the comparison means
nothing.

| Variable | Requirement |
| --- | --- |
| Source document | byte-identical PDF for both conditions |
| Model and version | same route, same version, for both conditions |
| Harness | same harness, same tool set |
| Request budget | same 64-request / 900 s / 16384-token envelope |
| Target language | same |
| Prompt shape | same task instruction; only the skill and its glossary are added |
| Repetitions | 3 per condition; report the median, not the best |

A base agent must be allowed the *same* freedom the skill gets: it may read the
PDF however it likes. Denying it tools would make the skill look better for the
wrong reason.

---

## 2. What to measure

Six measurements, all of which any reviewer can recompute from the two outputs.
No model judgement is involved in any of them.

| # | Metric | How to compute | Why it separates the conditions |
| --- | --- | --- | --- |
| 1 | **Paragraph coverage** | `translated / translatable`, using the same segmentation for both | the base agent tends to summarise long documents instead of covering them |
| 2 | **Numeric fidelity** | count source numerals with a value-equal target counterpart ÷ total source numerals | dropped numbers are the costliest silent error |
| 3 | **Citation retention** | citation markers preserved ÷ citation markers in source | base agents routinely drop `[41]` while keeping the sentence fluent |
| 4 | **Term consistency** | violations ÷ (glossary terms × paragraphs where they occur) | the core claim: an enforced glossary converges to 0, an advisory one does not |
| 5 | **Anchor coverage** | translated paragraphs carrying a valid page reference ÷ translated | without anchors nothing else is checkable |
| 6 | **Honest-status rate** | paragraphs whose stated status matches their actual state ÷ translated | rewards declaring a gap over inventing text |

Metrics 1–5 are exactly what `verify.py` computes for the skill condition. For the
base condition, run the same `verify.py` over its output after normalising it into
`translations.jsonl` — that is the fair way to compare, because the base agent is
held to the same rules.

## 3. How to normalise a base-agent output for checking

```bash
# 1. run the base agent with no skill, on the same PDF
# 2. segment the SAME pdf with the deterministic prepare stage so pids line up
python3 scripts/run_all.py prepare --input "$PDF"
# 3. map the base output onto pids (paragraph-level, by page and order)
#    and write work/translations.jsonl in the same schema
python3 scripts/run_all.py check --target-lang zh
```

If the base agent returns one undivided block of text, mapping it onto pids is
itself informative: a document with no paragraph boundaries cannot be checked per
paragraph, and metric 5 (anchor coverage) collapses. Record that as a finding,
not as a scoring trick.

## 4. What may be claimed

Allowed:

- measurements recomputed from two output files that ship alongside the claim;
- statements about this document or this small set ("on these three papers the
  number-preservation rate was X vs Y"), with the documents named;
- qualitative differences that are directly inspectable (e.g. "the base output has
  no page anchors at all").

Not allowed, and never done by this skill:

- a percentage "quality improvement" derived from model judgement;
- any benchmark number not produced by a re-runnable measurement;
- a claim about the formal evaluation, which the platform runs;
- a comparison against a deliberately weakened baseline.

## 5. Reporting template

```
Condition A (base agent)      Condition B (skill)
source: <sha256 of pdf>       source: <same sha256>
model:  <route/version>       model:  <same>
runs:   3 (median shown)      runs:   3 (median shown)

metric                    A              B
paragraph coverage        …              …
numeric fidelity          …              …
citation retention        …              …
term consistency          …              …
anchor coverage           …              …
honest-status rate        …              …

artefacts: A/verification.json, B/verification.json
recompute with: python3 scripts/verify.py --paras … --translations …
```

Anything that cannot be filled in with a re-runnable number is left as `not
measured`, explicitly. A gap in the table is information; a plausible-looking
number is a liability.

## 6. Known asymmetries to disclose

Be upfront about these, because a reviewer will notice them:

1. **The skill spends budget on segmentation, not translation.** Its paragraph
   count is fixed by geometry, while a base agent may choose to translate more or
   fewer blocks. Compare coverage on the *same* segmentation.
2. **The gates favour anchored output by construction.** That is the point, but it
   means metric 5 measures a design difference, not a translation quality
   difference. Say so.
3. **Term consistency is only measurable when a glossary exists.** For the base
   condition, derive the glossary from the skill's locked table so both
   conditions are scored against the same targets. Otherwise the metric is
   undefined rather than favourable.
4. **Single-document runs are anecdotes.** They demonstrate that the machinery
   works; they do not establish a distribution.
