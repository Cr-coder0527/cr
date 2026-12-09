#!/usr/bin/env python3
"""Term extraction and the locked glossary.

The skill's core claim is that a term table is *enforced*, not merely suggested
in a prompt. This module produces the candidate terms from the source text, and
checks that a finished translation actually honours the glossary it was given.

Subcommands
-----------
candidates   mine candidate terms from paras.jsonl into a CSV to be filled in
blank        create an empty glossary for a given target language
check        report every glossary violation found in translations.jsonl
stats        summarise a glossary against the source

Glossary file format (CSV, UTF-8, comma separated, header required):

    source_term,target_term,pos,scope,notes
    residual learning,残差学习,n,p0007,He et al. standard rendering

`scope` is an optional pid list (semicolon separated) that restricts a term to
specific paragraphs; empty means "everywhere". A row whose target_term is empty
is a term the translator could not settle; it is reported, never guessed.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import (  # noqa: E402
    GLOSSARY_CSV,
    PARAS_JSONL,
    TRANSLATIONS_JSONL,
    norm_ws,
    read_jsonl,
    work_path,
    write_json,
    write_text,
)

STOPWORDS = {
    "a", "an", "the", "of", "in", "on", "at", "for", "to", "with", "by", "from",
    "and", "or", "but", "as", "is", "are", "was", "were", "be", "been", "being",
    "this", "that", "these", "those", "it", "its", "we", "our", "they", "their",
    "which", "who", "whom", "whose", "can", "may", "might", "will", "would",
    "should", "could", "not", "no", "than", "then", "also", "such", "more",
    "most", "both", "each", "other", "into", "over", "under", "between", "about",
    "using", "used", "use", "based", "show", "shown", "results", "result",
    "table", "figure", "fig", "section", "eq", "et", "al", "e.g", "i.e",
}

# A candidate run of words: capitalised or lowercase alphabetic tokens.
WORD_RE = re.compile(r"[A-Za-z][A-Za-z\-]+")
ACRONYM_RE = re.compile(r"\(([A-Z]{2,8})\)")
EXPANSION_RE = re.compile(r"\b((?:[A-Z][a-z\-]+\s+){1,4})\(([A-Z]{2,8})\)")

# Roles whose terms matter for a shared glossary.
TERM_ROLES = {"title", "section_heading", "caption", "table_header", "body"}


# --------------------------------------------------------------------------
# Candidate mining
# --------------------------------------------------------------------------


def mine_candidates(paras, min_count=2, max_terms=120):
    counts = Counter()
    pages = defaultdict(set)
    roles_of = defaultdict(set)
    display = {}

    for para in paras:
        if para.get("role") not in TERM_ROLES:
            continue
        text = para.get("text") or ""
        lowered = text.lower()
        tokens = [(m.group(0), m.start()) for m in WORD_RE.finditer(text)]

        # 1..4 word runs, not starting or ending on a stopword.
        for size in (1, 2, 3, 4):
            for index in range(0, len(tokens) - size + 1):
                words = [tokens[index + k][0] for k in range(size)]
                lower = [w.lower() for w in words]
                if lower[0] in STOPWORDS or lower[-1] in STOPWORDS:
                    continue
                if size == 1:
                    # Single tokens count only when they look technical.
                    token = words[0]
                    if len(token) < 5 or not re.search(r"[-A-Z]", token):
                        continue
                phrase = " ".join(words)
                key = phrase.lower()
                counts[key] += 1
                display.setdefault(key, phrase)
                pages[key].add(para.get("page"))
                roles_of[key].add(para.get("role"))

        # Abbreviations defined inline: "Deep Residual Learning (DRL)".
        for match in EXPANSION_RE.finditer(text):
            phrase = norm_ws(match.group(1))
            acr = match.group(2)
            key = phrase.lower()
            counts[key] += 1
            display.setdefault(key, phrase)
            pages[key].add(para.get("page"))
            roles_of[key].add(para.get("role"))
            akey = acr.lower()
            counts[akey] += 1
            display.setdefault(akey, acr)
            pages[akey].add(para.get("page"))

        for match in ACRONYM_RE.finditer(lowered):
            pass  # already covered by EXPANSION_RE above

    scored = []
    for key, count in counts.items():
        if count < min_count:
            continue
        phrase = display[key]
        length_bonus = 1.0 + 0.15 * (len(phrase.split()) - 1)
        context_bonus = 1.0
        if {"title", "caption"} & roles_of[key]:
            context_bonus += 0.5
        if key.isupper():
            context_bonus += 0.3
        scored.append(
            (
                count * length_bonus * context_bonus,
                count,
                phrase,
                sorted(p for p in pages[key] if p),
                sorted(roles_of[key]),
            )
        )
    scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
    return scored[:max_terms]


def write_candidates(scored, path, target_lang):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["source_term", "count", "pages", "roles", "suggested_target", "notes"]
    )
    for _score, count, phrase, pages_seen, roles in scored:
        writer.writerow(
            [
                phrase,
                count,
                ";".join(str(p) for p in pages_seen[:8]),
                ";".join(roles),
                "",  # the translator fills this in
                f"target_lang={target_lang}",
            ]
        )
    write_text(path, buffer.getvalue())
    return path


# --------------------------------------------------------------------------
# Glossary IO
# --------------------------------------------------------------------------


def load_glossary(path):
    rows = []
    if not os.path.exists(path):
        return rows
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for raw in reader:
            source = norm_ws(raw.get("source_term") or "")
            target = norm_ws(raw.get("target_term") or "")
            if not source:
                continue
            rows.append(
                {
                    "source_term": source,
                    "target_term": target,
                    "pos": (raw.get("pos") or "").strip(),
                    "scope": [
                        part.strip()
                        for part in (raw.get("scope") or "").split(";")
                        if part.strip()
                    ],
                    "notes": (raw.get("notes") or "").strip(),
                }
            )
    return rows


def save_glossary(rows, path):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["source_term", "target_term", "pos", "scope", "notes"]
    )
    for row in rows:
        writer.writerow(
            [
                row["source_term"],
                row["target_term"],
                row.get("pos", ""),
                ";".join(row.get("scope") or []),
                row.get("notes", ""),
            ]
        )
    write_text(path, buffer.getvalue())
    return path


# --------------------------------------------------------------------------
# Enforcement
# --------------------------------------------------------------------------


def term_hits(text, term):
    """Count whole-word, case-insensitive occurrences of a term.

    English terms are matched with an optional plural suffix: a glossary that
    locks "residual net" must also catch "residual nets", otherwise the check
    silently under-reports the very occurrences it exists to find.
    """
    if not term:
        return 0
    suffix = r"(?:s|es)?" if re.search(r"[A-Za-z]$", term) else ""
    pattern = r"(?<![A-Za-z0-9])" + re.escape(term) + suffix + r"(?![A-Za-z0-9])"
    return len(re.findall(pattern, text, flags=re.IGNORECASE))


def check(paras, translations, glossary):
    """Return every paragraph where the locked glossary was not honoured."""
    by_pid = {row["pid"]: row for row in paras}
    issues = []
    used = Counter()

    for entry in glossary:
        source = entry["source_term"]
        target = entry["target_term"]
        scope = entry["scope"]
        if not target:
            issues.append(
                {
                    "gate": "glossary_unresolved",
                    "severity": "major",
                    "pid": None,
                    "detail": f"term '{source}' has no locked translation",
                }
            )
            continue

        for pid, translation in translations.items():
            para = by_pid.get(pid)
            if para is None:
                continue
            if scope and pid not in scope:
                continue
            hits = term_hits(para.get("text") or "", source)
            if not hits:
                continue
            used[source] += hits
            zh = translation.get("target") or translation.get("text") or ""
            if target in zh:
                continue
            issues.append(
                {
                    "gate": "glossary_violation",
                    "severity": "major",
                    "pid": pid,
                    "detail": (
                        f"'{source}' occurs {hits}x in the source but the locked "
                        f"rendering '{target}' is missing from the translation"
                    ),
                }
            )
    return issues, used


def coverage(paras, glossary):
    """How much of the document's term load is covered by the glossary."""
    total_hits = 0
    covered = 0
    for entry in glossary:
        source = entry["source_term"]
        if not source:
            continue
        for para in paras:
            hits = term_hits(para.get("text") or "", source)
            if hits:
                total_hits += hits
                if entry["target_term"]:
                    covered += hits
    return {
        "glossary_terms": len(glossary),
        "locked_terms": sum(1 for e in glossary if e["target_term"]),
        "source_term_occurrences": total_hits,
        "locked_occurrences": covered,
        "coverage_ratio": round(covered / total_hits, 4) if total_hits else 0.0,
    }


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _load_translations(path):
    rows = read_jsonl(path)
    out = {}
    for row in rows:
        pid = row.get("pid")
        if pid:
            out[pid] = row
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description="Mine and enforce a term glossary.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_cand = sub.add_parser("candidates", help="mine candidate terms from paras.jsonl")
    p_cand.add_argument("--paras", default=work_path(PARAS_JSONL))
    p_cand.add_argument("--out", default=work_path("glossary_candidates.csv"))
    p_cand.add_argument("--target-lang", default="zh")
    p_cand.add_argument("--min-count", type=int, default=2)
    p_cand.add_argument("--max-terms", type=int, default=120)

    p_blank = sub.add_parser("blank", help="create an empty glossary file")
    p_blank.add_argument("--out", default=work_path(GLOSSARY_CSV))
    p_blank.add_argument("--target-lang", default="zh")

    p_check = sub.add_parser("check", help="check translations against the glossary")
    p_check.add_argument("--paras", default=work_path(PARAS_JSONL))
    p_check.add_argument("--translations", default=work_path(TRANSLATIONS_JSONL))
    p_check.add_argument("--glossary", default=work_path(GLOSSARY_CSV))
    p_check.add_argument("--json", action="store_true")

    p_stats = sub.add_parser("stats", help="summarise glossary coverage")
    p_stats.add_argument("--paras", default=work_path(PARAS_JSONL))
    p_stats.add_argument("--glossary", default=work_path(GLOSSARY_CSV))

    args = parser.parse_args(argv)

    if args.command == "candidates":
        paras = read_jsonl(args.paras)
        if not paras:
            print("no paragraphs; run extract.py and segment.py first", file=sys.stderr)
            return 2
        scored = mine_candidates(paras, args.min_count, args.max_terms)
        path = write_candidates(scored, args.out, args.target_lang)
        print(f"[glossary] wrote {len(scored)} candidates to {path}")
        for _score, count, phrase, pages_seen, _roles in scored[:15]:
            print(f"  {count:3d}x  {phrase}   (pages {pages_seen[:6]})")
        return 0

    if args.command == "blank":
        save_glossary([], args.out)
        print(f"[glossary] created empty glossary at {args.out}")
        return 0

    if args.command == "stats":
        paras = read_jsonl(args.paras)
        glossary = load_glossary(args.glossary)
        stats = coverage(paras, glossary)
        print(json.dumps(stats, ensure_ascii=False, indent=2))
        return 0

    if args.command == "check":
        paras = read_jsonl(args.paras)
        glossary = load_glossary(args.glossary)
        translations = _load_translations(args.translations)
        issues, used = check(paras, translations, glossary)
        payload = {
            "glossary_terms": len(glossary),
            "checked_paragraphs": len(translations),
            "issues": issues,
            "issue_count": len(issues),
            "used_terms": dict(used),
            "coverage": coverage(paras, glossary),
        }
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(f"[glossary] issues={len(issues)} terms={len(glossary)}")
            for issue in issues[:20]:
                print(f"  {issue['severity']:6s} {issue['pid']} {issue['detail'][:100]}")
        return 0 if not issues else 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
