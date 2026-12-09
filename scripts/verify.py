#!/usr/bin/env python3
"""Deterministic quality gates for the bilingual translation.

Every gate here is a rule that can be re-run by a reviewer and disagree with
nobody. That is the point: a model claiming "the translation is faithful" is not
evidence, while "57 of 57 numeric tokens survived, 0 glossary violations" is.

Gates and what they catch
-------------------------
coverage            a source paragraph with no translation (silent omission)
order               duplicate or re-ordered paragraph ids (misalignment)
untranslated        target identical to source (the model skipped the work)
length_ratio        a paragraph that collapsed or inflated implausibly
number              Arabic numerals that did not survive translation
unit                SI unit symbols dropped or silently converted
percent             percent sign lost
citation            bracketed and author-year citation markers lost
crossref            figure / table / equation cross references lost
formula             TeX delimiters or Greek letters lost
negation            polarity flipped (a "not significant" that became positive)
hedge               claim strength changed (may/might/suggest dropped or added)
glossary            a locked term not honoured (see glossary.py)
status              a paragraph with no honest run status

Severity is `blocker` when the meaning of a sentence is at stake, `major` when a
reader could be misled, `minor` for style and completeness drift.

Writes WORK_DIR/verification.json and WORK_DIR/manual_review.md, and prints a
one-line summary.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import (  # noqa: E402
    CITE_AUTHOR_YEAR_RE,
    CITE_BRACKET_RE,
    FIGTAB_RE,
    GREEK_RE,
    HEDGE_EN,
    HEDGE_ZH,
    MATH_DELIM_RE,
    NEGATION_EN,
    NEGATION_ZH,
    NUM_RE,
    PARAS_JSONL,
    PERCENT_RE,
    TRANSLATIONS_JSONL,
    VERIFICATION_JSON,
    norm_digits,
    norm_ws,
    read_jsonl,
    tokens_match,
    work_path,
    write_json,
    write_text,
)

# Roles that must be translated. Everything else is carried verbatim and
# reported as a structural element.
TRANSLATE_ROLES = {
    "title",
    "section_heading",
    "body",
    "caption",
    "table_header",
    "table_row",
}
# Roles that are deliberately not translated.
VERBATIM_ROLES = {"reference", "footnote", "figure_text"}

# SI symbols only: English words such as "year" or "days" are legitimately
# rendered as 年 / 天 and must not be treated as a lost unit.
SI_UNIT_RE = re.compile(
    r"(?<![\w])(?:mg|kg|µg|ug|ng|pg|mol|mmol|µmol|umol|nmol|mL|ml|µL|uL|dL|"
    r"nm|µm|um|mm|cm|km|ms|µs|us|ns|ps|kHz|MHz|GHz|THz|kPa|MPa|GPa|mbar|Torr|"
    r"mM|µM|uM|nM|pM|mN|kN|kDa|MDa|kb|Mb|Gb|Hz|mV|kV|mA|µA|kW|MW|mW|"
    r"kJ|MJ|kcal|keV|MeV|GeV|rpm|wt%|vol%|mol%|v/v|w/w|w/v|"
    r"°C|°F|K|Pa|bar|atm|eV|Da|bp|mol/L|g/L)(?![\w])"
)

CROSSREF_LABEL_ZH = re.compile(r"图|表|式|方程|章节|节|附录|算法|补充材料")
CROSSREF_LABEL_EN = re.compile(
    r"(?i)\b(?:fig(?:ure)?|tab(?:le)?|eq(?:uation)?|sec(?:tion)?|appendix|"
    r"algorithm|scheme|supplement)"
)

# Plausible length band for EN -> ZH prose. Outside this the paragraph is
# reported rather than silently accepted.
MIN_LENGTH_RATIO = 0.15
MAX_LENGTH_RATIO = 1.70


def _spans(pattern, text):
    return [(m.start(), m.end()) for m in pattern.finditer(text or "")]


def _inside(span, spans):
    start, end = span
    for a, b in spans:
        if start < b and end > a:
            return True
    return False


def _add(issues, gate, severity, pid, detail):
    issues.append(
        {"gate": gate, "severity": severity, "pid": pid, "detail": detail}
    )


# --------------------------------------------------------------------------
# Per-paragraph gates
# --------------------------------------------------------------------------


def check_numbers(pid, source, target, issues):
    skip = _spans(CITE_BRACKET_RE, source) + _spans(FIGTAB_RE, source)
    missing = []
    for match in NUM_RE.finditer(source):
        if _inside((match.start(), match.end()), skip):
            continue
        token = match.group(0)
        found = any(tokens_match(token, other.group(0)) for other in NUM_RE.finditer(target))
        if not found:
            missing.append(token)
    if missing:
        unique = sorted(set(missing))
        _add(
            issues,
            "number",
            "blocker",
            pid,
            f"{len(unique)} numeric token(s) missing from the translation: "
            + ", ".join(unique[:8]),
        )


def check_units(pid, source, target, issues):
    missing = sorted({m.group(0) for m in SI_UNIT_RE.finditer(source) if m.group(0) not in target})
    if missing:
        _add(
            issues,
            "unit",
            "major",
            pid,
            "SI unit symbol(s) not preserved: " + ", ".join(missing[:8]),
        )


def check_percent(pid, source, target, issues):
    if PERCENT_RE.search(source) and not re.search(r"[%％‰]", target):
        _add(issues, "percent", "major", pid, "source carries a percentage but the translation has no % sign")


def check_citations(pid, source, target, issues):
    lost = []
    for match in CITE_BRACKET_RE.finditer(source):
        marker = norm_ws(match.group(0)).replace(" ", "")
        if marker and marker not in target.replace(" ", ""):
            lost.append(marker)
    for match in CITE_AUTHOR_YEAR_RE.finditer(source):
        marker = norm_ws(match.group(0))
        if marker and marker not in norm_ws(target):
            lost.append(marker)
    if lost:
        _add(
            issues,
            "citation",
            "blocker",
            pid,
            f"{len(lost)} citation marker(s) lost: " + ", ".join(sorted(set(lost))[:6]),
        )


def check_crossrefs(pid, source, target, issues, target_lang):
    refs = [norm_ws(m.group(0)) for m in FIGTAB_RE.finditer(source)]
    if not refs:
        return
    numbers = [norm_digits(r) for r in refs]
    numbers = [n for n in numbers if re.search(r"\d", n)]
    if not numbers:
        return
    target_norm = norm_digits(target)
    missing = [n for n in set(numbers) if not re.search(re.escape(n), target_norm)]
    labels = CROSSREF_LABEL_ZH if target_lang.startswith("zh") else CROSSREF_LABEL_EN
    has_label = bool(labels.search(target))
    if missing:
        _add(
            issues,
            "crossref",
            "major",
            pid,
            "cross-reference number(s) lost: " + ", ".join(sorted(missing)[:6]),
        )
    elif not has_label:
        _add(
            issues,
            "crossref",
            "minor",
            pid,
            "cross-reference numbers survive but no 图/表/式/节 label was found near them",
        )


def check_formula(pid, source, target, issues):
    for match in MATH_DELIM_RE.finditer(source):
        if match.group(0) not in target:
            _add(issues, "formula", "major", pid, "inline TeX expression not preserved verbatim")
            break
    src_greek = set(GREEK_RE.findall(source))
    if src_greek:
        missing = sorted(ch for ch in src_greek if ch not in target)
        if missing:
            _add(
                issues,
                "formula",
                "major",
                pid,
                "Greek symbol(s) lost: " + ", ".join(missing),
            )


def check_negation(pid, source, target, issues, target_lang):
    src = len(NEGATION_EN.findall(source))
    if not src:
        return
    tgt = len(NEGATION_ZH.findall(target)) if target_lang.startswith("zh") else len(
        NEGATION_EN.findall(target)
    )
    if tgt == 0:
        _add(
            issues,
            "negation",
            "blocker",
            pid,
            f"source has {src} negated expression(s) but the translation has none "
            "(polarity may be flipped)",
        )
    elif tgt < max(1, src * 0.5) or tgt > src * 3:
        _add(
            issues,
            "negation",
            "minor",
            pid,
            f"negation count changed from {src} to {tgt}",
        )


def check_hedge(pid, source, target, issues, target_lang):
    src = len(HEDGE_EN.findall(source))
    if not src:
        return
    tgt = len(HEDGE_ZH.findall(target)) if target_lang.startswith("zh") else len(
        HEDGE_EN.findall(target)
    )
    if tgt == 0:
        _add(
            issues,
            "hedge",
            "minor",
            pid,
            f"source hedges/attributes a claim {src}x but the translation hedges 0x",
        )
    elif tgt > src * 4:
        _add(issues, "hedge", "minor", pid, f"translation over-hedges ({tgt} vs {src})")


def check_length(pid, source, target, issues):
    if not source:
        return
    ratio = len(target) / float(len(source))
    if len(source) >= 60 and ratio < MIN_LENGTH_RATIO:
        _add(
            issues,
            "length_ratio",
            "major",
            pid,
            f"translation is only {ratio:.2f} of the source length (possible truncation)",
        )
    elif ratio > MAX_LENGTH_RATIO:
        _add(
            issues,
            "length_ratio",
            "minor",
            pid,
            f"translation is {ratio:.2f}x the source length (possible padding or untranslated echo)",
        )


def check_untranslated(pid, source, target, issues):
    if len(source) >= 40 and norm_ws(target).lower() == norm_ws(source).lower():
        _add(issues, "untranslated", "blocker", pid, "target text is identical to the source")


# --------------------------------------------------------------------------
# Driver
# --------------------------------------------------------------------------


def verify(
    paras,
    translations,
    target_lang="zh",
    glossary_issues=None,
    min_coverage=1.0,
):
    issues = []
    by_pid = {row["pid"]: row for row in paras}
    trans_by_pid = {row.get("pid"): row for row in translations if row.get("pid")}

    expected = [row for row in paras if row.get("role") in TRANSLATE_ROLES]

    # Gate: coverage
    missing = [row["pid"] for row in expected if row["pid"] not in trans_by_pid]
    if missing:
        _add(
            issues,
            "coverage",
            "blocker",
            None,
            f"{len(missing)} translatable paragraph(s) have no translation: "
            + ", ".join(missing[:10])
            + (" ..." if len(missing) > 10 else ""),
        )

    # Gate: order / duplicates
    seen = Counter(row.get("pid") for row in translations if row.get("pid"))
    duplicates = [pid for pid, count in seen.items() if count > 1]
    if duplicates:
        _add(issues, "order", "major", None, "duplicate pid(s): " + ", ".join(sorted(duplicates)[:10]))
    unknown = [pid for pid in trans_by_pid if pid not in by_pid]
    if unknown:
        _add(
            issues,
            "order",
            "major",
            None,
            "translation pid(s) that do not exist in the source: " + ", ".join(unknown[:10]),
        )

    for pid, row in trans_by_pid.items():
        para = by_pid.get(pid)
        if para is None:
            continue
        source = para.get("text") or ""
        target = row.get("target") or row.get("text") or ""

        if not norm_ws(target):
            _add(issues, "coverage", "blocker", pid, "translation is empty")
            continue
        if not row.get("status"):
            _add(issues, "status", "minor", pid, "no run status recorded for this paragraph")
        if row.get("page") is None and para.get("page") is not None:
            _add(issues, "page_anchor", "minor", pid, "translation row carries no page anchor")

        check_untranslated(pid, source, target, issues)
        check_numbers(pid, source, target, issues)
        check_units(pid, source, target, issues)
        check_percent(pid, source, target, issues)
        check_citations(pid, source, target, issues)
        check_crossrefs(pid, source, target, issues, target_lang)
        check_formula(pid, source, target, issues)
        check_negation(pid, source, target, issues, target_lang)
        check_hedge(pid, source, target, issues, target_lang)
        check_length(pid, source, target, issues)

    if glossary_issues:
        issues.extend(glossary_issues)

    # Summary
    by_gate = {}
    by_severity = Counter()
    for issue in issues:
        gate = issue["gate"]
        entry = by_gate.setdefault(gate, Counter())
        entry[issue["severity"]] += 1
        by_severity[issue["severity"]] += 1

    translated = [row for row in translations if row.get("pid") in by_pid]
    ratios = [
        len(row.get("target") or row.get("text") or "") / float(len(by_pid[row["pid"]]["text"]))
        for row in translated
        if by_pid[row["pid"]].get("text")
    ]

    blockers = by_severity.get("blocker", 0)
    present = [row for row in expected if row["pid"] in trans_by_pid]
    coverage_ratio = len(present) / float(len(expected)) if expected else 0.0

    summary = {
        "schema": "bilingual-translation-verification/v1",
        "target_lang": target_lang,
        "translatable_paragraphs": len(expected),
        "translated_paragraphs": len(present),
        "coverage_ratio": round(coverage_ratio, 4),
        "min_coverage_required": min_coverage,
        "issue_count": len(issues),
        "severity": dict(by_severity),
        "gates": {gate: dict(counts) for gate, counts in sorted(by_gate.items())},
        "length_ratio_median": round(statistics.median(ratios), 3) if ratios else None,
        "passed": blockers == 0 and coverage_ratio >= min_coverage,
    }
    return summary, issues


def render_manual_review(paras, translations, issues, summary):
    by_pid = {row["pid"]: row for row in paras}
    trans_by_pid = {row.get("pid"): row for row in translations if row.get("pid")}
    order = {row["pid"]: row.get("order", 0) for row in paras}

    grouped = {}
    for issue in issues:
        grouped.setdefault(issue["pid"], []).append(issue)

    lines = [
        "# Manual review list",
        "",
        "Generated by `verify.py`. Every entry below is a paragraph a human should",
        "read against the source before the translation is treated as final.",
        "",
        f"- translatable paragraphs: {summary['translatable_paragraphs']}",
        f"- translated: {summary['translated_paragraphs']}",
        f"- blockers: {summary['severity'].get('blocker', 0)}",
        f"- passed: {summary['passed']}",
        "",
    ]

    ordered_pids = sorted(grouped, key=lambda pid: (order.get(pid, 10**9) if pid else 10**9))
    for pid in ordered_pids:
        if pid is None:
            lines.append("## Unassigned to a paragraph")
            for issue in grouped[pid]:
                lines.append(f"- **{issue['severity']}** `{issue['gate']}` — {issue['detail']}")
            lines.append("")
            continue
        para = by_pid.get(pid, {})
        row = trans_by_pid.get(pid, {})
        lines.append(f"## {pid} — page {para.get('page')} — {para.get('role')}")
        lines.append("")
        lines.append("> " + (para.get("text") or "")[:600].replace("\n", " "))
        lines.append("")
        lines.append("Target: " + (row.get("target") or row.get("text") or "(missing)")[:600])
        lines.append("")
        for issue in grouped[pid]:
            lines.append(f"- **{issue['severity']}** `{issue['gate']}` — {issue['detail']}")
        lines.append("")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the deterministic translation gates.")
    parser.add_argument("--paras", default=work_path(PARAS_JSONL))
    parser.add_argument("--translations", default=work_path(TRANSLATIONS_JSONL))
    parser.add_argument("--target-lang", default="zh")
    parser.add_argument("--glossary-issues", default=None, help="JSON file with glossary issues")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict", action="store_true", help="exit 1 when blockers exist")
    args = parser.parse_args(argv)

    paras = read_jsonl(args.paras)
    translations = read_jsonl(args.translations)
    if not paras:
        print("no paragraphs found; run extract.py and segment.py first", file=sys.stderr)
        return 2

    glossary_issues = None
    if args.glossary_issues and os.path.exists(args.glossary_issues):
        payload = json.loads(open(args.glossary_issues, encoding="utf-8").read())
        glossary_issues = payload.get("issues") or []

    summary, issues = verify(
        paras, translations, args.target_lang, glossary_issues=glossary_issues
    )

    write_json(work_path(VERIFICATION_JSON), {"summary": summary, "issues": issues})
    write_text(
        work_path("manual_review.md"),
        render_manual_review(paras, translations, issues, summary),
    )

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(
            f"[verify] passed={summary['passed']} coverage={summary['coverage_ratio']:.2f} "
            f"blockers={summary['severity'].get('blocker', 0)} "
            f"major={summary['severity'].get('major', 0)} "
            f"minor={summary['severity'].get('minor', 0)}"
        )
        for issue in issues[:15]:
            print(f"  {issue['severity']:7s} {str(issue['pid']):6s} {issue['gate']:12s} {issue['detail'][:80]}")

    if args.strict and not summary["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
