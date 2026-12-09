#!/usr/bin/env python3
"""Methods and experiments section: every parameter must come from a real source file.

    python3 scripts/methods.py prepare --input /input/bundle_dir
    python3 scripts/methods.py check   --draft work/methods.json
    python3 scripts/methods.py emit    --case /input/case.json

The failure this skill prevents is the most expensive one in a methods section: a
number that was never in any config. A model writing "we trained for 300 epochs
with a learning rate of 1e-4" produces fluent, plausible, reproducible-looking
prose — and the run actually used 200 epochs.

So the rule is:

    every numeric value written into the steps or the parameter table must appear
    verbatim in the material the case supplied (config, log, notes).

The material is concatenated once at `prepare` time and every number is checked
against that haystack. A value the model believes is missing stays missing and is
reported, never filled in.

Two other things a methods section needs and a model usually skips: each step must
declare its input, operation and output, and the section must state what is
**unknown** so a reader knows what would block reproduction.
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
    NUM_RE,
    read_json,
    read_text,
    work_path,
    write_json,
    write_text,
)

SCHEMA = "methods-section/v1"

TEXT_SUFFIXES = {".txt", ".md", ".json", ".yaml", ".yml", ".toml", ".ini",
                 ".cfg", ".log", ".csv", ".py", ".sh", ".cfg"}

PLACEHOLDER_RE = re.compile(r"<[^>\n]{2,40}>|\bTODO\b|\bTBD\b|\bXXX\b|待补|待确认")
REQUIRED_STEP_FIELDS = ("id", "operation", "input", "output")
REQUIRED_SECTIONS = ("steps", "parameters", "reproducibility")


# --------------------------------------------------------------------------
# Source material
# --------------------------------------------------------------------------


def gather_material(path):
    """Concatenate every text file the case supplies, plus figure out its shape."""
    if os.path.isdir(path):
        chunks = []
        files = []
        for root, _dirs, names in os.walk(path):
            for name in sorted(names):
                full = os.path.join(root, name)
                if os.path.splitext(name)[1].lower() not in TEXT_SUFFIXES:
                    continue
                try:
                    if os.path.getsize(full) > 2_000_000:
                        continue
                except OSError:
                    continue
                chunks.append(read_text(full))
                files.append(os.path.relpath(full, path))
        return "\n\n".join(chunks), files
    return read_text(path), [os.path.basename(path)]


def numbers_in(text):
    return {m.group(0) for m in NUM_RE.finditer(text or "")}


# --------------------------------------------------------------------------
# Gates
# --------------------------------------------------------------------------


def check(draft, material):
    issues = []

    def add(gate, severity, where, detail):
        issues.append({"gate": gate, "severity": severity, "where": where, "detail": detail})

    allowed = numbers_in(material)
    allowed_norm = {n.replace(",", "") for n in allowed}

    for section in REQUIRED_SECTIONS:
        if section not in draft or not draft.get(section):
            add("section_missing", "major", section, f"`{section}` is empty or absent")

    steps = draft.get("steps") or []
    if not steps:
        add("no_steps", "blocker", "steps", "no procedure was written")

    seen_ids = set()
    for step in steps:
        sid = step.get("id") or "<no-id>"
        for field in REQUIRED_STEP_FIELDS:
            if not step.get(field):
                add("step_missing_field", "blocker", sid, f"step has no `{field}`")
        if sid in seen_ids:
            add("duplicate_step_id", "major", sid, "step id is reused")
        seen_ids.add(sid)
        for field in ("operation", "input", "output", "notes"):
            for number in NUM_RE.findall(str(step.get(field) or "")):
                if number.replace(",", "") not in allowed_norm:
                    add(
                        "value_not_in_source",
                        "blocker",
                        sid,
                        f"`{field}` contains {number!r}, which appears in no supplied "
                        "config, log or note",
                    )

    params = draft.get("parameters") or []
    if not params:
        add("no_parameters", "major", "parameters", "no parameter table was written")
    seen_param_keys = {}
    for param in params:
        name = param.get("name") or "<unnamed>"
        value = param.get("value")
        source = param.get("source")
        if value is None or value == "":
            add("param_missing_value", "blocker", name, "parameter has no value")
            continue
        text = str(value)
        if re.search(r"\d", text):
            # Numeric values must match a numeric token. A raw substring test would
            # accept "4" because it occurs inside "3e-4", which defeats the point.
            present = text.replace(",", "") in allowed_norm
        else:
            present = text in material
        if not present:
            add(
                "value_not_in_source",
                "blocker",
                name,
                f"value {text!r} does not appear in the supplied material",
            )
        if not source:
            add(
                "param_missing_source",
                "major",
                name,
                "parameter does not say which file it came from",
            )
        key = (name.lower(), text)
        if key in seen_param_keys:
            add("duplicate_parameter", "minor", name, "same name and value listed twice")
        seen_param_keys[key] = name

    repro = draft.get("reproducibility") or {}
    if not isinstance(repro, dict):
        add("reproducibility_malformed", "major", "reproducibility", "must be an object")
    else:
        for field in ("environment", "command", "versions"):
            if not repro.get(field):
                add(
                    "reproducibility_incomplete",
                    "major",
                    "reproducibility",
                    f"`{field}` is missing; a reader cannot rebuild the run",
                )

    unknown = draft.get("unknowns") or []
    if not unknown:
        add(
            "no_unknowns_reported",
            "minor",
            "unknowns",
            "no gaps were reported; a methods section with no unknowns is rare and "
            "usually means the gaps were smoothed over",
        )

    blob = json.dumps(draft, ensure_ascii=False)
    for match in PLACEHOLDER_RE.finditer(blob):
        add("placeholder_left", "major", match.group(0), "unresolved placeholder in the draft")

    return issues


def render_report(result):
    draft = result.get("draft") or {}
    lines = [
        "# Methods section report",
        "",
        f"- status: **{result['status']}** — {result['status_reason']}",
        f"- steps: {len(draft.get('steps') or [])} · parameters: "
        f"{len(draft.get('parameters') or [])} · unknowns: {len(draft.get('unknowns') or [])}",
        f"- source files: {', '.join(result.get('source_files') or []) or 'none'}",
        "",
        "## Gates",
        "",
    ]
    gates = (result.get("verification") or {}).get("gates") or {}
    if not gates:
        lines.append("No gate fired: every number comes from the supplied material, "
                     "every step has input/operation/output, and the reproduction "
                     "record is complete.")
    else:
        for gate, counts in gates.items():
            lines.append(f"- `{gate}`: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
        lines += ["", "### Issues", ""]
        for issue in (result.get("verification_issues") or [])[:80]:
            lines.append(
                f"- **{issue['severity']}** `{issue['gate']}` {issue.get('where')} — {issue['detail']}"
            )
    lines += ["", "## Procedure", ""]
    for step in draft.get("steps") or []:
        lines.append(f"1. **{step.get('id')}** {step.get('operation')}")
        lines.append(f"   - input: {step.get('input')}")
        lines.append(f"   - output: {step.get('output')}")
    lines += ["", "## Parameters", ""]
    lines.append("| name | value | source |")
    lines.append("| --- | --- | --- |")
    for param in draft.get("parameters") or []:
        lines.append(f"| {param.get('name')} | {param.get('value')} | {param.get('source')} |")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _severity_counts(issues):
    by_gate = {}
    for issue in issues:
        by_gate.setdefault(issue["gate"], {})
        by_gate[issue["gate"]][issue["severity"]] = by_gate[issue["gate"]].get(issue["severity"], 0) + 1
    return by_gate


def cmd_prepare(args):
    case = emit.resolve_case(args.case)
    path = args.input or emit.find_input_path(case)
    if not path:
        print("[prepare] no source material found", file=sys.stderr)
        return 2
    if path.lower().endswith(".pdf"):
        import extract
        import segment
        from common import PARAS_JSONL, read_jsonl

        extract.run(path, prefer=args.prefer)
        segment.run()
        material = "\n\n".join(p["text"] for p in read_jsonl(work_path(PARAS_JSONL)))
        files = [os.path.basename(path)]
    else:
        material, files = gather_material(path)
    write_text(work_path("material.txt"), material)
    write_json(work_path("source_files.json"), files)
    numbers = sorted(numbers_in(material))
    print(
        json.dumps(
            {
                "source_files": files,
                "chars": len(material),
                "numbers_available": len(numbers),
                "sample_numbers": numbers[:20],
                "next": "write work/methods.json, then run `check`",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_check(args):
    material = read_text(work_path("material.txt"))
    if not material:
        print("no material.txt; run `prepare` first", file=sys.stderr)
        return 2
    draft = read_json(args.draft, default={}) or {}
    issues = check(draft, material)
    by_gate = _severity_counts(issues)
    blockers = sum(1 for i in issues if i["severity"] == "blocker")
    majors = sum(1 for i in issues if i["severity"] == "major")
    payload = {
        "passed": blockers == 0 and majors == 0,
        "blockers": blockers,
        "majors": majors,
        "issue_count": len(issues),
        "gates": by_gate,
        "issues": issues,
        "steps": len(draft.get("steps") or []),
        "parameters": len(draft.get("parameters") or []),
    }
    write_json(work_path("methods_validation.json"), payload)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2)[:4000])
    else:
        print(f"[check] passed={payload['passed']} steps={payload['steps']} "
              f"params={payload['parameters']} blockers={blockers} majors={majors}")
        for issue in issues[:12]:
            print(f"  {issue['severity']:7s} {str(issue.get('where')):14s} {issue['gate']:26s} {issue['detail'][:60]}")
    return 0 if payload["passed"] else 1


def cmd_emit(args):
    case = emit.resolve_case(args.case)
    material = read_text(work_path("material.txt"))
    files = read_json(work_path("source_files.json"), default=[]) or []
    draft = read_json(args.draft, default={}) or {}
    validation = read_json(work_path("methods_validation.json"), default={}) or {}
    if not validation:
        issues = check(draft, material)
        by_gate = _severity_counts(issues)
        validation = {
            "passed": not any(i["severity"] in ("blocker", "major") for i in issues),
            "blockers": sum(1 for i in issues if i["severity"] == "blocker"),
            "majors": sum(1 for i in issues if i["severity"] == "major"),
            "issues": issues, "gates": by_gate, "issue_count": len(issues),
        }
    issues = validation.get("issues") or []
    passed = bool(validation.get("passed"))
    status, reason = emit.status_from_gates(passed, 1.0 if draft else 0.0, bool(draft))

    payload = {
        "draft": draft,
        "source_files": files,
        "available_numbers": sorted(numbers_in(material))[:200],
        "uncertainty": [
            {"where": i.get("where"), "what": i["detail"], "gate": i["gate"]}
            for i in issues
            if i["severity"] in ("blocker", "major")
        ],
        "verification": {
            "passed": passed,
            "issue_count": validation.get("issue_count", len(issues)),
            "gates": validation.get("gates") or {},
            "steps": len(draft.get("steps") or []),
            "parameters": len(draft.get("parameters") or []),
        },
        "verification_issues": issues,
        "change_log": [
            {"step": "gather", "files": len(files), "chars": len(material)},
            {"step": "draft", "steps": len(draft.get("steps") or [])},
            {"step": "check", "issues": len(issues)},
        ],
        "deliverables": {"methods_json": "methods.json", "report_markdown": "report.md"},
    }
    result = emit.build(case, payload, SCHEMA, status, reason)
    emit.write_outputs(
        args.out_dir, result,
        markdown=render_report(result),
        passthrough={"methods.json": draft},
    )
    print(f"[emit] status={status} steps={len(draft.get('steps') or [])} -> {args.out_dir}/result.json")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Draft a methods section against real config.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("prepare")
    p.add_argument("--input", default=None, help="directory or file with config/log/notes")
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--prefer", default=None)
    p.set_defaults(func=cmd_prepare)

    c = sub.add_parser("check")
    c.add_argument("--draft", default=work_path("methods.json"))
    c.add_argument("--json", action="store_true")
    c.set_defaults(func=cmd_check)

    e = sub.add_parser("emit")
    e.add_argument("--draft", default=work_path("methods.json"))
    e.add_argument("--case", default="/input/case.json")
    e.add_argument("--out-dir", default=os.environ.get("OUTPUT_DIR", "/app/output"))
    e.set_defaults(func=cmd_emit)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
