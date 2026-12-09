#!/usr/bin/env python3
"""Structured reading notes: a paper card that can be traced back, section by section.

    python3 scripts/notes.py prepare --input /input/paper.pdf
    python3 scripts/notes.py validate --notes work/notes.json
    python3 scripts/notes.py emit --case /input/case.json

The failure this skill prevents is the summary that could describe almost any
paper. A generic abstract-shaped paragraph has no anchors, so a reader cannot
tell whether it came from this paper's Section 4 or from the model's memory of
the field.

Two rules do the work:

* **The skeleton comes from the paper.** Sections are taken from the parsed
  heading tree, not from a template. A note that does not correspond to a real
  heading is rejected.
* **Every note item cites paragraph ids.** And any number in a note must appear
  in one of the paragraphs it cites, so a note cannot carry an invented figure.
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
from anchor import AnchorIndex, norm_quote, summarize  # noqa: E402
from common import (  # noqa: E402
    EXTRACTION_JSON,
    PARAS_JSONL,
    read_json,
    read_jsonl,
    work_path,
    write_json,
)

SCHEMA = "structured-reading-notes/v1"

CARD_FIELDS = ("research_question", "data", "method", "findings", "limitations")
SECTION_FIELDS = ("purpose", "method", "result", "conclusion")
NUMBER_RE = re.compile(r"[-+]?\d+(?:\.\d+)?%?")
MIN_ANCHOR_CHARS = 40


# --------------------------------------------------------------------------
# Section model from the paper itself
# --------------------------------------------------------------------------


def build_sections(paras):
    """Heading tree plus the body paragraphs that fall under each heading."""
    sections = []
    current = None
    for para in paras:
        role = para.get("role")
        text = (para.get("text") or "").strip()
        if role == "section_heading":
            current = {
                "heading_pid": para["pid"],
                "page": para.get("page"),
                "title": re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", text)[:160],
                "raw_title": text[:160],
                "body_pids": [],
            }
            sections.append(current)
        elif role == "body" and current is not None:
            current["body_pids"].append(para["pid"])
    return sections


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------


def validate(notes, index, sections, require_sections=None):
    issues = []

    def add(gate, severity, where, detail):
        issues.append({"gate": gate, "severity": severity, "where": where, "detail": detail})

    card = notes.get("paper_card") or {}
    for field in CARD_FIELDS:
        value = card.get(field)
        if not value:
            add("card_missing_field", "blocker", "paper_card", f"`{field}` is empty")

    card_anchors = notes.get("card_anchors") or {}
    for field in CARD_FIELDS:
        if not card.get(field):
            continue
        anchors = card_anchors.get(field) or card.get(field + "_pids") or []
        if not anchors:
            add(
                "card_unanchored",
                "blocker",
                "paper_card",
                f"`{field}` has no supporting paragraph ids",
            )
            continue
        bad = [pid for pid in anchors if pid not in index.by_pid]
        if bad:
            add("anchor_missing", "blocker", "paper_card", f"`{field}` cites unknown pids {bad}")
        _check_numbers(str(card[field]), anchors, index, "paper_card", field, add)

    heading_pids = {s["heading_pid"]: s for s in sections}
    by_pid = index.by_pid

    seen_titles = {}
    for note in notes.get("sections") or []:
        where = note.get("heading_pid") or note.get("title") or "<no-heading>"
        pid = note.get("heading_pid")
        if not pid:
            add("section_unanchored", "blocker", where, "section note has no heading pid")
            continue
        if pid not in by_pid:
            add("anchor_missing", "blocker", where, f"heading pid {pid} is not in the model")
            continue
        if pid not in heading_pids:
            add(
                "section_not_a_heading",
                "major",
                where,
                f"{pid} is a `{by_pid[pid].get('role')}` block, not a section heading",
            )

        stated_page = note.get("page")
        model_page = index.page(pid)
        if stated_page is not None and model_page is not None and stated_page != model_page:
            add(
                "page_mismatch",
                "blocker",
                where,
                f"note says page {stated_page}, heading is on page {model_page}",
            )

        if not note.get("title"):
            add("section_missing_title", "minor", where, "section note has no title")

        key = norm_quote(note.get("title") or "")
        if key and key in seen_titles:
            add("duplicate_section", "major", where, "section note repeats an earlier title")
        seen_titles[key] = where

        anchors = note.get("anchor_pids") or []
        if not anchors:
            add(
                "section_unanchored",
                "blocker",
                where,
                "section note cites no paragraph, so nothing in it can be checked",
            )
        else:
            bad = [a for a in anchors if a not in by_pid]
            if bad:
                add("anchor_missing", "blocker", where, f"unknown pids {bad}")
            thin = [a for a in anchors if len(index.text(a) or "") < MIN_ANCHOR_CHARS]
            if len(thin) == len(anchors):
                add(
                    "anchor_too_thin",
                    "major",
                    where,
                    "every anchor is a short line (heading or label); notes are not "
                    "grounded in prose",
                )

        filled = [f for f in SECTION_FIELDS if note.get(f)]
        if not filled:
            add("section_empty", "major", where, "section note has none of purpose/method/result/conclusion")
        for field in filled:
            if field in ("result", "conclusion"):
                _check_numbers(str(note[field]), anchors, index, where, field, add)

    # Coverage: how much of the body is reachable from the notes.
    covered = set()
    for note in notes.get("sections") or []:
        covered.update(note.get("anchor_pids") or [])
        pid = note.get("heading_pid")
        if pid in heading_pids:
            covered.update(heading_pids[pid]["body_pids"])
    body = {p["pid"] for p in index.paras if p.get("role") == "body"}
    if body:
        ratio = len(body & covered) / float(len(body))
        if ratio < 0.6:
            add(
                "section_coverage",
                "major",
                "document",
                f"only {ratio:.0%} of body paragraphs sit under a noted section",
            )

    return issues


def _check_numbers(text, anchors, index, where, field, add):
    """Any number in a note must appear in one of the paragraphs it cites."""
    numbers = NUMBER_RE.findall(text)
    if not numbers:
        return
    haystack = " ".join(norm_quote(index.text(pid)) for pid in anchors)
    missing = sorted({n for n in numbers if n not in haystack})
    if missing:
        add(
            "number_not_in_anchor",
            "blocker",
            where,
            f"`{field}` contains number(s) absent from every cited paragraph: "
            + ", ".join(missing[:6]),
        )


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def render_report(result):
    card = result.get("paper_card") or {}
    lines = [
        "# Structured reading notes",
        "",
        f"- status: **{result['status']}** — {result['status_reason']}",
        f"- sections noted: {len(result.get('sections') or [])}",
        "",
        "## Paper card",
        "",
    ]
    for field in CARD_FIELDS:
        lines.append(f"**{field}** — {card.get(field) or '_(not reported)_'}")
        lines.append("")
    lines += ["## Sections", ""]
    for note in result.get("sections") or []:
        anchors = ", ".join(note.get("anchor_pids") or [])
        lines.append(
            f"### {note.get('title')}  *(p{note.get('page')}, {note.get('heading_pid')})*"
        )
        for field in SECTION_FIELDS:
            if note.get(field):
                lines.append(f"- **{field}**: {note[field]}")
        lines.append(f"- **anchors**: {anchors}")
        lines.append("")
    gates = (result.get("verification") or {}).get("gates") or {}
    lines += ["## Gates", ""]
    if not gates:
        lines.append("No gate fired.")
    else:
        for gate, counts in gates.items():
            lines.append(f"- `{gate}`: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
        lines += ["", "### Issues", ""]
        for issue in (result.get("verification_issues") or [])[:80]:
            lines.append(
                f"- **{issue['severity']}** `{issue['gate']}` {issue.get('where')} — {issue['detail']}"
            )
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def cmd_prepare(args):
    if not args.input:
        print("--input is required", file=sys.stderr)
        return 2
    import extract
    import segment

    extraction = extract.run(args.input, prefer=args.prefer)
    segmentation = segment.run()
    paras = read_jsonl(work_path(PARAS_JSONL))
    sections = build_sections(paras)
    write_json(
        work_path("sections.json"),
        {"sections": [{k: v for k, v in s.items()} for s in sections]},
    )
    print(
        json.dumps(
            {
                "backend": extraction.get("backend"),
                "pages": extraction.get("page_count"),
                "paragraphs": len(paras),
                "sections": len(sections),
                "section_titles": [s["title"] for s in sections][:25],
                "next": "write work/notes.json, then run `validate`",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if paras else 3


def cmd_validate(args):
    index = AnchorIndex.load()
    if not index.paras:
        print("no paragraph model; run `prepare` first", file=sys.stderr)
        return 2
    notes = read_json(args.notes, default={}) or {}
    sections = build_sections(index.paras)
    issues = validate(notes, index, sections)
    by_gate, by_severity = summarize(issues)
    blockers = by_severity.get("blocker", 0)
    majors = by_severity.get("major", 0)
    payload = {
        "passed": blockers == 0 and majors == 0 and bool(notes.get("paper_card")),
        "blockers": blockers,
        "majors": majors,
        "issue_count": len(issues),
        "severity": by_severity,
        "gates": by_gate,
        "issues": issues,
        "section_count": len(sections),
        "noted_sections": len(notes.get("sections") or []),
    }
    write_json(work_path("notes_validation.json"), payload)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2)[:4000])
    else:
        print(
            f"[validate] passed={payload['passed']} blockers={blockers} majors={majors} "
            f"sections={payload['noted_sections']}/{len(sections)}"
        )
        for issue in issues[:12]:
            print(f"  {issue['severity']:7s} {str(issue.get('where')):12s} {issue['gate']:22s} {issue['detail'][:70]}")
    return 0 if payload["passed"] else 1


def cmd_emit(args):
    case = emit.resolve_case(args.case)
    index = AnchorIndex.load()
    notes = read_json(args.notes, default={}) or {}
    sections = build_sections(index.paras)
    validation = read_json(work_path("notes_validation.json"), default={}) or {}
    if not validation:
        issues = validate(notes, index, sections)
        by_gate, by_severity = summarize(issues)
        validation = {
            "passed": not any(i["severity"] in ("blocker", "major") for i in issues),
            "severity": by_severity,
            "gates": by_gate,
            "issues": issues,
            "issue_count": len(issues),
        }
    extraction = read_json(work_path(EXTRACTION_JSON), default={}) or {}
    issues = validation.get("issues") or []
    passed = bool(validation.get("passed"))

    for note in notes.get("sections") or []:
        if note.get("heading_pid") and note.get("page") is None:
            note["page"] = index.page(note["heading_pid"])
        note["anchor_details"] = [
            {"pid": pid, "page": index.page(pid),
             "role": (index.by_pid.get(pid) or {}).get("role")}
            for pid in (note.get("anchor_pids") or [])
            if pid in index.by_pid
        ]

    status, reason = emit.status_from_gates(passed, 1.0 if notes.get("paper_card") else 0.0,
                                            bool(notes.get("paper_card")))
    if extraction.get("has_text_layer") is False:
        status, reason = "partial", "the PDF text layer is thin; notes may rest on partial text"

    payload = {
        "paper_card": notes.get("paper_card") or {},
        "card_anchors": notes.get("card_anchors") or {},
        "sections": notes.get("sections") or [],
        "document_sections": [
            {"heading_pid": s["heading_pid"], "title": s["title"], "page": s["page"],
             "body_paragraphs": len(s["body_pids"])}
            for s in sections
        ],
        "evidence": {
            pid: {"page": index.page(pid), "role": (index.by_pid.get(pid) or {}).get("role")}
            for pid in (index.by_pid if len(index.by_pid) < 800 else list(index.by_pid)[:800])
        },
        "uncertainty": [
            {"where": i.get("where"), "what": i["detail"], "gate": i["gate"]}
            for i in issues
            if i["severity"] in ("blocker", "major")
        ],
        "verification": {
            "passed": passed,
            "issue_count": validation.get("issue_count", len(issues)),
            "severity": validation.get("severity") or {},
            "gates": validation.get("gates") or {},
            "noted_sections": len(notes.get("sections") or []),
            "document_sections": len(sections),
        },
        "verification_issues": issues,
        "change_log": [
            {"step": "parse", "paragraphs": len(index.paras)},
            {"step": "note", "sections": len(notes.get("sections") or [])},
            {"step": "validate", "issues": len(issues)},
        ],
        "deliverables": {"notes_json": "notes.json", "report_markdown": "report.md"},
    }
    result = emit.build(case, payload, SCHEMA, status, reason)
    emit.write_outputs(
        args.out_dir,
        result,
        markdown=render_report(result),
        passthrough={"notes.json": {
            "paper_card": payload["paper_card"],
            "card_anchors": payload["card_anchors"],
            "sections": payload["sections"],
        }},
    )
    print(f"[emit] status={status} sections={len(payload['sections'])} -> {args.out_dir}/result.json")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build anchored structured reading notes.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("prepare")
    p.add_argument("--input", default=None)
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--prefer", default=None)
    p.set_defaults(func=cmd_prepare)

    v = sub.add_parser("validate")
    v.add_argument("--notes", default=work_path("notes.json"))
    v.add_argument("--json", action="store_true")
    v.set_defaults(func=cmd_validate)

    e = sub.add_parser("emit")
    e.add_argument("--notes", default=work_path("notes.json"))
    e.add_argument("--case", default="/input/case.json")
    e.add_argument("--out-dir", default=os.environ.get("OUTPUT_DIR", "/app/output"))
    e.set_defaults(func=cmd_emit)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
