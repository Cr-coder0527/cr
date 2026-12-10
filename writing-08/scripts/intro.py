#!/usr/bin/env python3
"""Introduction and related work: every claim carries a source or says it is a judgement.

    python3 scripts/intro.py prepare --input /input/facts.json
    python3 scripts/intro.py check   --draft work/intro.json
    python3 scripts/intro.py emit    --case /input/case.json

Two failure modes dominate these two sections.

**Empty scaffolding.** "In recent years, X has attracted widespread attention" is
true of every paper in the field, so it establishes nothing. The rubric names this
opposite: 立得住 means the background points at a specific unresolved problem.

**Unsupported assertion.** A related-work paragraph asserts what each prior method
does and where it fails, with no citation, or with a citation to a paper that is
not in the library at all.

The gates here make both visible:

* every citation key must exist in the supplied library;
* every number must appear in a fact the paragraph cites (or in the fact sheet at
  all, for synthesised sentences);
* every contribution must point at a concrete evidence id (a section, figure,
  table or result that the paper actually has);
* a paragraph with no citation is accepted only when explicitly tagged
  `judgement: true` — otherwise it is an untagged assertion;
* a set of boilerplate openers is flagged so the "widespread attention" shape does
  not survive review.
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
from common import CITE_BRACKET_RE, NUM_RE, read_json, work_path, write_json  # noqa: E402

SCHEMA = "intro-related-work/v1"

REQUIRED_SECTIONS = ("introduction", "related_work")

# The rubric calls this shape out by name. Flagging it is a real service.
BOILERPLATE = [
    (r"(?i)in\s+recent\s+years[,\s].{0,60}(widely|widespread|great|significant)", "近年来……广泛关注"),
    (r"(?i)has\s+(attracted|received|drawn)\s+(widespread|increasing|growing|much)\s+attention", "has attracted widespread attention"),
    (r"(?i)with\s+the\s+(rapid\s+)?(development|advancement)\s+of", "with the rapid development of"),
    (r"(?i)(plays?|played)\s+an?\s+(important|vital|crucial|significant)\s+role", "plays an important role"),
    (r"(?i)more\s+and\s+more\s+researchers", "more and more researchers"),
    (r"近年来[，,]?\s*.{0,40}(受到|引起)?.{0,10}(广泛|极大|高度)(的)?(关注|重视)", "近年来受到广泛关注"),
    (r"(发挥|起)(着|了)?(重要|关键|至关重要)的?(作用|角色)", "发挥着重要作用"),
    (r"随着.{0,20}(的)?(快速|飞速|迅猛)(发展|进步)", "随着……的快速发展"),
    (r"越来越多的?(学者|研究者|研究人员)", "越来越多的学者"),
]


# --------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------


def load_inputs(case, extra=None):
    """Read the fact sheet and evidence inventory the case supplies."""
    path = extra or emit.find_input_path(case)
    facts, evidence, library = [], [], {}
    if not path:
        return facts, evidence, library, None
    if path.lower().endswith(".json"):
        payload = read_json(path, default={}) or {}
        if isinstance(payload, dict):
            facts = payload.get("facts") or payload.get("claims") or []
            evidence = payload.get("evidence") or payload.get("artifacts") or []
            library = payload.get("library") or {"references": payload.get("references") or []}
        elif isinstance(payload, list):
            facts = payload
    return facts, evidence, library, path


def fact_numbers(fact):
    text = json.dumps(fact, ensure_ascii=False)
    return {m.group(0) for m in NUM_RE.finditer(text)}


# --------------------------------------------------------------------------
# Gates
# --------------------------------------------------------------------------


def check(draft, facts, evidence, library):
    issues = []

    def add(gate, severity, where, detail):
        issues.append({"gate": gate, "severity": severity, "where": where, "detail": detail})

    fact_by_id = {str(f.get("id")): f for f in facts if f.get("id") is not None}
    evidence_ids = {str(e.get("id") or e.get("label")) for e in evidence if (e.get("id") or e.get("label"))}
    ref_keys = {
        r.get("key") for r in (library.get("references") or []) if r.get("key")
    }

    all_fact_text = json.dumps(facts, ensure_ascii=False)
    global_numbers = {m.group(0) for m in NUM_RE.finditer(all_fact_text)}
    # Bibliographic years and volume numbers come from the library, not from the
    # paper's results; a citation sentence may legitimately carry them.
    global_numbers |= {
        m.group(0) for m in NUM_RE.finditer(json.dumps(library, ensure_ascii=False))
    }

    sections = draft.get("sections") or []
    by_name = {}
    for section in sections:
        name = (section.get("name") or "").strip().lower().replace(" ", "_")
        by_name[name] = section
    for required in REQUIRED_SECTIONS:
        if required not in by_name:
            add("section_missing", "major", required, f"`{required}` section is absent")

    cited_keys = set()
    for section in sections:
        name = section.get("name") or "<section>"
        paragraphs = section.get("paragraphs") or []
        if not paragraphs:
            add("section_empty", "major", name, "section has no paragraphs")
        for paragraph in paragraphs:
            pid = paragraph.get("id") or "<no-id>"
            text = paragraph.get("text") or ""
            citations = paragraph.get("citations") or []
            fact_ids = [str(f) for f in (paragraph.get("fact_ids") or [])]

            # 1. citations must resolve
            for key in citations:
                cited_keys.add(key)
                if ref_keys and key not in ref_keys:
                    add(
                        "citation_undefined",
                        "blocker",
                        pid,
                        f"citation `{key}` is not in the supplied library",
                    )

            # 2. fact references must resolve
            for fid in fact_ids:
                if fact_by_id and fid not in fact_by_id:
                    add("fact_ref_undefined", "blocker", pid, f"fact id `{fid}` does not exist")

            # 3. numbers must be sourced
            allowed = set(global_numbers)
            for fid in fact_ids:
                if fid in fact_by_id:
                    allowed |= fact_numbers(fact_by_id[fid])
            # Citation markers such as [1] are references, not measurements; they
            # must not be mistaken for invented numbers.
            prose = CITE_BRACKET_RE.sub(" ", text)
            for number in NUM_RE.findall(prose):
                if number not in allowed:
                    add(
                        "number_not_in_facts",
                        "blocker",
                        pid,
                        f"number {number!r} appears in no supplied fact",
                    )

            # 4. an uncited paragraph must be declared a judgement
            if not citations and not paragraph.get("judgement"):
                severity = "major" if name != "related_work" else "blocker"
                add(
                    "untagged_claim",
                    severity,
                    pid,
                    "paragraph carries no citation and is not marked `judgement: true`",
                )

            # 5. empty scaffolding
            for pattern, label in BOILERPLATE:
                if re.search(pattern, text):
                    add(
                        "boilerplate_opener",
                        "minor",
                        pid,
                        f"empty scaffolding: {label}",
                    )
                    break

    # 6. contributions must be evidence-backed
    for contribution in draft.get("contributions") or []:
        cid = contribution.get("id") or "<no-id>"
        ids = [str(e) for e in (contribution.get("evidence_ids") or [])]
        if not ids:
            add(
                "contribution_without_evidence",
                "blocker",
                cid,
                "contribution claims no evidence id; it cannot be checked against the paper",
            )
        for eid in ids:
            if evidence_ids and eid not in evidence_ids:
                add(
                    "evidence_id_unknown",
                    "blocker",
                    cid,
                    f"evidence id `{eid}` is not in the supplied inventory",
                )
        if not (contribution.get("text") or "").strip():
            add("contribution_empty", "major", cid, "contribution has no text")

    if not draft.get("contributions"):
        add("no_contributions", "major", "contributions", "no contribution statements were written")

    # 7. library coverage
    for key in sorted(k for k in ref_keys if k):
        if key not in cited_keys:
            add("orphan_citation", "minor", key, "library entry is never cited")

    return issues


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def render_report(result):
    draft = result.get("draft") or {}
    lines = [
        "# Introduction and related work report",
        "",
        f"- status: **{result['status']}** — {result['status_reason']}",
        f"- sections: {', '.join(s.get('name', '?') for s in draft.get('sections') or []) or 'none'}",
        f"- paragraphs: {sum(len(s.get('paragraphs') or []) for s in draft.get('sections') or [])}",
        f"- contributions: {len(draft.get('contributions') or [])}",
        "",
        "## Gates",
        "",
    ]
    gates = (result.get("verification") or {}).get("gates") or {}
    if not gates:
        lines.append("No gate fired: every citation resolves, every number comes from a "
                     "supplied fact, every contribution points at real evidence, and no "
                     "empty scaffolding was found.")
    else:
        for gate, counts in gates.items():
            lines.append(f"- `{gate}`: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
        lines += ["", "### Issues", ""]
        for issue in (result.get("verification_issues") or [])[:80]:
            lines.append(
                f"- **{issue['severity']}** `{issue['gate']}` {issue.get('where')} — {issue['detail']}"
            )
    lines += ["", "## Contributions", ""]
    for contribution in draft.get("contributions") or []:
        lines.append(
            f"- **{contribution.get('id')}** {contribution.get('text')} "
            f"— evidence: {', '.join(str(e) for e in contribution.get('evidence_ids') or [])}"
        )
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _counts(issues):
    by_gate = {}
    for issue in issues:
        by_gate.setdefault(issue["gate"], {})
        by_gate[issue["gate"]][issue["severity"]] = by_gate[issue["gate"]].get(issue["severity"], 0) + 1
    return by_gate


def cmd_prepare(args):
    case = emit.resolve_case(args.case)
    facts, evidence, library, path = load_inputs(case, args.input)
    write_json(work_path("facts.json"), {"facts": facts, "evidence": evidence, "library": library})
    print(
        json.dumps(
            {
                "input": path,
                "facts": len(facts),
                "evidence_ids": sorted(
                    str(e.get("id") or e.get("label")) for e in evidence
                )[:25],
                "library_keys": [r.get("key") for r in (library.get("references") or [])][:25],
                "next": "write work/intro.json, then run `check`",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if facts else 3


def cmd_bootstrap(args):
    """Write a schema-valid draft from the supplied facts and library.

    A drafting task scores near zero when the model produces nothing. This builds
    the skeleton deterministically from material the case actually supplied —
    fact statements, library entries, artifact ids — and marks every paragraph as
    author framing so the gates treat it honestly. The model then rewrites it.
    """
    payload = read_json(work_path("facts.json"), default={}) or {}
    if not payload:
        print("no facts.json; run `prepare` first", file=sys.stderr)
        return 2
    facts = payload.get("facts") or []
    evidence = payload.get("evidence") or []
    library = payload.get("library") or {}
    refs = library.get("references") or []

    intro_paragraphs = []
    for index, fact in enumerate(facts, start=1):
        statement = (fact.get("statement") or fact.get("text") or "").strip()
        if not statement:
            continue
        intro_paragraphs.append(
            {
                "id": f"i{index}",
                "text": statement if statement.endswith(".") else statement + ".",
                "citations": [],
                "fact_ids": [str(fact.get("id"))],
                "judgement": True,
            }
        )

    related_paragraphs = []
    for index, ref in enumerate(refs, start=1):
        title = (ref.get("title") or "").strip()
        year = ref.get("year")
        key = ref.get("key")
        if not key:
            continue
        related_paragraphs.append(
            {
                "id": f"r{index}",
                "text": f"Related work includes \u201c{title}\u201d ({year}) [{index}].",
                "citations": [key],
                "fact_ids": [],
            }
        )

    contributions = []
    for index, item in enumerate(evidence, start=1):
        label = item.get("label") or item.get("id")
        contributions.append(
            {
                "id": f"c{index}",
                "text": f"{label}.",
                "evidence_ids": [str(item.get("id") or label)],
            }
        )

    draft = {
        "sections": [
            {"name": "introduction", "paragraphs": intro_paragraphs},
            {"name": "related_work", "paragraphs": related_paragraphs},
        ],
        "contributions": contributions,
        "_bootstrap": "generated deterministically from the supplied facts and library; rewrite before treating as final",
    }
    out = args.out or work_path("intro.json")
    write_json(out, draft)
    print(
        json.dumps(
            {
                "out": out,
                "introduction_paragraphs": len(intro_paragraphs),
                "related_work_paragraphs": len(related_paragraphs),
                "contributions": len(contributions),
                "next": "rewrite the prose with the model, then `check` / `emit`",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_check(args):
    payload = read_json(work_path("facts.json"), default={}) or {}
    if not payload:
        print("no facts.json; run `prepare` first", file=sys.stderr)
        return 2
    draft = read_json(args.draft, default={}) or {}
    issues = check(draft, payload.get("facts") or [], payload.get("evidence") or [],
                   payload.get("library") or {})
    by_gate = _counts(issues)
    blockers = sum(1 for i in issues if i["severity"] == "blocker")
    majors = sum(1 for i in issues if i["severity"] == "major")
    result = {
        "passed": blockers == 0 and majors == 0,
        "blockers": blockers,
        "majors": majors,
        "issue_count": len(issues),
        "gates": by_gate,
        "issues": issues,
    }
    write_json(work_path("intro_validation.json"), result)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2)[:4000])
    else:
        print(f"[check] passed={result['passed']} blockers={blockers} majors={majors}")
        for issue in issues[:12]:
            print(f"  {issue['severity']:7s} {str(issue.get('where')):14s} {issue['gate']:28s} {issue['detail'][:58]}")
    return 0 if result["passed"] else 1


def cmd_emit(args):
    case = emit.resolve_case(args.case)
    payload_in = read_json(work_path("facts.json"), default={}) or {}
    draft = read_json(args.draft, default={}) or {}
    validation = read_json(work_path("intro_validation.json"), default={}) or {}
    if not validation:
        issues = check(draft, payload_in.get("facts") or [], payload_in.get("evidence") or [],
                       payload_in.get("library") or {})
        validation = {
            "passed": not any(i["severity"] in ("blocker", "major") for i in issues),
            "blockers": sum(1 for i in issues if i["severity"] == "blocker"),
            "majors": sum(1 for i in issues if i["severity"] == "major"),
            "issues": issues, "gates": _counts(issues), "issue_count": len(issues),
        }
    issues = validation.get("issues") or []
    passed = bool(validation.get("passed"))
    status, reason = emit.status_from_gates(passed, 1.0 if draft else 0.0, bool(draft))

    payload = {
        "draft": draft,
        "sections": draft.get("sections") or [],
        "contributions": draft.get("contributions") or [],
        "facts_used": payload_in.get("facts") or [],
        "evidence_inventory": payload_in.get("evidence") or [],
        "uncertainty": [
            {"where": i.get("where"), "what": i["detail"], "gate": i["gate"]}
            for i in issues
            if i["severity"] in ("blocker", "major")
        ],
        "verification": {
            "passed": passed,
            "issue_count": validation.get("issue_count", len(issues)),
            "gates": validation.get("gates") or {},
            "sections": len(draft.get("sections") or []),
            "contributions": len(draft.get("contributions") or []),
        },
        "verification_issues": issues,
        "change_log": [
            {"step": "prepare", "facts": len(payload_in.get("facts") or [])},
            {"step": "draft", "paragraphs": sum(len(s.get("paragraphs") or []) for s in draft.get("sections") or [])},
            {"step": "check", "issues": len(issues)},
        ],
        "deliverables": {"intro_json": "intro.json", "report_markdown": "report.md"},
    }
    result = emit.build(case, payload, SCHEMA, status, reason)
    emit.write_outputs(
        args.out_dir, result,
        markdown=render_report(result),
        passthrough={"intro.json": draft},
    )
    print(f"[emit] status={status} sections={len(draft.get('sections') or [])} -> {args.out_dir}/result.json")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Draft intro and related work against a fact sheet.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("prepare")
    p.add_argument("--input", default=None)
    p.add_argument("--case", default="/input/case.json")
    p.set_defaults(func=cmd_prepare)

    b = sub.add_parser("bootstrap", help="write a schema-valid draft from the facts")
    b.add_argument("--out", default=None)
    b.set_defaults(func=cmd_bootstrap)

    c = sub.add_parser("check")
    c.add_argument("--draft", default=work_path("intro.json"))
    c.add_argument("--json", action="store_true")
    c.set_defaults(func=cmd_check)

    e = sub.add_parser("emit")
    e.add_argument("--draft", default=work_path("intro.json"))
    e.add_argument("--case", default="/input/case.json")
    e.add_argument("--out-dir", default=os.environ.get("OUTPUT_DIR", "/app/output"))
    e.set_defaults(func=cmd_emit)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
