#!/usr/bin/env python3
"""Knowledge graph from papers: evidence-bound nodes and edges, plus real queries.

    python3 scripts/graph.py prepare --input /input/paper.pdf
    python3 scripts/graph.py validate --graph work/graph.json
    python3 scripts/graph.py emit --case /input/case.json

The failure this skill prevents is a graph that looks like a knowledge base and is
actually a list of plausible words. Two rules hold it down:

* **A node must be named in the text.** Its label has to appear in the paragraph
  its evidence cites. A concept the model knows from the field but that this paper
  never mentions is not a node.
* **An edge must have a quote.** And that quote must be a literal substring of the
  cited paragraph, so co-occurrence cannot be passed off as a relation.

Queries are part of the deliverable, not an afterthought: a graph that cannot
answer anything is a diagram.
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
)

SCHEMA = "evidence-bound-graph/v1"

NODE_TYPES = {
    "researcher", "method", "dataset", "metric", "task", "concept",
    "conclusion", "material", "system",
}
EDGE_TYPES = {
    "uses", "evaluated_on", "improves_over", "outperforms", "compares_with",
    "supports", "contradicts", "part_of", "produces", "requires", "limited_by",
}
MIN_QUERIES = 3


def _norm_label(text):
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def validate(graph, index):
    issues = []

    def add(gate, severity, where, detail):
        issues.append({"gate": gate, "severity": severity, "where": where, "detail": detail})

    nodes = graph.get("nodes") or []
    edges = graph.get("edges") or []
    queries = graph.get("queries") or []

    if not nodes:
        add("empty_graph", "blocker", "graph", "no nodes were produced")
        return issues

    by_id = {}
    label_index = {}
    for node in nodes:
        nid = node.get("id")
        label = node.get("label") or ""
        if not nid:
            add("node_missing_field", "blocker", label or "<no-id>", "node has no id")
            continue
        if not label:
            add("node_missing_field", "blocker", nid, "node has no label")
        if nid in by_id:
            add("duplicate_node_id", "major", nid, "node id is repeated")
        by_id[nid] = node

        node_type = node.get("type")
        if node_type not in NODE_TYPES:
            add(
                "node_type_out_of_vocab",
                "major",
                nid,
                f"type `{node_type}` not in {sorted(NODE_TYPES)}",
            )

        # 1. the label must exist in the text
        evidence = node.get("evidence") or {}
        pid = evidence.get("pid")
        quote = evidence.get("quote")
        if not pid:
            add("node_unanchored", "blocker", nid, "node has no evidence pid")
            continue
        if pid not in index.by_pid:
            add("node_unanchored", "blocker", nid, f"evidence pid {pid} is not in the model")
            continue

        haystack = norm_quote((quote or "") + " " + index.text(pid))
        if _norm_label(label) and _norm_label(label) not in haystack:
            add(
                "label_not_in_evidence",
                "blocker",
                nid,
                f"label {label!r} does not appear in the cited paragraph; "
                "it may be knowledge from the field rather than from this paper",
            )
        if quote:
            issues.extend(
                {
                    "gate": issue["gate"],
                    "severity": issue["severity"],
                    "where": nid,
                    "detail": issue["detail"],
                }
                for issue in check_evidence(index, pid, quote, require=False)
            )

        key = _norm_label(label)
        if key and key in label_index:
            add(
                "duplicate_label",
                "major",
                nid,
                f"label duplicates {label_index[key]}; merge it or record the alias",
            )
        else:
            label_index[key] = nid
        for alias in node.get("aliases") or []:
            akey = _norm_label(alias)
            if akey and akey in label_index and label_index[akey] != nid:
                add(
                    "alias_collision",
                    "major",
                    nid,
                    f"alias {alias!r} already belongs to {label_index[akey]}",
                )
            label_index.setdefault(akey, nid)

    # 2. edges
    for edge in edges:
        eid = edge.get("id") or f"{edge.get('source')}->{edge.get('target')}"
        src, dst = edge.get("source"), edge.get("target")
        if src not in by_id:
            add("edge_dangling", "blocker", eid, f"source node {src!r} does not exist")
        if dst not in by_id:
            add("edge_dangling", "blocker", eid, f"target node {dst!r} does not exist")
        if edge.get("type") not in EDGE_TYPES:
            add(
                "edge_type_out_of_vocab",
                "major",
                eid,
                f"type `{edge.get('type')}` not in {sorted(EDGE_TYPES)}",
            )
        evidence = edge.get("evidence") or {}
        pid, quote = evidence.get("pid"), evidence.get("quote")
        if not pid or not quote:
            add("edge_unanchored", "blocker", eid, "edge has no evidence pid/quote")
            continue
        if pid not in index.by_pid:
            add("edge_unanchored", "blocker", eid, f"evidence pid {pid} is not in the model")
            continue
        issues.extend(
            {
                "gate": issue["gate"],
                "severity": issue["severity"],
                "where": eid,
                "detail": issue["detail"],
            }
            for issue in check_evidence(index, pid, quote)
        )
        # direction sanity: both endpoint labels should be reachable from the quote
        hay = norm_quote(quote + " " + index.text(pid))
        labels = [
            _norm_label((by_id.get(src) or {}).get("label")),
            _norm_label((by_id.get(dst) or {}).get("label")),
        ]
        present = [lab for lab in labels if lab and lab in hay]
        if labels[0] and labels[1] and len(present) < 1:
            add(
                "edge_endpoints_absent",
                "major",
                eid,
                "neither endpoint label appears in the edge's evidence or its paragraph",
            )

    # 3. queries
    if len(queries) < MIN_QUERIES:
        add(
            "too_few_queries",
            "major",
            "queries",
            f"{len(queries)} query/queries provided; at least {MIN_QUERIES} are required",
        )
    for query in queries:
        qid = query.get("id") or query.get("question") or "<query>"
        if not query.get("question"):
            add("query_missing_question", "major", qid, "query has no question text")
    for query in queries:
        for nid in query.get("answer_node_ids") or []:
            if nid not in by_id:
                add("query_dangling", "blocker", query.get("id") or "<query>", f"answer cites unknown node {nid}")
        if not (query.get("answer_node_ids") or query.get("answer")):
            add(
                "query_unanswered",
                "major",
                query.get("id") or "<query>",
                "query has no answer and no explicit `uncertain` marker",
            )
        if query.get("uncertain"):
            query.setdefault("answer_note", "author marked this query as unanswerable from the graph")

    # 4. structure sanity
    connected = set()
    for edge in edges:
        connected.add(edge.get("source"))
        connected.add(edge.get("target"))
    orphans = [nid for nid in by_id if nid not in connected]
    if orphans and len(orphans) > max(1, len(by_id) * 0.3):
        add(
            "many_orphans",
            "minor",
            "graph",
            f"{len(orphans)} node(s) carry no edge: {orphans[:8]}",
        )

    return issues


def render_report(result):
    graph = result.get("graph") or {}
    lines = [
        "# Knowledge graph report",
        "",
        f"- status: **{result['status']}** — {result['status_reason']}",
        f"- nodes: {len(graph.get('nodes') or [])} · edges: {len(graph.get('edges') or [])} "
        f"· queries: {len(result.get('queries') or [])}",
        "",
        "## Gates",
        "",
    ]
    gates = (result.get("verification") or {}).get("gates") or {}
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
    lines += ["", "## Nodes", ""]
    for node in (graph.get("nodes") or [])[:40]:
        anchor = (node.get("evidence") or {}).get("pid")
        lines.append(f"- `{node.get('id')}` **{node.get('label')}** ({node.get('type')}) — {anchor}")
    lines += ["", "## Edges", ""]
    for edge in (graph.get("edges") or [])[:40]:
        lines.append(
            f"- `{edge.get('source')}` --{edge.get('type')}--> `{edge.get('target')}` "
            f"*(p{(edge.get('evidence') or {}).get('page')})*"
        )
    lines += ["", "## Queries", ""]
    for query in result.get("queries") or []:
        lines.append(f"- **{query.get('question')}**")
        lines.append(f"  - answer nodes: {query.get('answer_node_ids') or query.get('answer')}")
        if query.get("answer_note"):
            lines.append(f"  - note: {query['answer_note']}")
    return "\n".join(lines) + "\n"


def cmd_prepare(args):
    if not args.input:
        print("--input is required", file=sys.stderr)
        return 2
    import extract
    import segment

    extraction = extract.run(args.input, prefer=args.prefer)
    segment.run()
    paras = read_jsonl(work_path(PARAS_JSONL))
    body = [p for p in paras if p.get("role") in ("body", "caption", "section_heading")]
    print(
        json.dumps(
            {
                "backend": extraction.get("backend"),
                "pages": extraction.get("page_count"),
                "paragraphs": len(paras),
                "candidate_paragraphs": len(body),
                "node_types": sorted(NODE_TYPES),
                "edge_types": sorted(EDGE_TYPES),
                "next": "write work/graph.json, then run `validate`",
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
    graph = read_json(args.graph, default={}) or {}
    issues = validate(graph, index)
    by_gate, by_severity = summarize(issues)
    blockers = by_severity.get("blocker", 0)
    majors = by_severity.get("major", 0)
    payload = {
        "passed": blockers == 0 and majors == 0,
        "blockers": blockers,
        "majors": majors,
        "issue_count": len(issues),
        "severity": by_severity,
        "gates": by_gate,
        "issues": issues,
        "nodes": len(graph.get("nodes") or []),
        "edges": len(graph.get("edges") or []),
        "queries": len(graph.get("queries") or []),
    }
    write_json(work_path("graph_validation.json"), payload)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2)[:4000])
    else:
        print(
            f"[validate] passed={payload['passed']} nodes={payload['nodes']} "
            f"edges={payload['edges']} blockers={blockers} majors={majors}"
        )
        for issue in issues[:12]:
            print(f"  {issue['severity']:7s} {str(issue.get('where')):16s} {issue['gate']:26s} {issue['detail'][:64]}")
    return 0 if payload["passed"] else 1


def cmd_emit(args):
    case = emit.resolve_case(args.case)
    index = AnchorIndex.load()
    graph = read_json(args.graph, default={}) or {}
    validation = read_json(work_path("graph_validation.json"), default={}) or {}
    if not validation:
        issues = validate(graph, index)
        by_gate, by_severity = summarize(issues)
        validation = {
            "passed": not any(i["severity"] in ("blocker", "major") for i in issues),
            "severity": by_severity, "gates": by_gate, "issues": issues,
            "issue_count": len(issues),
        }
    extraction = read_json(work_path(EXTRACTION_JSON), default={}) or {}
    issues = validation.get("issues") or []
    passed = bool(validation.get("passed"))

    for node in graph.get("nodes") or []:
        evidence = node.get("evidence") or {}
        if evidence.get("pid") and evidence.get("page") is None:
            evidence["page"] = index.page(evidence["pid"])
    for edge in graph.get("edges") or []:
        evidence = edge.get("evidence") or {}
        if evidence.get("pid") and evidence.get("page") is None:
            evidence["page"] = index.page(evidence["pid"])

    status, reason = emit.status_from_gates(
        passed, 1.0 if graph.get("nodes") else 0.0, bool(graph.get("nodes"))
    )
    if extraction.get("has_text_layer") is False:
        status, reason = "partial", "the PDF text layer is thin; evidence cannot be fully verified"

    graph.setdefault("id", "graph-1")
    payload = {
        "graph": graph,
        "queries": graph.get("queries") or [],
        "vocabulary": {"node_types": sorted(NODE_TYPES), "edge_types": sorted(EDGE_TYPES)},
        "evidence": {
            pid: {"page": index.page(pid), "role": (index.by_pid.get(pid) or {}).get("role")}
            for pid in list(index.by_pid)[:800]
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
            "nodes": len(graph.get("nodes") or []),
            "edges": len(graph.get("edges") or []),
            "queries": len(graph.get("queries") or []),
        },
        "verification_issues": issues,
        "change_log": [
            {"step": "parse", "paragraphs": len(index.paras)},
            {"step": "extract", "nodes": len(graph.get("nodes") or []),
             "edges": len(graph.get("edges") or [])},
            {"step": "validate", "issues": len(issues)},
        ],
        "deliverables": {"graph_json": "graph.json", "report_markdown": "report.md"},
    }
    result = emit.build(case, payload, SCHEMA, status, reason)
    emit.write_outputs(
        args.out_dir,
        result,
        markdown=render_report(result),
        passthrough={"graph.json": graph},
    )
    print(
        f"[emit] status={status} nodes={len(graph.get('nodes') or [])} "
        f"edges={len(graph.get('edges') or [])} -> {args.out_dir}/result.json"
    )
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build an evidence-bound knowledge graph.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("prepare")
    p.add_argument("--input", default=None)
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--prefer", default=None)
    p.set_defaults(func=cmd_prepare)

    v = sub.add_parser("validate")
    v.add_argument("--graph", default=work_path("graph.json"))
    v.add_argument("--json", action="store_true")
    v.set_defaults(func=cmd_validate)

    e = sub.add_parser("emit")
    e.add_argument("--graph", default=work_path("graph.json"))
    e.add_argument("--case", default="/input/case.json")
    e.add_argument("--out-dir", default=os.environ.get("OUTPUT_DIR", "/app/output"))
    e.set_defaults(func=cmd_emit)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
