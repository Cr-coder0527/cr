#!/usr/bin/env python3
"""Reference and citation management: make the bibliography agree with the body.

    python3 scripts/refs.py prepare --input /input/manuscript.txt
    python3 scripts/refs.py check   --library work/library.json
    python3 scripts/refs.py emit    --case /input/case.json

The failure this skill prevents is the two-sided drift every long manuscript
suffers: a `[27]` in the body with no entry 27, an entry 12 nobody cites, the same
paper listed twice under its preprint and its proceedings title, and numbering
that skips after a deletion.

The check is bidirectional and mechanical:

    every in-text marker resolves to an entry,
    every entry is cited at least once,
    numbering is continuous,
    duplicate entries are detected by identifier, DOI and normalised title+year,
    and the generated BibTeX parses.

Sources here are real: the entries are extracted from the manuscript's own
reference list, so the check runs against the document, not against a model's
memory of what the citations probably are.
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
    HEDGE_EN,  # noqa: F401  (kept for symmetry with the other writing skills)
    read_json,
    read_text,
    work_path,
    write_json,
    write_text,
)

SCHEMA = "citation-library/v1"

ENTRY_TYPES = {"article", "inproceedings", "book", "phdthesis", "techreport",
               "misc", "preprint", "incollection"}
REQUIRED_METADATA = ("title", "authors", "year")
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")
YEAR_RE = re.compile(r"(?:19|20)\d{2}")
BRACKET_NUM_RE = re.compile(r"\[\s*(\d+)\s*\]")


# --------------------------------------------------------------------------
# Manuscript side
# --------------------------------------------------------------------------


def split_manuscript(text):
    """Separate body text from the reference list, if the document has one."""
    marker = re.search(
        r"(?im)^\s*(?:\d+\.?\s*)?(references|bibliography|参考文献)\s*$", text
    )
    if not marker:
        return text, ""
    return text[: marker.start()], text[marker.end() :]


def markers_in(text):
    """Every in-text citation marker with its offset."""
    found = []
    for match in CITE_BRACKET_RE.finditer(text):
        raw = match.group(0)
        nums = BRACKET_NUM_RE.findall(raw)
        found.append(
            {
                "raw": raw,
                "kind": "numeric",
                "numbers": [int(n) for n in nums],
                "offset": match.start(),
            }
        )
    for match in CITE_AUTHOR_YEAR_RE.finditer(text):
        found.append(
            {"raw": match.group(0), "kind": "author-year", "numbers": [], "offset": match.start()}
        )
    found.sort(key=lambda item: item["offset"])
    return found


def parse_reference_block(block):
    """Best-effort split of a reference list into numbered entries."""
    entries = []
    current = None
    for line in block.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        numbered = re.match(r"^\[(\d+)\]\s*(.+)$", stripped) or re.match(
            r"^(\d+)\.\s+(.+)$", stripped
        )
        if numbered:
            if current:
                entries.append(current)
            current = {"number": int(numbered.group(1)), "text": numbered.group(2)}
        elif current:
            current["text"] += " " + stripped
        else:
            current = {"number": len(entries) + 1, "text": stripped}
    if current:
        entries.append(current)
    return entries


# --------------------------------------------------------------------------
# Gates
# --------------------------------------------------------------------------


def _norm_title(title):
    return re.sub(r"[\s\W_]+", "", (title or "").lower())


def check(body, library, ref_block=""):
    issues = []

    def add(gate, severity, where, detail):
        issues.append({"gate": gate, "severity": severity, "where": where, "detail": detail})

    references = library.get("references") or []
    citations = library.get("citations") or []
    by_key = {}
    for ref in references:
        key = ref.get("key")
        if not key:
            add("reference_missing_key", "blocker", ref.get("title") or "<no-key>",
                "reference has no citation key")
            continue
        if key in by_key:
            add("duplicate_key", "blocker", key, "citation key is used twice")
        by_key[key] = ref

    # 1. in-text markers must resolve
    present = markers_in(body)
    covered_numbers = set()
    for citation in citations:
        key = citation.get("key")
        if key and key not in by_key:
            add(
                "citation_dangling",
                "blocker",
                citation.get("marker") or key,
                f"citation points at key `{key}` which is not in the library",
            )
        marker = citation.get("marker") or ""
        if marker and marker.replace(" ", "") not in body.replace(" ", ""):
            add(
                "marker_not_in_text",
                "blocker",
                marker,
                "citation marker does not appear in the manuscript body",
            )
        for number in citation.get("numbers") or []:
            covered_numbers.add(int(number))

    numeric_markers = {n for marker in present if marker["kind"] == "numeric"
                       for n in marker["numbers"]}
    for number in sorted(numeric_markers - covered_numbers):
        add(
            "citation_unresolved",
            "blocker",
            f"[{number}]",
            f"marker [{number}] appears in the manuscript but is mapped to no reference",
        )

    # 2. numbering continuity
    if numeric_markers:
        expected = set(range(1, max(numeric_markers) + 1))
        gaps = sorted(expected - numeric_markers)
        if gaps:
            add(
                "numbering_gap",
                "major",
                "body",
                f"numeric citation numbering skips {gaps[:10]}",
            )

    # 3. every entry cited
    cited_keys = {c.get("key") for c in citations if c.get("key")}
    for key, ref in by_key.items():
        if key not in cited_keys:
            add(
                "orphan_reference",
                "major",
                key,
                "entry is never cited in the body; drop it or cite it",
            )

    # 4. duplicates
    seen_doi = {}
    seen_title = {}
    for key, ref in by_key.items():
        doi = (ref.get("doi") or "").strip().lower()
        if doi:
            if doi in seen_doi:
                add("duplicate_reference", "major", key,
                    f"same DOI as `{seen_doi[doi]}`")
            seen_doi[doi] = key
        title_key = (_norm_title(ref.get("title")), str(ref.get("year") or ""))
        if title_key[0]:
            if title_key in seen_title:
                add("duplicate_reference", "major", key,
                    f"same normalised title+year as `{seen_title[title_key]}` "
                    "(preprint vs proceedings are common here)")
            seen_title[title_key] = key

    # 5. metadata
    for key, ref in by_key.items():
        for field in REQUIRED_METADATA:
            if ref.get(field):
                continue
            if field == "authors" and ref.get("authors_unknown"):
                add(
                    "metadata_incomplete",
                    "minor",
                    key,
                    "authors could not be parsed; entry is marked `authors_unknown`",
                )
                continue
            add("missing_metadata", "major", key, f"`{field}` is empty")
        entry_type = ref.get("type")
        if entry_type and entry_type not in ENTRY_TYPES:
            add("type_out_of_vocab", "major", key,
                f"entry type `{entry_type}` not in {sorted(ENTRY_TYPES)}")
        doi = (ref.get("doi") or "").strip()
        if doi and not DOI_RE.match(doi):
            add("doi_format", "minor", key, f"DOI `{doi}` does not look like 10.xxxx/…")

    # 6. the reference block, if the manuscript carries one
    if ref_block.strip():
        parsed = parse_reference_block(ref_block)
        listed_numbers = {entry["number"] for entry in parsed}
        for number in sorted(numeric_markers - listed_numbers):
            add(
                "reference_list_missing",
                "blocker",
                f"[{number}]",
                "cited in the body but absent from the document's reference list",
            )
        for number in sorted(listed_numbers - numeric_markers):
            add(
                "reference_list_orphan",
                "major",
                f"[{number}]",
                "listed in the reference list but never cited in the body",
            )

    return issues


# --------------------------------------------------------------------------
# BibTeX
# --------------------------------------------------------------------------


def _bib_escape(text):
    return (text or "").replace("{", "(").replace("}", ")").replace("\\", "/")


def to_bibtex(ref):
    key = ref.get("key") or "unknown"
    entry_type = ref.get("type") or "misc"
    fields = {
        "title": ref.get("title"),
        "author": " and ".join(ref.get("authors") or []) or None,
        "year": ref.get("year"),
        "journal": ref.get("venue") if entry_type == "article" else None,
        "booktitle": ref.get("venue") if entry_type in ("inproceedings", "incollection") else None,
        "publisher": ref.get("publisher"),
        "doi": ref.get("doi"),
        "url": ref.get("url"),
        "pages": ref.get("pages"),
    }
    lines = [f"@{entry_type}{{{key},"]
    for name, value in fields.items():
        if value:
            lines.append(f"  {name} = {{{_bib_escape(str(value))}}},")
    if lines[-1].endswith(","):
        lines[-1] = lines[-1][:-1]
    lines.append("}")
    return "\n".join(lines)


def validate_bibtex(text):
    """Structural check: balanced braces and an @type{key, ...} per entry."""
    issues = []
    depth = 0
    for index, char in enumerate(text):
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth < 0:
                issues.append(
                    {"gate": "bibtex_unbalanced", "severity": "blocker",
                     "where": f"offset {index}", "detail": "closing brace without an opening one"}
                )
                break
    if depth > 0:
        issues.append(
            {"gate": "bibtex_unbalanced", "severity": "blocker", "where": "eof",
             "detail": f"{depth} unclosed brace(s)"}
        )
    for match in re.finditer(r"@(\w+)\{([^,]+),", text):
        if match.group(1).lower() not in ENTRY_TYPES:
            issues.append(
                {"gate": "bibtex_unknown_type", "severity": "minor",
                 "where": match.group(2), "detail": f"unknown entry type @{match.group(1)}"}
            )
    return issues


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def render_report(result):
    library = result.get("library") or {}
    refs = library.get("references") or []
    cites = library.get("citations") or []
    lines = [
        "# Citation management report",
        "",
        f"- status: **{result['status']}** — {result['status_reason']}",
        f"- references: {len(refs)} · in-text citations mapped: {len(cites)}",
        "",
        "## Gates",
        "",
    ]
    gates = (result.get("verification") or {}).get("gates") or {}
    if not gates:
        lines.append("No gate fired: every marker resolves, every entry is cited, "
                     "numbering is continuous, no duplicates, BibTeX parses.")
    else:
        for gate, counts in gates.items():
            lines.append(f"- `{gate}`: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
        lines += ["", "### Issues", ""]
        for issue in (result.get("verification_issues") or [])[:80]:
            lines.append(
                f"- **{issue['severity']}** `{issue['gate']}` {issue.get('where')} — {issue['detail']}"
            )
    lines += ["", "## Library", ""]
    for ref in refs:
        year = ref.get("year")
        title = ref.get("title")
        lines.append(f"- `{ref.get('key')}` ({year}) {title}")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def cmd_prepare(args):
    case = emit.resolve_case(args.case)
    path = args.input or emit.find_input_path(case)
    if not path:
        print("[prepare] no manuscript found", file=sys.stderr)
        return 2
    if path.lower().endswith(".pdf"):
        import extract
        import segment
        from common import PARAS_JSONL, read_jsonl

        extract.run(path, prefer=args.prefer)
        segment.run()
        text = "\n\n".join(p["text"] for p in read_jsonl(work_path(PARAS_JSONL)))
    else:
        text = read_text(path)
    body, ref_block = split_manuscript(text)
    write_text(work_path("body.txt"), body)
    write_text(work_path("references_block.txt"), ref_block)
    entries = parse_reference_block(ref_block) if ref_block.strip() else []
    print(
        json.dumps(
            {
                "chars": len(text),
                "body_chars": len(body),
                "has_reference_block": bool(ref_block.strip()),
                "parsed_reference_entries": len(entries),
                "in_text_markers": len(markers_in(body)),
                "entry_types": sorted(ENTRY_TYPES),
                "next": "write work/library.json, then run `check`",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _load_library(path):
    payload = read_json(path, default={}) or {}
    if isinstance(payload, list):
        return {"references": payload, "citations": []}
    return payload


def _first_year(text):
    match = YEAR_RE.search(text or "")
    return int(match.group(0)) if match else None


def _split_author_title(text):
    """Best-effort split of one reference line into authors and the rest."""
    text = text.strip().rstrip(".")
    # "A. Vaswani, N. Shazeer and others. Title. Venue, 2017."
    match = re.match(r"^((?:[^.]*\.\s*){1,4}?)(?=[A-Z][a-z])", text)
    if match and len(match.group(1)) < 200:
        authors_part = match.group(1).strip().rstrip(".")
        rest = text[len(match.group(1)):].strip()
        if rest:
            return authors_part, rest
    return "", text


def cmd_bootstrap(args):
    """Build the library deterministically from the manuscript's own reference list.

    The deliverable for this task is the reconciled library and its BibTeX. If the
    model produces nothing, there should still be a complete, self-consistent
    library rather than an empty one. Authors are recorded as unknown when they
    cannot be split safely — marked, not invented.
    """
    body = read_text(work_path("body.txt"))
    ref_block = read_text(work_path("references_block.txt"))
    if not body:
        print("no body.txt; run `prepare` first", file=sys.stderr)
        return 2

    entries = parse_reference_block(ref_block) if ref_block.strip() else []
    references = []
    number_to_key = {}
    for entry in entries:
        number = entry["number"]
        text = entry["text"]
        key = f"ref{number}"
        number_to_key[number] = key
        authors_part, rest = _split_author_title(text)
        authors = []
        if authors_part:
            authors = [
                part.strip()
                for part in re.split(r",\s*(?:and\s+)?|\s+and\s+", authors_part)
                if part.strip()
            ]
        year = _first_year(text)
        title = rest
        if year:
            title = re.sub(r"[,;]?\s*\(?(?:19|20)\d{2}\)?\.?\s*$", "", title).strip()
        references.append(
            {
                "key": key,
                "type": "misc",
                "title": title[:300] or text[:300],
                "authors": authors,
                "authors_unknown": not authors,
                "year": year,
                "venue": None,
                "source_export": "parsed from the manuscript reference list",
            }
        )

    citations = []
    for marker in markers_in(body):
        numbers = marker.get("numbers") or []
        keys = [number_to_key[n] for n in numbers if n in number_to_key]
        if not keys:
            continue
        citations.append(
            {
                "marker": marker["raw"],
                "key": keys[0],
                "numbers": numbers,
                "offset": marker["offset"],
            }
        )

    library = {"references": references, "citations": citations}
    out = args.out or work_path("library.json")
    write_json(out, library)
    print(json.dumps(
        {"out": out, "references": len(references), "citations": len(citations),
         "next": "review the entries with the model, then `check` / `emit`"},
        ensure_ascii=False, indent=2))
    return 0


def cmd_check(args):
    body = read_text(work_path("body.txt"))
    if not body:
        print("no body.txt; run `prepare` first", file=sys.stderr)
        return 2
    ref_block = read_text(work_path("references_block.txt"))
    library = _load_library(args.library)
    issues = check(body, library, ref_block)
    bib = "\n\n".join(to_bibtex(r) for r in library.get("references") or [])
    issues += validate_bibtex(bib)
    blockers = sum(1 for i in issues if i["severity"] == "blocker")
    majors = sum(1 for i in issues if i["severity"] == "major")
    by_gate = {}
    for issue in issues:
        by_gate.setdefault(issue["gate"], {})
        by_gate[issue["gate"]][issue["severity"]] = (
            by_gate[issue["gate"]].get(issue["severity"], 0) + 1
        )
    payload = {
        "passed": blockers == 0 and majors == 0,
        "blockers": blockers,
        "majors": majors,
        "issue_count": len(issues),
        "gates": by_gate,
        "issues": issues,
        "references": len(library.get("references") or []),
        "citations": len(library.get("citations") or []),
    }
    write_json(work_path("citation_validation.json"), payload)
    write_text(work_path("references.bib"), bib)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2)[:4000])
    else:
        print(f"[check] passed={payload['passed']} refs={payload['references']} "
              f"citations={payload['citations']} blockers={blockers} majors={majors}")
        for issue in issues[:12]:
            print(f"  {issue['severity']:7s} {str(issue.get('where')):10s} {issue['gate']:22s} {issue['detail'][:64]}")
    return 0 if payload["passed"] else 1


def cmd_emit(args):
    case = emit.resolve_case(args.case)
    body = read_text(work_path("body.txt"))
    ref_block = read_text(work_path("references_block.txt"))
    library = _load_library(args.library)
    validation = read_json(work_path("citation_validation.json"), default={}) or {}
    if not validation:
        issues = check(body, library, ref_block)
        issues += validate_bibtex("\n\n".join(to_bibtex(r) for r in library.get("references") or []))
        by_gate = {}
        for issue in issues:
            by_gate.setdefault(issue["gate"], {})
            by_gate[issue["gate"]][issue["severity"]] = by_gate[issue["gate"]].get(issue["severity"], 0) + 1
        validation = {
            "passed": not any(i["severity"] in ("blocker", "major") for i in issues),
            "blockers": sum(1 for i in issues if i["severity"] == "blocker"),
            "majors": sum(1 for i in issues if i["severity"] == "major"),
            "issues": issues, "gates": by_gate, "issue_count": len(issues),
        }
    issues = validation.get("issues") or []
    bib = "\n\n".join(to_bibtex(r) for r in library.get("references") or [])
    passed = bool(validation.get("passed"))
    status, reason = emit.status_from_gates(
        passed, 1.0 if library.get("references") else 0.0, bool(library.get("references"))
    )

    payload = {
        "library": library,
        "bibtex": bib,
        "in_text_markers": markers_in(body),
        "uncertainty": [
            {"where": i.get("where"), "what": i["detail"], "gate": i["gate"]}
            for i in issues
            if i["severity"] in ("blocker", "major")
        ],
        "verification": {
            "passed": passed,
            "issue_count": validation.get("issue_count", len(issues)),
            "blockers": validation.get("blockers", 0),
            "majors": validation.get("majors", 0),
            "gates": validation.get("gates") or {},
            "references": len(library.get("references") or []),
            "citations": len(library.get("citations") or []),
        },
        "verification_issues": issues,
        "change_log": [
            {"step": "parse", "reference_entries": len(parse_reference_block(ref_block)) if ref_block else 0},
            {"step": "library", "references": len(library.get("references") or [])},
            {"step": "check", "issues": len(issues)},
        ],
        "deliverables": {"bibtex": "references.bib", "report_markdown": "report.md",
                         "library_json": "library.json"},
    }
    result = emit.build(case, payload, SCHEMA, status, reason)
    emit.write_outputs(
        args.out_dir, result,
        markdown=render_report(result),
        passthrough={"references.bib": bib, "library.json": library},
    )
    print(f"[emit] status={status} refs={len(library.get('references') or [])} -> {args.out_dir}/result.json")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Reconcile references and in-text citations.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("prepare")
    p.add_argument("--input", default=None)
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--prefer", default=None)
    p.set_defaults(func=cmd_prepare)

    b = sub.add_parser("bootstrap", help="build the library from the manuscript's reference list")
    b.add_argument("--out", default=None)
    b.set_defaults(func=cmd_bootstrap)

    c = sub.add_parser("check")
    c.add_argument("--library", default=work_path("library.json"))
    c.add_argument("--json", action="store_true")
    c.set_defaults(func=cmd_check)

    e = sub.add_parser("emit")
    e.add_argument("--library", default=work_path("library.json"))
    e.add_argument("--case", default="/input/case.json")
    e.add_argument("--out-dir", default=os.environ.get("OUTPUT_DIR", "/app/output"))
    e.set_defaults(func=cmd_emit)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
