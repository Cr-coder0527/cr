#!/usr/bin/env python3
"""Nanopublication builder: split conclusions into checkable assertions with bound evidence.

    python3 scripts/build.py prepare --input /input/paper.pdf --case /input/case.json
    python3 scripts/build.py validate --assertions work/assertions.jsonl --case /input/case.json
    python3 scripts/build.py emit --case /input/case.json

A nanopublication is an assertion that carries its own proof: claim, evidence
quote, and the location the quote came from. The failure mode it exists to
prevent is a confident sentence with a page number attached to it — nobody can
tell whether the paper actually says that.

So the rule this skill enforces is mechanical and unforgiving:

    the evidence quote attached to an assertion must be a literal substring of
    the paragraph it cites, after whitespace and ligature normalisation.

That single check turns "the model says this is supported" into something a
reviewer can verify by grepping. Everything else — atomicity, predicate
vocabulary, deduplication, source metadata — sits on top of it.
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
from anchor import AnchorIndex, check_evidence, norm_quote, summarize  # noqa: E402
from common import (  # noqa: E402
    EXTRACTION_JSON,
    PARAS_JSONL,
    read_json,
    read_jsonl,
    work_path,
    write_json,
    write_jsonl,
)

SCHEMA = "nanopublication-set/v1"

# A small controlled vocabulary. Free-text predicates make a corpus unusable for
# querying, so assertions must reuse these labels instead of inventing verbs.
PREDICATES = {
    "improves": "reports a measured improvement over a baseline or prior art",
    "outperforms": "explicitly compares and wins against a named alternative",
    "reduces": "a quantity decreases as a result of the method",
    "increases": "a quantity increases as a result of the method",
    "causes": "explicit causal claim, not a correlation",
    "enables": "the method makes a capability possible",
    "uses": "the method or study employs the object as a component",
    "requires": "a precondition that must hold",
    "limitation_of": "names a limitation of the object",
    "consistent_with": "agrees with a previously reported result",
    "contradicts": "disagrees with a previously reported result",
    "measured_on": "a metric measured on a dataset or benchmark",
}

REQUIRED_FIELDS = ("id", "text", "predicate", "subject", "object", "pid", "quote")

# "A and B" where both sides are clauses usually means two assertions in one.
SPLIT_HINT_RE = re.compile(r"\b(and|while|whereas|but)\b")
CJK_SPLIT_HINT_RE = re.compile(r"并且|同时|而|但|且")
NUMBER_RE = re.compile(r"[-+]?\d+(?:\.\d+)?%?")
LATIN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z\-]{2,}")
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")


# --------------------------------------------------------------------------
# Support checks
# --------------------------------------------------------------------------


def _bigrams(text):
    text = re.sub(r"[\s\W_]+", "", text.lower())
    return {text[i : i + 2] for i in range(len(text) - 1)} if len(text) > 1 else set()


def support_ratio(assertion_text, quote):
    """How much of the claim's content is actually present in its evidence.

    Numbers must all appear (a claim with an invented number is unsupported).
    Prose is compared as CJK character bigrams or Latin word sets, whichever the
    text uses, so both languages are scored the same way.
    """
    if not assertion_text or not quote:
        return 0.0, []

    numbers = NUMBER_RE.findall(assertion_text)
    quote_norm = norm_quote(quote)
    missing_numbers = [n for n in numbers if n not in quote_norm]

    if CJK_RE.search(assertion_text):
        claim = _bigrams(assertion_text)
        support = _bigrams(quote)
    else:
        claim = {w.lower() for w in LATIN_WORD_RE.findall(assertion_text)}
        support = {w.lower() for w in LATIN_WORD_RE.findall(quote)}

    if not claim:
        ratio = 0.0
    else:
        ratio = len(claim & support) / float(len(claim))
    if missing_numbers:
        ratio *= 0.5
    return ratio, missing_numbers


# --------------------------------------------------------------------------
# Gates
# --------------------------------------------------------------------------


def validate(assertions, index, min_support=0.35):
    issues = []

    def add(gate, severity, aid, detail):
        issues.append({"gate": gate, "severity": severity, "id": aid, "detail": detail})

    seen_ids = set()
    seen_text = {}
    for item in assertions:
        aid = item.get("id") or "<no-id>"
        text = (item.get("text") or "").strip()

        for field in REQUIRED_FIELDS:
            if not item.get(field):
                add("missing_field", "blocker", aid, f"required field `{field}` is empty")

        if aid in seen_ids:
            add("duplicate_id", "major", aid, "assertion id is repeated")
        seen_ids.add(aid)

        # 1. the anchor must exist
        pid = item.get("pid")
        if pid and pid not in index.by_pid:
            add("pid_missing", "blocker", aid, f"pid {pid} is not in the paragraph model")
            continue

        # 2. the page must agree with the model
        stated_page = item.get("page")
        model_page = index.page(pid)
        if stated_page is not None and model_page is not None and stated_page != model_page:
            add(
                "page_mismatch",
                "blocker",
                aid,
                f"assertion claims page {stated_page} but {pid} is on page {model_page}",
            )

        # 3. the quote must be literal
        issues.extend(
            {
                "gate": issue["gate"],
                "severity": issue["severity"],
                "id": aid,
                "detail": issue["detail"],
            }
            for issue in check_evidence(index, pid, item.get("quote"))
        )

        # 4. the claim must be supported by its own quote
        ratio, missing_numbers = support_ratio(text, item.get("quote") or "")
        if ratio < min_support:
            add(
                "weak_support",
                "major",
                aid,
                f"only {ratio:.0%} of the claim's content appears in its evidence quote",
            )
        if missing_numbers:
            add(
                "number_not_in_evidence",
                "blocker",
                aid,
                "number(s) in the assertion that do not appear in the quote: "
                + ", ".join(missing_numbers[:6]),
            )

        # 5. controlled predicate vocabulary
        predicate = (item.get("predicate") or "").strip()
        if predicate and predicate not in PREDICATES:
            add(
                "predicate_out_of_vocab",
                "major",
                aid,
                f"predicate `{predicate}` is not in the controlled vocabulary "
                f"({len(PREDICATES)} allowed values)",
            )

        # 6. atomicity
        # Split only where a terminator is followed by whitespace and a new
        # sentence start. Splitting on every "." would count "3.57%" and
        # "e.g." as sentence boundaries.
        sentences = [
            part
            for part in re.split(
                r"(?<=[.!?。！？])\s+(?=[A-Z\u4e00-\u9fff\"\u201c\u2018(])", text
            )
            if part.strip()
        ]
        if len(sentences) > 1:
            add("not_atomic", "major", aid, f"assertion contains {len(sentences)} sentences")
        elif SPLIT_HINT_RE.search(text) or CJK_SPLIT_HINT_RE.search(text):
            add(
                "not_atomic",
                "minor",
                aid,
                "assertion joins clauses with a conjunction; it may hold two claims",
            )
        if len(text) > 400:
            add("too_long", "minor", aid, f"assertion is {len(text)} characters")

        # 7. duplicates: same normalised claim twice
        key = norm_quote(text)
        if key in seen_text:
            add(
                "duplicate_assertion",
                "major",
                aid,
                f"same claim already stated as {seen_text[key]}",
            )
        else:
            seen_text[key] = aid

        # 8. provenance
        source = item.get("source") or {}
        if not source:
            add("source_missing", "major", aid, "no paper metadata attached")
        elif not (source.get("title") or source.get("doi") or source.get("id")):
            add(
                "source_incomplete",
                "major",
                aid,
                "source carries no title, doi or identifier, so the chain cannot be followed",
            )

    return issues


# --------------------------------------------------------------------------
# Prepare: parse the paper into an addressable paragraph model
# --------------------------------------------------------------------------


def prepare(source, prefer=None):
    import extract
    import segment

    extraction = extract.run(source, prefer=prefer)
    segmentation = segment.run()
    paras = read_jsonl(work_path(PARAS_JSONL))
    return extraction, segmentation, paras


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def render_report(result):
    lines = [
        "# Nanopublication report",
        "",
        f"- papers grounded: {len(result.get('sources') or [])}",
        f"- assertions: {len(result.get('assertions') or [])}",
        f"- predicate distribution: "
        + json.dumps(
            result.get("predicate_distribution") or {}, ensure_ascii=False
        ),
        "",
        f"**status:** `{result['status']}` — {result['status_reason']}",
        "",
        "## Gates",
        "",
    ]
    gates = (result.get("verification") or {}).get("gates") or {}
    if not gates:
        lines.append("No gate fired.")
    else:
        for gate, counts in gates.items():
            pretty = ", ".join(f"{k} {v}" for k, v in counts.items())
            lines.append(f"- `{gate}`: {pretty}")
        lines += ["", "## Issues", ""]
        for issue in (result.get("verification_issues") or [])[:80]:
            lines.append(
                f"- **{issue['severity']}** `{issue['gate']}` {issue.get('id')} — {issue['detail']}"
            )
    lines += ["", "## Assertions", ""]
    for item in (result.get("assertions") or [])[:60]:
        lines.append(
            f"- **{item.get('id')}** `{item.get('subject')}` → `{item.get('predicate')}` → "
            f"`{item.get('object')}`  *(p{item.get('page')}, {item.get('pid')})*"
        )
        lines.append(f"  - claim: {item.get('text')}")
        lines.append(f"  - evidence: “{(item.get('quote') or '')[:160]}”")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def load_assertions(path):
    """Load assertions from JSONL or from a JSON array / {"assertions": [...]}.

    A pretty-printed JSON array cannot be read line by line: `json.dump(indent=2)`
    puts every array element on its own line, so a bare `"Jian Sun"` inside an
    `authors` list parses as a JSON string and would be treated as an assertion.
    JSONL is therefore only parsed as JSONL when the extension says so, and every
    row must be an object.
    """
    if path.lower().endswith(".jsonl"):
        rows = [r for r in read_jsonl(path) if isinstance(r, dict)]
        if rows:
            return rows
    payload = read_json(path, default=[])
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)]
    if isinstance(payload, dict) and isinstance(payload.get("assertions"), list):
        return [r for r in payload["assertions"] if isinstance(r, dict)]
    return []


def cmd_prepare(args):
    if not args.input:
        print("--input is required for prepare", file=sys.stderr)
        return 2
    extraction, segmentation, paras = prepare(args.input, args.prefer)
    translatable = sum(
        1
        for p in paras
        if p.get("role") in ("body", "caption", "section_heading", "title")
    )
    hint = {
        "backend": extraction.get("backend"),
        "pages": extraction.get("page_count"),
        "paragraphs": len(paras),
        "claim_bearing_paragraphs": translatable,
        "has_text_layer": extraction.get("has_text_layer"),
        "next": "write work/assertions.jsonl, then run `validate`",
    }
    print(json.dumps(hint, ensure_ascii=False, indent=2))
    return 0 if paras else 3


def cmd_validate(args):
    index = AnchorIndex.load()
    if not index.paras:
        print("no paragraph model; run `prepare` first", file=sys.stderr)
        return 2
    assertions = load_assertions(args.assertions)
    if not assertions:
        print(f"no assertions in {args.assertions}", file=sys.stderr)
        return 2
    issues = validate(assertions, index, args.min_support)
    by_gate, by_severity = summarize(issues)
    ok = not any(i["severity"] == "blocker" for i in issues)
    payload = {
        "assertion_count": len(assertions),
        "issue_count": len(issues),
        "severity": by_severity,
        "gates": by_gate,
        "blockers": sum(1 for i in issues if i["severity"] == "blocker"),
        "issues": issues,
        "passed": ok,
    }
    write_json(work_path("assertion_validation.json"), payload)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2)[:4000])
    else:
        print(
            f"[validate] assertions={len(assertions)} blockers={payload['blockers']} "
            f"issues={len(issues)} gates={list(by_gate)}"
        )
        for issue in issues[:12]:
            print(f"  {issue['severity']:7s} {str(issue.get('id')):10s} {issue['gate']:24s} {issue['detail'][:70]}")
    return 0 if ok else 1


def cmd_emit(args):
    case = emit.resolve_case(args.case)
    index = AnchorIndex.load()
    assertions = load_assertions(args.assertions)
    validation = read_json(work_path("assertion_validation.json"), default={}) or {}
    extraction = read_json(work_path(EXTRACTION_JSON), default={}) or {}

    if not validation:
        issues = validate(assertions, index, args.min_support)
        by_gate, by_severity = summarize(issues)
        validation = {
            "issue_count": len(issues),
            "severity": by_severity,
            "gates": by_gate,
            "issues": issues,
            "passed": not any(i["severity"] == "blocker" for i in issues),
        }

    issues = validation.get("issues") or []
    by_severity = validation.get("severity") or {}
    passed = validation.get("passed", False)

    sources = []
    seen_sources = set()
    for item in assertions:
        src = item.get("source") or {}
        key = (src.get("title"), src.get("doi"), src.get("id"))
        if src and key not in seen_sources:
            seen_sources.add(key)
            sources.append(src)

    for item in assertions:
        if not item.get("page") and item.get("pid"):
            item["page"] = index.page(item["pid"])
        if item.get("pid") and not item.get("evidence_location"):
            item["evidence_location"] = {
                "pid": item["pid"],
                "page": index.page(item["pid"]),
                "role": (index.by_pid.get(item["pid"]) or {}).get("role"),
            }

    predicate_distribution = {}
    for item in assertions:
        predicate = item.get("predicate") or "unknown"
        predicate_distribution[predicate] = predicate_distribution.get(predicate, 0) + 1

    uncertainty = [
        {
            "id": issue.get("id"),
            "what": issue["detail"],
            "gate": issue["gate"],
        }
        for issue in issues
        if issue["severity"] in ("blocker", "major")
    ]

    status, reason = emit.status_from_gates(passed, 1.0 if assertions else 0.0, bool(assertions))
    if extraction.get("has_text_layer") is False:
        status = "partial"
        reason = "the PDF text layer is thin; evidence quotes may be unreliable"

    payload = {
        "assertions": assertions,
        "sources": sources,
        "predicate_distribution": predicate_distribution,
        "vocabulary": PREDICATES,
        "uncertainty": uncertainty,
        "verification": {
            "passed": passed,
            "issue_count": validation.get("issue_count", len(issues)),
            "severity": by_severity,
            "gates": validation.get("gates") or {},
            "assertion_count": len(assertions),
        },
        "verification_issues": issues,
        "change_log": [
            {"step": "ground", "paragraphs": len(index.paras),
             "pages": extraction.get("page_count")},
            {"step": "assert", "assertions": len(assertions)},
            {"step": "validate", "issues": len(issues)},
        ],
        "deliverables": {"nanopublications_jsonl": "nanopubs.jsonl",
                         "report_markdown": "report.md"},
    }
    result = emit.build(case, payload, SCHEMA, status, reason)
    emit.write_outputs(
        args.out_dir,
        result,
        markdown=render_report(result),
        passthrough={
            "nanopubs.jsonl": "".join(
                json.dumps(a, ensure_ascii=False) + "\n" for a in assertions
            )
        },
    )
    print(
        f"[emit] assertions={len(assertions)} status={status} "
        f"issues={len(issues)} -> {args.out_dir}/result.json"
    )
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build evidence-bound nanopublications.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("prepare")
    p.add_argument("--input", default=None)
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--prefer", default=None)
    p.set_defaults(func=cmd_prepare)

    v = sub.add_parser("validate")
    v.add_argument("--assertions", default=work_path("assertions.jsonl"))
    v.add_argument("--case", default="/input/case.json")
    v.add_argument("--min-support", type=float, default=0.35)
    v.add_argument("--json", action="store_true")
    v.set_defaults(func=cmd_validate)

    e = sub.add_parser("emit")
    e.add_argument("--assertions", default=work_path("assertions.jsonl"))
    e.add_argument("--case", default="/input/case.json")
    e.add_argument("--out-dir", default=os.environ.get("OUTPUT_DIR", "/app/output"))
    e.add_argument("--min-support", type=float, default=0.35)
    e.set_defaults(func=cmd_emit)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
