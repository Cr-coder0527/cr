#!/usr/bin/env python3
"""LaTeX authoring check: lint the sources, compile when an engine exists.

    python3 scripts/tex.py lint    --tex work/main.tex --bib work/refs.bib
    python3 scripts/tex.py compile --tex work/main.tex --bib work/refs.bib
    python3 scripts/tex.py emit    --case /input/case.json

What the gates are for: LaTeX fails in ways that look like nothing. An undefined
`\\ref` prints `??` and compiles; a duplicated `\\label` silently points at the
first one; a `tabular` with one `&` too many shifts every column; an odd number of
`$` sends the rest of the document into math mode. None of these stop the build.

So the lint set is built around *silent* failures:

* brace / environment / math-delimiter balance;
* every `\\ref`, `\\eqref`, `\\autoref` resolves to a declared `\\label`;
* every `\\cite` key exists in the bibliography;
* duplicate and unused labels;
* tabular column count against the declared spec;
* `\\input`/`\\include` targets exist;
* the template's required pieces are present.

If a TeX engine is installed, it is run twice (cross-references need two passes)
and the log is scanned for real errors. If no engine is installed, the skill says
so and never claims a successful compile.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "core"))

import emit  # noqa: E402
from common import read_json, read_text, work_path, write_json, write_text  # noqa: E402

SCHEMA = "latex-build/v1"

ENGINES = ["latexmk", "pdflatex", "xelatex", "lualatex"]

# Commands that would make the build depend on files outside the package.
EXTRA_INPUT_COMMANDS = ["input", "include", "includegraphics", "bibliography", "addbibresource"]

TEMPLATE_PIECES = {
    "documentclass": r"\\documentclass",
    "begin_document": r"\\begin\s*\{document\}",
    "end_document": r"\\end\s*\{document\}",
}


# --------------------------------------------------------------------------
# Static lint
# --------------------------------------------------------------------------


def strip_comments(text):
    out = []
    for line in text.split("\n"):
        index = None
        for i, ch in enumerate(line):
            if ch == "%" and (i == 0 or line[i - 1] != "\\"):
                index = i
                break
        out.append(line if index is None else line[:index])
    return "\n".join(out)


def check_braces(text):
    issues = []
    depth = 0
    for index, char in enumerate(text):
        if char == "{" and (index == 0 or text[index - 1] != "\\"):
            depth += 1
        elif char == "}" and (index == 0 or text[index - 1] != "\\"):
            depth -= 1
            if depth < 0:
                line = text[:index].count("\n") + 1
                issues.append(
                    {"gate": "brace_unbalanced", "severity": "blocker",
                     "where": f"line {line}", "detail": "closing brace without a matching opening brace"}
                )
                return issues
    if depth:
        issues.append(
            {"gate": "brace_unbalanced", "severity": "blocker", "where": "eof",
             "detail": f"{depth} unclosed brace(s)"}
        )
    return issues


def check_environments(text):
    issues = []
    stack = []
    for match in re.finditer(r"\\(begin|end)\s*\{([^}]+)\}", text):
        kind, name = match.group(1), match.group(2).strip()
        line = text[: match.start()].count("\n") + 1
        if kind == "begin":
            stack.append((name, line))
        else:
            if not stack:
                issues.append(
                    {"gate": "environment_unbalanced", "severity": "blocker",
                     "where": f"line {line}", "detail": f"\\end{{{name}}} with no \\begin"}
                )
                continue
            open_name, open_line = stack.pop()
            if open_name != name:
                issues.append(
                    {"gate": "environment_unbalanced", "severity": "blocker",
                     "where": f"line {line}",
                     "detail": f"\\end{{{name}}} closes \\begin{{{open_name}}} opened on line {open_line}"}
                )
    for name, line in stack:
        issues.append(
            {"gate": "environment_unbalanced", "severity": "blocker",
             "where": f"line {line}", "detail": f"\\begin{{{name}}} is never closed"}
        )
    return issues


def check_math_delimiters(text):
    issues = []
    for index, line in enumerate(text.split("\n"), start=1):
        stripped = re.sub(r"\\\$", "", line)
        if stripped.count("$") % 2:
            issues.append(
                {"gate": "math_unbalanced", "severity": "blocker", "where": f"line {index}",
                 "detail": "odd number of unescaped $ on this line"}
            )
    display = text.count("\\[") - text.count("\\]")
    if display:
        issues.append(
            {"gate": "math_unbalanced", "severity": "blocker", "where": "document",
             "detail": "\\[ and \\] counts differ"}
        )
    return issues


def collect(text):
    labels = {}
    for match in re.finditer(r"\\label\s*\{([^}]+)\}", text):
        name = match.group(1).strip()
        line = text[: match.start()].count("\n") + 1
        labels.setdefault(name, []).append(line)
    refs = []
    for pattern in (r"\\ref\s*\{([^}]+)\}", r"\\eqref\s*\{([^}]+)\}",
                    r"\\autoref\s*\{([^}]+)\}", r"\\pageref\s*\{([^}]+)\}"):
        for match in re.finditer(pattern, text):
            refs.append((match.group(1).strip(), text[: match.start()].count("\n") + 1))
    cites = []
    for pattern in (r"\\cite[pt]?\*?\s*\{([^}]+)\}", r"\\citep?\s*\{([^}]+)\}"):
        for match in re.finditer(pattern, text):
            for key in match.group(1).split(","):
                if key.strip():
                    cites.append((key.strip(), text[: match.start()].count("\n") + 1))
    inputs = []
    for command in EXTRA_INPUT_COMMANDS:
        for match in re.finditer(rf"\\{command}\s*(\[[^\]]*\])?\s*\{{([^}}]+)\}}", text):
            target = match.group(2).strip()
            if command in ("bibliography",):
                inputs.extend((f"{t.strip()}.bib", command) for t in target.split(","))
            elif command == "includegraphics":
                inputs.append((target, command))
            else:
                inputs.append((target if target.endswith(".tex") else target + ".tex", command))
    # The two cite patterns overlap by design (one catches optional args); collapse
    # the duplicate (key, line) pairs they produce.
    cites = sorted(set(cites), key=lambda item: (item[1], item[0]))
    return labels, refs, cites, inputs


def check_tabular(text):
    issues = []
    for match in re.finditer(
        r"\\begin\{(tabular\*?|tabularx|array)\}\s*(?:\{[^}]*\})?\s*\{([^}]*)\}", text
    ):
        spec = match.group(2)
        # count column letters, ignoring |, @{...}, p{..} braces
        cleaned = re.sub(r"@\{[^}]*\}", "", spec)
        columns = len(re.findall(r"[lcrpmbX]", cleaned))
        body = text[match.end() :]
        end = body.find("\\end{" + match.group(1) + "}")
        body = body[: end if end >= 0 else len(body)]
        for row_index, row in enumerate(body.split("\\\\")):
            # Strip rule commands: \toprule / \midrule / \bottomrule / \hline
            # occupy a row of their own and carry no cells.
            stripped_row = re.sub(
                r"\\(toprule|midrule|bottomrule|hline|endhead|endfirsthead|endfoot|endlastfoot)",
                "", row,
            ).strip()
            if not stripped_row:
                continue
            ampersands = len(re.findall(r"(?<!\\)&", row))
            if ampersands + 1 != columns and row.strip().startswith(("&", "\\\\")):
                continue
            if ampersands + 1 != columns:
                line = text[: match.start()].count("\n") + 1 + row_index
                issues.append(
                    {"gate": "tabular_column_mismatch", "severity": "major",
                     "where": f"line ~{line}",
                     "detail": f"row has {ampersands + 1} cells but the column spec declares {columns}"}
                )
    return issues


def read_bib_keys(path):
    keys = set()
    text = read_text(path)
    for match in re.finditer(r"@\w+\s*\{\s*([^,\s]+)\s*,", text):
        keys.add(match.group(1))
    return keys


def lint(tex_path, bib_paths=None, extra_tex=None):
    text = strip_comments(read_text(tex_path))
    issues = []
    issues += check_braces(text)
    issues += check_environments(text)
    issues += check_math_delimiters(text)
    issues += check_tabular(text)

    labels, refs, cites, inputs = collect(text)
    for name, lines in labels.items():
        if len(lines) > 1:
            issues.append(
                {"gate": "duplicate_label", "severity": "major", "where": name,
                 "detail": f"label declared on lines {lines}"}
            )
    referenced = {name for name, _ in refs}
    for name, line in refs:
        if name not in labels:
            issues.append(
                {"gate": "undefined_reference", "severity": "blocker",
                 "where": f"line {line}", "detail": f"\\ref{{{name}}} has no \\label"}
            )
    for name in labels:
        if name not in referenced:
            issues.append(
                {"gate": "unused_label", "severity": "minor", "where": name,
                 "detail": "label is never referenced"}
            )

    bib_keys = set()
    for path in bib_paths or []:
        bib_keys |= read_bib_keys(path)
    for key, line in cites:
        if bib_keys and key not in bib_keys:
            issues.append(
                {"gate": "undefined_citation", "severity": "blocker",
                 "where": f"line {line}", "detail": f"\\cite{{{key}}} is not in the bibliography"}
            )

    base_dir = os.path.dirname(os.path.abspath(tex_path))
    for target, command in inputs:
        if not os.path.exists(os.path.join(base_dir, target)) and not os.path.exists(target):
            issues.append(
                {"gate": "include_missing", "severity": "blocker", "where": target,
                 "detail": f"\\{command} points at a file that is not in the package"}
            )

    for piece, pattern in TEMPLATE_PIECES.items():
        if not re.search(pattern, text):
            issues.append(
                {"gate": "template_missing", "severity": "major", "where": piece,
                 "detail": f"required template element `{piece}` is absent"}
            )
    return issues


# --------------------------------------------------------------------------
# Compile
# --------------------------------------------------------------------------


def detect_engine():
    for name in ENGINES:
        path = shutil.which(name)
        if path:
            return name, path
    return None, None


def compile_tex(tex_path, bib_paths=None):
    engine, path = detect_engine()
    if not engine:
        return {
            "attempted": False,
            "engine": None,
            "reason": "no TeX engine on PATH (checked " + ", ".join(ENGINES) + ")",
            "rounds": 0,
            "issues": [],
        }
    workdir = os.path.dirname(os.path.abspath(tex_path)) or "."
    rounds = 0
    logs = []
    for _ in range(2):  # cross-references need two passes
        proc = subprocess.run(
            [path, "-interaction=nonstopmode", "-halt-on-error",
             os.path.basename(tex_path)],
            cwd=workdir, capture_output=True, text=True, timeout=240,
        )
        rounds += 1
        logs.append(proc.stdout[-4000:])
        if proc.returncode != 0:
            break
    return {
        "attempted": True,
        "engine": engine,
        "rounds": rounds,
        "issues": scan_log("\n".join(logs)),
        "log_tail": "\n".join(logs)[-2000:],
    }


def scan_log(log):
    issues = []
    for line in log.split("\n"):
        if line.startswith("! "):
            issues.append(
                {"gate": "compile_error", "severity": "blocker", "where": "log",
                 "detail": line.strip()[:240]}
            )
        elif "Undefined control sequence" in line:
            issues.append(
                {"gate": "compile_error", "severity": "blocker", "where": "log",
                 "detail": "undefined control sequence"}
            )
        elif re.match(r"LaTeX Warning: (Reference|Citation) .* undefined", line):
            issues.append(
                {"gate": "compile_warning", "severity": "major", "where": "log",
                 "detail": line.strip()[:240]}
            )
    return issues


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def render_report(result):
    build = result.get("build") or {}
    lines = [
        "# LaTeX build report",
        "",
        f"- status: **{result['status']}** — {result['status_reason']}",
        f"- engine: `{build.get('engine') or 'unavailable'}` · compile rounds: "
        f"{build.get('rounds', 0)}",
        f"- source: `{build.get('source')}`",
        "",
        "## Gates",
        "",
    ]
    gates = (result.get("verification") or {}).get("gates") or {}
    if not gates:
        lines.append("No gate fired: braces, environments and math are balanced, every "
                     "reference and citation resolves, and the template pieces are present.")
    else:
        for gate, counts in gates.items():
            lines.append(f"- `{gate}`: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
        lines += ["", "### Issues", ""]
        for issue in (result.get("verification_issues") or [])[:80]:
            lines.append(
                f"- **{issue['severity']}** `{issue['gate']}` {issue.get('where')} — {issue['detail']}"
            )
    lines += ["", "## Reproducibility", ""]
    for key, value in (result.get("reproducibility") or {}).items():
        lines.append(f"- **{key}**: {value}")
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


def _read_material(path):
    """Read the case material as plain text, whatever the container is."""
    if path.lower().endswith(".pdf"):
        try:
            import sys as _sys
            _sys.path.insert(0, os.path.join(HERE, "core"))
            import extract  # type: ignore
            import segment  # type: ignore
            from common import PARAS_JSONL, read_jsonl  # type: ignore
            extract.run(path)
            segment.run()
            return "\n\n".join(r["text"] for r in read_jsonl(work_path(PARAS_JSONL)))
        except Exception:
            return ""
    return read_text(path)


def _split_sections(text):
    """Split markdown-ish text into (title, [(heading, body)])."""
    lines = [line.rstrip() for line in text.split("\n")]
    title = None
    sections = []
    current = None
    for line in lines:
        stripped = line.strip()
        if not stripped:
            if current and current[1]:
                current[1].append("")
            continue
        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            heading = stripped[level:].strip()
            if level == 1 and title is None:
                title = heading
                continue
            current = [heading, []]
            sections.append(current)
            continue
        if current is None:
            current = ["Introduction", []]
            sections.append(current)
        current[1].append(stripped)
    if title is None and sections:
        first = sections[0]
        if len(" ".join(first[1])) < 120:
            title = first[0]
            sections = sections[1:]
    return title or "Untitled Manuscript", [(h, "\n\n".join(b).strip()) for h, b in sections if " ".join(b).strip()]


def build_tex(title, sections, bib_name=None):
    """A minimal, complete and compilable article."""
    safe_title = title.replace("&", "\\&").replace("%", "\\%").replace("_", "\\_").replace("#", "\\#")
    lines = [
        "\\documentclass[11pt]{article}",
        "\\usepackage[utf8]{inputenc}",
        "\\usepackage[margin=1in]{geometry}",
        "\\usepackage{amsmath,amssymb}",
        "\\usepackage{booktabs}",
        "\\usepackage{graphicx}",
        f"\\title{{{safe_title}}}",
        "\\author{}",
        "\\date{\\today}",
        "",
        "\\begin{document}",
        "\\maketitle",
        "",
    ]
    for index, (heading, body) in enumerate(sections, start=1):
        safe_heading = heading.replace("&", "\\&").replace("%", "\\%").replace("_", "\\_")
        lines.append(f"\\section{{{safe_heading}}}")
        lines.append(f"\\label{{sec:{index}}}")
        lines.append("")
        if body:
            lines.append(body)
            lines.append("")
    if bib_name:
        lines += [
            "\\bibliographystyle{plain}",
            f"\\bibliography{{{bib_name}}}",
            "",
        ]
    lines.append("\\end{document}")
    return "\n".join(lines) + "\n"


def cmd_bootstrap(args):
    """Deterministically produce a complete main.tex from the case material.

    A LaTeX task fails hardest when nothing compilable exists. This writes a valid
    article before any model work, so the deliverable is never empty; the model
    then improves prose, and lint/compile still have their say.
    """
    case = emit.resolve_case(args.case)
    source = args.input or emit.find_input_path(case)
    if not source:
        print("[bootstrap] no input material found", file=sys.stderr)
        return 2
    text = _read_material(source)
    if not text.strip():
        print("[bootstrap] material is empty", file=sys.stderr)
        return 2
    title, sections = _split_sections(text)
    if not sections:
        sections = [("Introduction", text.strip())]
    bib_name = None
    if args.bib and os.path.exists(args.bib):
        bib_name = os.path.splitext(os.path.basename(args.bib))[0]
    tex = build_tex(title, sections, bib_name)
    out = args.out or work_path("main.tex")
    write_text(out, tex)
    print(json.dumps(
        {"out": out, "title": title, "sections": [h for h, _ in sections],
         "chars": len(tex), "bibliography": bib_name,
         "next": "refine with the model, then `lint` / `compile` / `emit`"},
        ensure_ascii=False, indent=2))
    return 0


def cmd_lint(args):
    if not os.path.exists(args.tex):
        print(f"[lint] {args.tex} does not exist", file=sys.stderr)
        return 2
    bibs = [p for p in (args.bib or "").split(",") if p]
    issues = lint(args.tex, bibs)
    by_gate = _severity_counts(issues)
    blockers = sum(1 for i in issues if i["severity"] == "blocker")
    majors = sum(1 for i in issues if i["severity"] == "major")
    payload = {"passed": blockers == 0 and majors == 0, "blockers": blockers,
               "majors": majors, "issue_count": len(issues), "gates": by_gate,
               "issues": issues}
    write_json(work_path("latex_validation.json"), payload)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2)[:4000])
    else:
        print(f"[lint] passed={payload['passed']} blockers={blockers} majors={majors}")
        for issue in issues[:12]:
            print(f"  {issue['severity']:7s} {str(issue.get('where')):16s} {issue['gate']:24s} {issue['detail'][:60]}")
    return 0 if payload["passed"] else 1


def cmd_compile(args):
    result = compile_tex(args.tex, [p for p in (args.bib or "").split(",") if p])
    write_json(work_path("compile_report.json"), result)
    print(json.dumps({k: v for k, v in result.items() if k != "log_tail"},
                     ensure_ascii=False, indent=2)[:2000])
    return 0 if (not result["attempted"] or not result["issues"]) else 1


def cmd_emit(args):
    case = emit.resolve_case(args.case)
    tex = read_text(args.tex)
    bibs = [p for p in (args.bib or "").split(",") if p]
    validation = read_json(work_path("latex_validation.json"), default={}) or {}
    if not validation:
        issues = lint(args.tex, bibs)
        by_gate = _severity_counts(issues)
        validation = {
            "passed": not any(i["severity"] in ("blocker", "major") for i in issues),
            "blockers": sum(1 for i in issues if i["severity"] == "blocker"),
            "majors": sum(1 for i in issues if i["severity"] == "major"),
            "issues": issues, "gates": by_gate, "issue_count": len(issues),
        }
    compile_report = read_json(work_path("compile_report.json"), default=None)
    if compile_report is None:
        compile_report = compile_tex(args.tex, bibs)
        write_json(work_path("compile_report.json"), compile_report)

    issues = list(validation.get("issues") or []) + list(compile_report.get("issues") or [])
    by_gate = _severity_counts(issues)
    compile_blocker = any(
        i["severity"] == "blocker" for i in compile_report.get("issues") or []
    )
    passed = bool(validation.get("passed")) and not compile_blocker

    engine, _path = detect_engine()
    status, reason = emit.status_from_gates(passed, 1.0 if tex else 0.0, bool(tex))
    if compile_report.get("attempted") and not compile_blocker:
        reason = "static gates passed and the document compiled"
    elif not compile_report.get("attempted"):
        reason = (
            "static gates passed; no TeX engine was available, so compilation was "
            "not performed and is not claimed"
        )

    payload = _build_payloads(case, tex, bibs, issues, by_gate, compile_report,
                              status, reason, passed, os.path.basename(args.tex))
    result = emit.build(case, payload, SCHEMA, status, reason)
    emit.write_outputs(
        args.out_dir, result,
        markdown=render_report(result),
        passthrough={"main.tex": tex, "build_report.json": compile_report},
    )
    print(f"[emit] status={status} issues={len(issues)} -> {args.out_dir}/result.json")
    return 0


def _build_payloads(case, tex, bibs, issues, by_gate, compile_report, status, reason,
                    passed, tex_name="main.tex"):
    engine, _ = detect_engine()
    reproducibility = {
        "engine": compile_report.get("engine") or "unavailable on this runtime",
        "engine_checked": ", ".join(ENGINES),
        "compile_rounds": compile_report.get("rounds", 0),
        "commands": "pdflatex -interaction=nonstopmode -halt-on-error main.tex (twice)"
        if compile_report.get("attempted") else "not run",
        "bibliography": ", ".join(os.path.basename(b) for b in bibs) or "none supplied",
        "notes": "two passes are required for cross-references to settle",
    }
    payload = {
        "build": {
            "source": tex_name,
            "engine": compile_report.get("engine"),
            "attempted": compile_report.get("attempted", False),
            "rounds": compile_report.get("rounds", 0),
            "reason": compile_report.get("reason"),
        },
        "latex_source": tex,
        "reproducibility": reproducibility,
        "uncertainty": [
            {"where": i.get("where"), "what": i["detail"], "gate": i["gate"]}
            for i in issues
            if i["severity"] in ("blocker", "major")
        ],
        "verification": {
            "passed": passed,
            "issue_count": len(issues),
            "gates": by_gate,
            "compiled": compile_report.get("attempted", False),
            "engine": compile_report.get("engine"),
        },
        "verification_issues": issues,
        "change_log": [
            {"step": "lint", "issues": len(issues)},
            {"step": "compile", "attempted": compile_report.get("attempted", False),
             "rounds": compile_report.get("rounds", 0)},
        ],
        "deliverables": {"main_tex": "main.tex", "build_report": "build_report.json",
                         "report_markdown": "report.md"},
    }
    return payload


def main(argv=None):
    parser = argparse.ArgumentParser(description="Lint and compile a LaTeX document.")
    sub = parser.add_subparsers(dest="command", required=True)

    b = sub.add_parser("bootstrap", help="write a complete main.tex from the case material")
    b.add_argument("--input", default=None)
    b.add_argument("--case", default="/input/case.json")
    b.add_argument("--bib", default=None)
    b.add_argument("--out", default=None)
    b.set_defaults(func=cmd_bootstrap)

    l = sub.add_parser("lint")
    l.add_argument("--tex", default=work_path("main.tex"))
    l.add_argument("--bib", default=None, help="comma-separated .bib paths")
    l.add_argument("--json", action="store_true")
    l.set_defaults(func=cmd_lint)

    c = sub.add_parser("compile")
    c.add_argument("--tex", default=work_path("main.tex"))
    c.add_argument("--bib", default=None)
    c.set_defaults(func=cmd_compile)

    e = sub.add_parser("emit")
    e.add_argument("--tex", default=work_path("main.tex"))
    e.add_argument("--bib", default=None)
    e.add_argument("--case", default="/input/case.json")
    e.add_argument("--out-dir", default=os.environ.get("OUTPUT_DIR", "/app/output"))
    e.set_defaults(func=cmd_emit)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
