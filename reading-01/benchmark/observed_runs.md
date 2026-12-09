# Observed runs

Reproducible structure metrics on three openly distributed papers. These are
measurements of the parser, not scores.

```bash
for id in attention resnet sam; do
  WORK_DIR=/tmp/obs-$id OUTPUT_DIR=/tmp/obs-$id/out \
    python3 scripts/parse.py --input /path/$id.pdf --json
done
```

| | Attention | ResNet | SAM |
| --- | ---: | ---: | ---: |
| pages | 15 | 12 | 30 |
| characters | 39,304 | 58,197 | 164,015 |
| blocks | 362 | 642 | 1,212 |
| two-column pages repaired | 2 | 11 | 28 |
| table blocks | 3 | 9 | 1 |
| captions | 10 | 22 | 25 |
| `figure_text` (excluded from prose) | 5 | 163 | 750 |
| gates fired | 0 | 2 minor | several minor |

What these numbers mean, and what they do not:

- The ResNet column shows the column repair working: 11 of 12 pages are
  two-column, and the output is block-ordered left column first.
- The SAM column shows the role classifier doing real work: 750 of 1,212 blocks
  are labels inside figures. A parser that mixed those into body text would look
  complete and be unusable.
- None of these is a quality score. A parser that silently interleaves columns
  would report the same block count.
