#!/usr/bin/env python3
"""Academic language editing as an exact patch, not a rewrite.

    python3 scripts/edit.py prepare --input /input/manuscript.txt --case /input/case.json
    python3 scripts/edit.py check   --edits work/edits.json
    python3 scripts/edit.py emit    --case /input/case.json

The failure this skill prevents is the "polish" that quietly changes the science.
A model asked to improve a paragraph returns fluent prose in which *not
significant* became *significant*, *may improve* became *improves*, and `3.57%`
became `3.6%`. Nobody notices, because the result reads better.

So editing is modelled as a **patch**: each edit names an exact span of the source
and its replacement. Then:

* every `original` must be a literal substring of the source (no paraphrased
  "before" text);
* applying the non-overlapping edits in order must reproduce the revised document
  byte for byte;
* numbers, citation markers, negation and hedging strength must be identical on
  both sides of an edit;
* every edit carries a type from a controlled list and a reason.

The revised document is therefore a *consequence* of the edit list, not a second
independent generation.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "core"))

import emit  # noqa: E402
from common import (  # noqa: E402
    CITE_AUTHOR_YEAR_RE,
    CITE_BRACKET_RE,
    HEDGE_EN,
    NEGATION_EN,
    NUM_RE,
    read_json,
    read_text,
    work_path,
    write_json,
    write_text,
)

SCHEMA = "academic-edit-patch/v1"

EDIT_TYPES = {
    "grammar", "agreement", "article", "preposition", "punctuation", "spelling",
    "tense", "syntax", "terminology", "register", "clarity", "concision",
    "transition", "style",
}
PRESERVING_TYPES = {
    "grammar", "agreement", "article", "preposition", "punctuation", "spelling",
    "tense", "syntax", "clarity", "concision", "transition", "style", "register",
}


# --------------------------------------------------------------------------
# Patch application
# --------------------------------------------------------------------------


def resolve_spans(source, edits):
    """Locate each edit in the source and order them by position.

    Ordering by the edit list or by span length is wrong: a short edit later in
    the paragraph would be applied first and push the cursor past an earlier one.
    Position is the only stable key, so it is resolved first.
    """
    resolved = []
    problems = []
    for edit in edits:
        original = edit.get("original") or ""
        if not original:
            continue
        position = edit.get("start")
        if not isinstance(position, int) or position < 0:
            position = source.find(original)
        if position < 0:
            problems.append(
                f"edit {edit.get('id')}: original text is not present in the source"
            )
            continue
        resolved.append((position, position + len(original), edit))
    resolved.sort(key=lambda item: (item[0], item[1]))
    return resolved, problems


def apply_edits(source, edits):
    """Apply non-overlapping edits in source order; return (revised, spans, error)."""
    spans, problems = resolve_spans(source, edits)
    if problems:
        return None, spans, "; ".join(problems[:3])
    cursor = 0
    for start, end, edit in spans:
        if start < cursor:
            return (
                None,
                spans,
                f"edit {edit.get('id')}: overlaps the previous edit at offset {start}",
            )
        cursor = end

    out = []
    cursor = 0
    for start, end, edit in spans:
        out.append(source[cursor:start])
        out.append(edit.get("replacement") or "")
        cursor = end
    out.append(source[cursor:])
    return "".join(out), spans, ""


def _numbers(text):
    return sorted(m.group(0) for m in NUM_RE.finditer(text or ""))


def _citations(text):
    return sorted(
        [m.group(0).replace(" ", "") for m in CITE_BRACKET_RE.finditer(text or "")]
        + [m.group(0) for m in CITE_AUTHOR_YEAR_RE.finditer(text or "")]
    )


def _count(pattern, text):
    return len(pattern.findall(text or ""))


# --------------------------------------------------------------------------
# Gates
# --------------------------------------------------------------------------


def check(source, edits, revised=None):
    issues = []

    def add(gate, severity, eid, detail):
        issues.append({"gate": gate, "severity": severity, "edit": eid, "detail": detail})

    if not edits:
        add("no_edits", "minor", None, "the edit list is empty; nothing was changed")
        return issues, source, []

    resolved, _problems = resolve_spans(source, edits)
    position_by_id = {edit.get("id"): start for start, _end, edit in resolved}

    seen_spans = []
    for edit in edits:
        eid = edit.get("id") or "<no-id>"
        original = edit.get("original") or ""
        replacement = edit.get("replacement") or ""

        if not original:
            add("edit_missing_original", "blocker", eid, "edit has no original text")
            continue
        if original not in source:
            add(
                "span_not_in_source",
                "blocker",
                eid,
                "original text is not a literal substring of the source, so the edit "
                "cannot be applied or checked",
            )

        edit_type = edit.get("type")
        if edit_type not in EDIT_TYPES:
            add("type_out_of_vocab", "major", eid, f"type `{edit_type}` not in {sorted(EDIT_TYPES)}")
        if not (edit.get("reason") or "").strip():
            add("reason_missing", "major", eid, "edit has no stated reason")

        # meaning-preservation checks
        src_numbers = _numbers(original)
        dst_numbers = _numbers(replacement)
        if src_numbers != dst_numbers:
            add(
                "number_changed",
                "blocker",
                eid,
                f"numbers differ across the edit: {src_numbers} -> {dst_numbers}",
            )
        elif [m.group(0) for m in NUM_RE.finditer(original)] != [
            m.group(0) for m in NUM_RE.finditer(replacement)
        ]:
            # Same multiset, different order: "41.2 against 41.0" turned into
            # "41.0 against 41.2" swaps which system got which score.
            add(
                "number_order_changed",
                "major",
                eid,
                "the same numbers appear in a different order, which can swap their referents",
            )
        if _citations(original) != _citations(replacement):
            add(
                "citation_changed",
                "blocker",
                eid,
                f"citation markers differ: {_citations(original)} -> {_citations(replacement)}",
            )
        if _count(NEGATION_EN, original) != _count(NEGATION_EN, replacement):
            add(
                "polarity_changed",
                "blocker",
                eid,
                f"negation count changed from {_count(NEGATION_EN, original)} to "
                f"{_count(NEGATION_EN, replacement)}",
            )
        src_hedge = _count(HEDGE_EN, original)
        dst_hedge = _count(HEDGE_EN, replacement)
        if dst_hedge < src_hedge:
            add(
                "hedge_weakened",
                "major",
                eid,
                f"hedging/attribution dropped from {src_hedge} to {dst_hedge}; the claim "
                "is now stronger than the source supports",
            )

        start = position_by_id.get(eid)
        if isinstance(start, int) and start >= 0:
            for s0, e0, other in seen_spans:
                if start < e0 and start + len(original) > s0:
                    add("edit_overlap", "blocker", eid, f"overlaps edit {other}")
            seen_spans.append((start, start + len(original), eid))

    rebuilt, spans, error = apply_edits(source, edits)
    if error:
        add("patch_failed", "blocker", None, error)

    if rebuilt is not None and revised is not None:
        if rebuilt.strip() != revised.strip():
            add(
                "revised_mismatch",
                "major",
                None,
                "the supplied revised text is not the source with the edits applied; one "
                "of the two is stale",
            )
    return issues, (rebuilt if rebuilt is not None else source), spans


def diff_summary(source, revised):
    """Line-level before/after counts, for the human summary."""
    return {
        "source_chars": len(source),
        "revised_chars": len(revised),
        "source_words": len(source.split()),
        "revised_words": len(revised.split()),
        "changed": source != revised,
    }


def render_report(result, source, revised):
    lines = [
        "# Academic editing report",
        "",
        f"- status: **{result['status']}** — {result['status_reason']}",
        f"- edits applied: {len(result.get('edits') or [])}",
        f"- words: {len(source.split())} → {len(revised.split())}",
        "",
        "## Gates",
        "",
    ]
    gates = (result.get("verification") or {}).get("gates") or {}
    if not gates:
        lines.append("No gate fired: every edit is a literal span, the patch applies "
                     "exactly, and no number, citation, negation or hedge changed.")
    else:
        for gate, counts in gates.items():
            lines.append(f"- `{gate}`: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
        lines += ["", "### Issues", ""]
        for issue in (result.get("verification_issues") or [])[:80]:
            lines.append(
                f"- **{issue['severity']}** `{issue['gate']}` {issue.get('edit')} — {issue['detail']}"
            )
    lines += ["", "## Edits", ""]
    for edit in result.get("edits") or []:
        lines.append(f"### {edit.get('id')} · {edit.get('type')}")
        lines.append("")
        lines.append(f"- before: {edit.get('original')}")
        lines.append(f"- after:  {edit.get('replacement')}")
        lines.append(f"- reason: {edit.get('reason')}")
        lines.append("")
    lines += ["## Reviewed text", "", revised]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def load_source(args, case):
    if args.input and os.path.exists(args.input):
        if args.input.lower().endswith(".pdf"):
            import extract
            import segment
            from common import PARAS_JSONL, read_jsonl

            extract.run(args.input, prefer=args.prefer)
            segment.run()
            return "\n\n".join(p["text"] for p in read_jsonl(work_path(PARAS_JSONL)))
        return read_text(args.input)
    path = emit.find_input_path(case)
    if path and path.lower().endswith(".pdf"):
        import extract
        import segment
        from common import PARAS_JSONL, read_jsonl

        extract.run(path, prefer=args.prefer)
        segment.run()
        return "\n\n".join(p["text"] for p in read_jsonl(work_path(PARAS_JSONL)))
    if path:
        return read_text(path)
    return ""


def cmd_prepare(args):
    case = emit.resolve_case(args.case)
    source = load_source(args, case)
    if not source.strip():
        print("[prepare] no source text found", file=sys.stderr)
        return 2
    write_text(work_path("source.txt"), source)
    paragraphs = [p for p in source.split("\n\n") if p.strip()]
    print(
        json.dumps(
            {
                "chars": len(source),
                "words": len(source.split()),
                "paragraphs": len(paragraphs),
                "edit_types": sorted(EDIT_TYPES),
                "next": "write work/edits.json, then run `check`",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_check(args):
    source = read_text(work_path("source.txt"))
    if not source:
        print("no source.txt; run `prepare` first", file=sys.stderr)
        return 2
    payload = read_json(args.edits, default={}) or {}
    edits = payload.get("edits") if isinstance(payload, dict) else payload
    if not isinstance(edits, list):
        print("edits file must be a list or {\"edits\": [...]}", file=sys.stderr)
        return 2
    revised = payload.get("revised") if isinstance(payload, dict) else None
    issues, rebuilt, _spans = check(source, edits, revised)
    blockers = sum(1 for i in issues if i["severity"] == "blocker")
    majors = sum(1 for i in issues if i["severity"] == "major")
    result = {
        "passed": blockers == 0 and majors == 0,
        "blockers": blockers,
        "majors": majors,
        "issue_count": len(issues),
        "issues": issues,
        "edits": len(edits),
    }
    write_json(work_path("edit_validation.json"), result)
    write_text(work_path("revised.txt"), rebuilt)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2)[:4000])
    else:
        print(f"[check] passed={result['passed']} edits={len(edits)} blockers={blockers} majors={majors}")
        for issue in issues[:12]:
            print(f"  {issue['severity']:7s} {str(issue.get('edit')):10s} {issue['gate']:20s} {issue['detail'][:70]}")
    return 0 if result["passed"] else 1


def cmd_emit(args):
    case = emit.resolve_case(args.case)
    source = read_text(work_path("source.txt"))
    payload = read_json(args.edits, default={}) or {}
    edits = payload.get("edits") if isinstance(payload, dict) else payload
    edits = edits or []
    revised_given = payload.get("revised") if isinstance(payload, dict) else None
    validation = read_json(work_path("edit_validation.json"), default={}) or {}
    if not validation:
        issues, rebuilt, _ = check(source, edits, revised_given)
        validation = {
            "passed": not any(i["severity"] in ("blocker", "major") for i in issues),
            "issues": issues, "issue_count": len(issues),
            "blockers": sum(1 for i in issues if i["severity"] == "blocker"),
            "majors": sum(1 for i in issues if i["severity"] == "major"),
        }

    issues = validation.get("issues") or []
    rebuilt, spans, _ = apply_edits(source, edits)
    revised = rebuilt if rebuilt is not None else (revised_given or source)
    passed = bool(validation.get("passed"))
    status, reason = emit.status_from_gates(passed, 1.0 if source else 0.0, bool(source))

    by_gate = {}
    for issue in issues:
        by_gate.setdefault(issue["gate"], {})
        by_gate[issue["gate"]][issue["severity"]] = (
            by_gate[issue["gate"]].get(issue["severity"], 0) + 1
        )

    for edit in edits:
        if edit.get("start") is None and edit.get("original"):
            edit["start"] = source.find(edit["original"])

    result_payload = {
        "edits": edits,
        "revised": revised,
        "diff": diff_summary(source, revised),
        "edit_types_used": sorted({e.get("type") for e in edits if e.get("type")}),
        "uncertainty": [
            {"edit": i.get("edit"), "what": i["detail"], "gate": i["gate"]}
            for i in issues
            if i["severity"] in ("blocker", "major")
        ],
        "verification": {
            "passed": passed,
            "issue_count": len(issues),
            "severity": {},
            "gates": by_gate,
            "edit_count": len(edits),
        },
        "verification_issues": issues,
        "change_log": [{"step": "edit", "edits": len(edits)},
                       {"step": "patch", "applied": len(spans)},
                       {"step": "check", "issues": len(issues)}],
        "deliverables": {"revised_markdown": "revised.md", "edits_json": "edits.json"},
    }
    for issue in issues:
        result_payload["verification"]["severity"][issue["severity"]] = (
            result_payload["verification"]["severity"].get(issue["severity"], 0) + 1
        )

    result = emit.build(case, result_payload, SCHEMA, status, reason)
    emit.write_outputs(
        args.out_dir, result,
        markdown=render_report(result, source, revised),
        passthrough={"revised.md": revised, "edits.json": {"edits": edits, "revised": revised}},
    )
    print(f"[emit] status={status} edits={len(edits)} -> {args.out_dir}/result.json")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Apply academic edits as an exact patch.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("prepare")
    p.add_argument("--input", default=None)
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--prefer", default=None)
    p.set_defaults(func=cmd_prepare)

    c = sub.add_parser("check")
    c.add_argument("--edits", default=work_path("edits.json"))
    c.add_argument("--json", action="store_true")
    c.set_defaults(func=cmd_check)

    e = sub.add_parser("emit")
    e.add_argument("--edits", default=work_path("edits.json"))
    e.add_argument("--case", default="/input/case.json")
    e.add_argument("--out-dir", default=os.environ.get("OUTPUT_DIR", "/app/output"))
    e.set_defaults(func=cmd_emit)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
