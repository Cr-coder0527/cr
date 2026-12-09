# Term lock policy

A glossary that a program enforces is the difference between this skill and a
prompt that says "keep terminology consistent". This file states exactly when a
term may be locked, when it must stay open, and how enforcement is checked.

## 1. What "locked" means

A locked term is a row in `glossary.csv` with a non-empty `target_term`. Once
locked, `glossary.py check` requires that rendering in **every** paragraph where
the source term occurs, unless the row's `scope` narrows it.

A row with an empty `target_term` is **open**. Open terms are reported as
`glossary_unresolved` and cost nothing else: the translator may render them
freely. That is the correct state for anything uncertain.

## 2. When to lock

Lock a term when all four hold:

1. **It is domain-specific.** `residual learning`, `multi-head attention`,
   `identity mapping`, `mask decoder` — not `network`, `result`, `method`.
2. **It recurs.** Two or more occurrences, ideally across more than one section.
   `glossary_candidates.csv` gives the count; a term seen once does not need a
   lock.
3. **It has a settled convention** in the target language. If published Chinese
   work in the field uses 残差学习, lock it. If translators disagree, leave it
   open and say so.
4. **A wrong lock is cheap to notice.** Prefer terms whose mistranslation would
   be obvious (a method name, a metric) over abstract nouns where several
   renderings are defensible.

## 3. When to leave a term open

| Situation | Do this | Result |
| --- | --- | --- |
| The field has no settled rendering | empty `target_term` | reported as `glossary_unresolved` |
| The term is polysemous across sections | one row per sense, each with a `scope` pid list | enforced per passage |
| The term appears once | do not list it at all | no cost |
| The term is an author's coinage with an inline gloss | keep the gloss: `术语（原文术语）` | readable and checkable |
| The term is an abbreviation already defined in the paper | lock the abbreviation, not the expansion | cheaper, unambiguous |

## 4. Table shape

```csv
source_term,target_term,pos,scope,notes
residual learning,残差学习,n,,He et al. 的固定译法
identity mapping,恒等映射,n,,与残差映射相对
plain network,普通网络,n,,指未加 shortcut 的对照网络
shortcut connection,捷径连接,n,,部分文献用「跳跃连接」，此处统一为「捷径连接」
dropout,dropout,n,,不译，保留英文
```

Field notes:

- `source_term` — matched case-insensitively on whole words. Hyphens matter.
- `target_term` — the single allowed rendering. No "or", no parentheses with
  alternatives: alternatives defeat the purpose.
- `pos` — part of speech hint, free text, not enforced.
- `scope` — semicolon-separated pids (`p0012;p0031`). Empty = whole document.
- `notes` — why this rendering. This is what a reviewer reads.

## 5. Size policy

20–60 rows for a typical paper. Beyond that:

- the glossary starts to dominate the prompt budget (a 60-row table is roughly
  600–900 tokens, and it is re-sent with every batch);
- the probability of locking something wrong rises faster than the benefit.

If `glossary_candidates.csv` offers 120 candidates, take the top 40–50 by count
and stop. `verify.py` will report term occurrences that no lock covers; that is
enough information without locking everything.

## 6. Enforcement mechanics

`glossary.py check` walks every glossary row against every translation:

```
for each locked term T with rendering R:
    for each paragraph P where T occurs (respecting scope):
        if R not in P.target:
            issue(glossary_violation, pid=P)
```

Properties worth knowing:

- matching is whole-word and case-insensitive, so `Residual Learning` and
  `residual learning` both count;
- the check is **inclusion**, not equality: a paragraph may contain other Chinese
  text around the required rendering;
- an occurrence with no locked rendering is never an error — it is
  `glossary_unresolved` on the row, reported once;
- a violation is `major`, not `blocker`: the sentence is still translated, so the
  repair loop should fix it but a reviewer can still read the result.

## 7. Repairing a violation

Three legitimate fixes, in order of preference:

1. **Re-translate the paragraph** with the glossary row pasted in literally. The
   usual cause is that the batch prompt summarised the glossary instead of
   quoting it.
2. **Correct the rendering in the paragraph** if the rest of the sentence is
   sound and the term is a local substitution.
3. **Unlock the term** if the lock was wrong. Remove the `target_term`, add a
   `notes` explanation, and accept `glossary_unresolved`. This is honest; silently
   keeping a lock that is violated is not.

Never fix a violation by deleting the term from the translation.

## 8. Why this beats a prompt-only glossary

A prompt-only instruction is advisory: the model re-reads it loosely, drifts on
long documents, and there is no record afterwards of whether it was followed.

A locked glossary is:

- **bounded** — one rendering per term, chosen once;
- **injected verbatim** — not summarised, not paraphrased;
- **checked after the fact** — a violation is a row in `verification.json` with a
  pid, reproducible by anyone;
- **visible in the output** — `glossary.csv` ships with the result.

The measurable claim that follows: for the same source document and the same
batching, the number of `glossary_violation` rows a *base* agent produces is
non-zero and unbounded, while this pipeline either reaches zero or lists each
remaining violation by paragraph id.
