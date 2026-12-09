# Quality gates

Every gate is deterministic: given the same `paras.jsonl` and
`translations.jsonl`, it produces the same issues. That is the whole reason a
reviewer can trust the report — and the reason the skill never reports a score.

Run them with:

```bash
python3 scripts/run_all.py check --target-lang zh
# or a single report:
python3 scripts/verify.py --json
```

Severities: **blocker** = meaning is at stake; **major** = a reader could be
misled; **minor** = completeness drift.

---

## `coverage` — blocker

Rule: every paragraph whose `role` is in
`{title, section_heading, body, caption, table_header, table_row}` must have a
non-empty target.

Catches the most common long-document failure: silently dropping paragraphs once
the budget gets tight. The issue lists the first ten missing pids.

## `untranslated` — blocker

Rule: `normalise(target) == normalise(source)` **and** the source is ≥ 40 chars.

Short strings are excluded on purpose: `ResNet-50`, `0.9`, `ReLU` legitimately
survive unchanged. A 40+ character paragraph that comes back identical was not
translated.

## `number` — blocker

Rule: every Arabic numeral in the source must have a value-equal counterpart in
the target.

- numerals inside bracket citations and figure/table references are excluded here
  (`citation` and `crossref` own them) to avoid triple-reporting;
- comparison is by **value**, so `1,000` matches `1000`, `−3` matches `-3`, and
  `1e-3` matches `0.001`;
- full-width digits and `，` separators are normalised first.

Spelled-out numbers are not checked: `two` → `二` is a legitimate rendering, not a
fidelity signal.

Why blocker: a changed number is the single most damaging scientific
translation error, and it is invisible to a fluent reader.

## `citation` — blocker

Rule: each `[12]`, `[3-5]`, `[1,2]` and each `(Smith et al., 2020)` in the source
appears in the target.

Bracket markers are compared with whitespace removed, so `[ 12 ]` matches `[12]`.
Author-year markers are compared as normalised text.

## `negation` — blocker

Rule: if the source contains negation, the target contains some.

Sources counted: `not, no, none, never, neither, nor, without, cannot, fail, lack,
absence, absent, unable, unlikely, insignificant, non-significant, no longer,
rather than`.

Targets counted (zh): `不, 未, 无, 非, 没, 缺乏, 未见, 并未, 不能, 无法, 并非, 而非,
没有, 否`.

- zero in the target while the source has one → **blocker** (polarity may be
  flipped);
- a count change outside [0.5x, 3x] → **minor**, because Chinese routinely merges
  two English negations into one construction.

## `unit` — major

Rule: every **SI symbol** in the source survives.

Restricted to symbols (`mg`, `mL`, `µm`, `kDa`, `°C`, `kPa`, `wt%`, …). English
unit *words* (`year`, `days`, `weeks`) are excluded because `年 / 天` is a correct
translation, not a lost unit.

## `percent` — major

Rule: source contains `<digit>%` → target contains `%`, `％` or `‰`.

## `crossref` — major / minor

Rule: for each `Fig. 3`, `Table 2`, `Eq. (4)`, `Section 2.1`, `Appendix A`
reference, the number must appear in the target. If numbers survive but no
`图/表/式/节/附录` label is present nearby → **minor**.

The label check is deliberately loose: `图 3` and `Fig. 3` are both fine, and
`Fig. 3` may legitimately be rendered as `图3(a)`.

## `formula` — major

Rule: every `$…$` / `$$…$$` expression appears verbatim, and every Greek letter in
the source appears in the target.

Greek letters are checked as a **set inclusion**, not a count: `α` appearing twice
in the source and once in the target is not an error, because Chinese often
collapses a repeated variable into one mention.

## `length_ratio` — major / minor

Rule: `len(target) / len(source)`, only for sources ≥ 60 chars.

- `< 0.15` → **major** (probable truncation);
- `> 1.70` → **minor** (probable padding or an untranslated echo with commentary).

The band assumes EN → ZH prose. For other language pairs, pass a different
`--target-lang`; the default band is deliberately wide because register varies
much more than length.

## `glossary_violation` — major

Rule: see `term_lock_policy.md`. A locked term occurs in a paragraph and its
locked rendering is absent from the target.

## `glossary_unresolved` — major

Rule: a glossary row has an empty `target_term`. Reported once per row, with
`pid: null`. This is not a failure of the translation; it is an open decision the
reviewer should close.

## `order` — major

Rules:

- no duplicate `pid`;
- no `pid` in the translation that does not exist in `paras.jsonl`.

## `hedge` — minor

Rule: source contains hedging or attribution (`may, might, could, suggest,
appear, seem, likely, probably, possibly, tend to, approximately, consistent with,
indicate, imply`) → target should contain `可能, 或许, 也许, 推测, 提示, 表明, 似乎,
大约, 大致, 约, 倾向于, 一致, 意味着, 暗示, 假定, 假设, 估计`.

- zero in target → **minor** "claim strength changed";
- more than 4x the source count → **minor** "over-hedged".

Minor because hedging is stylistic, but losing it turns a cautious claim into an
assertion.

## `status` — minor

Rule: every translation row carries a `status`. A missing status means the run
cannot say whether the paragraph was translated, partially translated or skipped.

## `page_anchor` — minor

Rule: every translation row carries a `page`. Without it the record cannot be
traced back to the PDF, which defeats the purpose of the pid model.

---

## Interpreting the result

| Observation | Reading |
| --- | --- |
| `blocker > 0` | do not present the translation as usable; repair, then re-run |
| `coverage_ratio < 1` | the run stopped early; `status` must be `partial` and the missing pids must be listed |
| `major > 0`, `blocker == 0` | readable but a reviewer must check the named paragraphs |
| `passed: true` | the mechanical gates did not fire — **not** a quality verdict |

## What the gates cannot see

Be explicit about this in any report:

- mistranslation that keeps every number and term — the gates are blind to it;
- word order that is grammatical but wrong in emphasis;
- a sentence translated correctly but in the wrong register;
- anything inside an image, a chart or a scanned region with no text layer.

That is why every run also emits `manual_review.md`: the gates narrow the reading
list, they do not replace it.
