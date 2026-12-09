#!/usr/bin/env python3
"""One entry point for the deterministic half of the pipeline.

    python3 run_all.py prepare --input /input/paper.pdf --case /input/case.json
    python3 run_all.py check   --case /input/case.json
    python3 run_all.py emit    --case /input/case.json
    python3 run_all.py all     --input /input/paper.pdf --case /input/case.json

`prepare` is everything that needs no model: text extraction, reading-order
repair, paragraph segmentation, term-candidate mining.
`check` runs the glossary enforcement and the translation gates over whatever is
in translations.jsonl.
`emit` builds result.json and bilingual.md.

The model is only ever asked to do the two jobs a rule cannot do: choose the
locked rendering for a term, and translate one paragraph at a time.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import emit_result  # noqa: E402
import extract  # noqa: E402
import glossary as glossary_mod  # noqa: E402
import segment  # noqa: E402
import verify as verify_mod  # noqa: E402
from common import (  # noqa: E402
    GLOSSARY_CSV,
    PARAS_JSONL,
    TRANSLATIONS_JSONL,
    read_jsonl,
    work_path,
)


def stage_prepare(input_path, target_lang="zh", prefer=None, max_terms=120):
    os.makedirs(os.path.dirname(work_path("x")) or ".", exist_ok=True)

    report = extract.run(input_path, prefer=prefer)
    if report["status"] != "ok":
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2

    segmentation = segment.run()
    paras = read_jsonl(work_path(PARAS_JSONL))

    candidates = glossary_mod.mine_candidates(paras, min_count=2, max_terms=max_terms)
    glossary_mod.write_candidates(
        candidates, work_path("glossary_candidates.csv"), target_lang
    )
    if not os.path.exists(work_path(GLOSSARY_CSV)):
        glossary_mod.save_glossary([], work_path(GLOSSARY_CSV))

    print(
        f"[prepare] backend={report['backend']} pages={report['page_count']} "
        f"paragraphs={segmentation['paragraph_count']} "
        f"tables={segmentation.get('table_blocks')} "
        f"two_col_pages={segmentation.get('two_column_pages')} "
        f"term_candidates={len(candidates)}"
    )
    roles = segmentation.get("role_counts") or {}
    translatable = sum(roles.get(role, 0) for role in verify_mod.TRANSLATE_ROLES)
    print(f"[prepare] translatable paragraphs: {translatable}  (roles: {roles})")
    if translatable == 0:
        print("[prepare] nothing to translate; check the text layer", file=sys.stderr)
        return 3
    return 0


def stage_check(target_lang="zh"):
    paras = read_jsonl(work_path(PARAS_JSONL))
    translations = read_jsonl(work_path(TRANSLATIONS_JSONL))
    if not paras:
        print("[check] no paras.jsonl; run `prepare` first", file=sys.stderr)
        return 2

    glossary_rows = glossary_mod.load_glossary(work_path(GLOSSARY_CSV))
    trans_by_pid = {row["pid"]: row for row in translations if row.get("pid")}
    glossary_issues, _used = glossary_mod.check(paras, trans_by_pid, glossary_rows)

    summary, issues = verify_mod.verify(
        paras, translations, target_lang, glossary_issues=glossary_issues
    )
    verify_mod.write_json(
        work_path("verification.json"), {"summary": summary, "issues": issues}
    )
    verify_mod.write_text(
        work_path("manual_review.md"),
        verify_mod.render_manual_review(paras, translations, issues, summary),
    )

    print(
        f"[check] passed={summary['passed']} coverage={summary['coverage_ratio']:.2f} "
        f"blockers={summary['severity'].get('blocker', 0)} "
        f"major={summary['severity'].get('major', 0)} "
        f"minor={summary['severity'].get('minor', 0)}"
    )
    for gate, counts in summary["gates"].items():
        print(f"  {gate:14s} {counts}")
    return 0 if summary["passed"] else 1


def stage_emit(case_path, out_dir=None):
    argv = ["--case", case_path]
    if out_dir:
        argv += ["--out-dir", out_dir]
    return emit_result.main(argv) or 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Deterministic pipeline driver.")
    sub = parser.add_subparsers(dest="stage", required=True)

    p_prep = sub.add_parser("prepare")
    p_prep.add_argument("--input", required=True)
    p_prep.add_argument("--target-lang", default="zh")
    p_prep.add_argument("--prefer", default=None)
    p_prep.add_argument("--max-terms", type=int, default=120)

    p_check = sub.add_parser("check")
    p_check.add_argument("--target-lang", default="zh")

    p_emit = sub.add_parser("emit")
    p_emit.add_argument("--case", default="/input/case.json")
    p_emit.add_argument("--out-dir", default=None)

    p_all = sub.add_parser("all")
    p_all.add_argument("--input", required=True)
    p_all.add_argument("--case", default="/input/case.json")
    p_all.add_argument("--target-lang", default="zh")
    p_all.add_argument("--out-dir", default=None)

    args = parser.parse_args(argv)

    if args.stage == "prepare":
        return stage_prepare(args.input, args.target_lang, args.prefer, args.max_terms)
    if args.stage == "check":
        return stage_check(args.target_lang)
    if args.stage == "emit":
        return stage_emit(args.case, args.out_dir)
    if args.stage == "all":
        code = stage_prepare(args.input, args.target_lang)
        if code:
            return code
        code = stage_check(args.target_lang)
        stage_emit(args.case, args.out_dir)
        return code
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
