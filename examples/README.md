# Examples

Two runnable demonstrations of the same pipeline:

| Run | Fixture | Result |
| --- | --- | --- |
| A — clean | `example_input.txt` + `example_translations.json` | `passed: true`, 0 issues |
| B — faulty | `example_input.txt` + `example_translations_faulty.json` | `passed: false`, 3 blockers + 5 major |

Run B exists because a quality report that never fires proves nothing. B tells
you exactly what the gates catch.

> Both runs use a three-paragraph excerpt of a real paper as a **demonstration of
> the pipeline**. They are not formal case results, not a benchmark score, and not
> evidence about any model.

---

## Run A — clean

```bash
cd /path/to/skill
export WORK_DIR=/tmp/demo-A OUTPUT_DIR=/tmp/demo-A/out
mkdir -p "$WORK_DIR"

python3 scripts/run_all.py prepare --input examples/example_input.txt
cp examples/example_glossary.csv "$WORK_DIR/glossary.csv"
cp examples/example_translations.json "$WORK_DIR/translations.jsonl"
python3 scripts/run_all.py check --target-lang zh
python3 scripts/run_all.py emit --case examples/example_case.json --out-dir "$OUTPUT_DIR"
```

Observed:

```
[prepare] backend=text pages=1 paragraphs=3 tables=0 two_col_pages=0 term_candidates=2
[prepare] translatable paragraphs: 3  (roles: {'body': 3})
[check] passed=True coverage=1.00 blockers=0 major=0 minor=0
[emit] wrote /tmp/demo-A/out/result.json status=success paragraphs=3 translated=3
```

Outputs kept in this directory:

- `example_result.json` — the emitted `result.json`, abridged
- `example_bilingual.md` — the side-by-side document
- `example_manual_review.md` — empty review list, as expected for a clean run

## Run B — faulty

Same prepare step, then swap in the deliberately broken translations:

```bash
cp examples/example_translations_faulty.json "$WORK_DIR/translations.jsonl"
python3 scripts/run_all.py check --target-lang zh
```

Observed:

```
[check] passed=False coverage=1.00 blockers=3 major=5 minor=0
  citation          {'blocker': 1}
  glossary_violation {'major': 3}
  length_ratio      {'major': 1}
  number            {'blocker': 1}
  percent           {'major': 1}
  untranslated      {'blocker': 1}
```

What each injected fault was, and what caught it:

| Injected fault | Paragraph | Gate that fired |
| --- | --- | --- |
| `152` → `125` layers | p0002 | `number` (blocker) |
| `[41]` citation removed | p0002 | `citation` (blocker) |
| source text copied verbatim | p0003 | `untranslated` (blocker) |
| `3.57%` → `3.57` | p0002 | `percent` (major) |
| `residual learning` → `残差式学习` | p0001 | `glossary_violation` (major) |
| `residual nets` left as `残差网络` but glossary drifted elsewhere | p0002/p0003 | `glossary_violation` (major) |
| p0001 truncated by half | p0001 | `length_ratio` (major) |

Full machine report: `faulty_verification.json`.

---

## Files

| File | Purpose |
| --- | --- |
| `example_input.txt` | the source excerpt (a text file, which the extractor treats like a one-page PDF) |
| `example_case.json` | a `case.json` with the same `output_contract` shape the platform uses |
| `example_glossary.csv` | five locked terms, in the exact CSV format |
| `example_translations.json` | the clean translation, one object per paragraph (JSON array) |
| `example_translations_faulty.json` | the same text with seven seeded faults |
| `example_result.json` | abridged `result.json` from Run A |
| `example_bilingual.md` | `bilingual.md` from Run A |
| `example_manual_review.md` | `manual_review.md` from Run A |
| `faulty_verification.json` | `verification.json` from Run B |

## Note on the source text

`example_input.txt` is a short excerpt of the ResNet paper (He et al., 2016),
used here under its arXiv distribution terms as a translation demonstration. It
is a fixture, not a benchmark item, and the Chinese renderings were written by
hand for this example — they are not a case answer.
