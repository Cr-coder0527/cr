#!/usr/bin/env python3
"""PDF document parser: turn a scientific PDF into an addressable structure model.

    python3 scripts/parse.py --input /input/paper.pdf --case /input/case.json

Produces, in /app/output:
    result.json   the structure model plus the gate report
    structure.json the same model without the gate report, for downstream use
    report.md     a human summary

The point of the skill is not "extract some text". It is to answer, for every
block of text, four questions a reviewer can check without reading the paper:

    where is it?   page + bounding box
    what is it?    role (title / heading / body / caption / table cell / ...)
    what order?    reading-order position across columns
    did we lose?   an explicit, itemised loss report

Everything that could not be read is listed as uncertainty instead of being
guessed.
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
from anchor import AnchorIndex, summarize  # noqa: E402
from common import (  # noqa: E402
    EXTRACTION_JSON,
    PAGES_JSONL,
    PARAS_JSONL,
    SEGMENTATION_JSON,
    read_json,
    read_jsonl,
    work_path,
)

SCHEMA = "paper-structure/v1"

ROLE_ORDER = {
    "title": 0,
    "section_heading": 1,
    "body": 2,
    "caption": 3,
    "table_header": 4,
    "table_row": 5,
    "footnote": 6,
    "figure_text": 7,
    "reference": 8,
}

SECTION_NUMBER_RE = re.compile(r"^\s*(\d+(?:\.\d+){0,3})\.?\s+(\S.*)$")
FIGURE_LABEL_RE = re.compile(
    r"^\s*(fig(?:ure)?\.?|table|scheme|algorithm)\s*([0-9]+[A-Za-z]?)",
    re.IGNORECASE,
)


# --------------------------------------------------------------------------
# Model construction
# --------------------------------------------------------------------------


def build_blocks(paras):
    blocks = []
    for para in paras:
        block = {
            "pid": para["pid"],
            "order": para.get("order"),
            "page": para.get("page"),
            "role": para.get("role"),
            "text": para.get("text"),
            "char_count": para.get("char_count"),
            "line_count": para.get("line_count"),
            "bbox": {
                "x0": para.get("x0"),
                "x1": para.get("x1"),
                "top": para.get("top"),
                "bottom": para.get("bottom"),
            },
            "font_size": para.get("font_size"),
        }
        if para.get("cells"):
            block["cells"] = para["cells"]
        blocks.append(block)
    return blocks


def build_sections(blocks):
    """Hierarchy from numbered headings, keeping the flat pid order."""
    sections = []
    stack = []
    for block in blocks:
        if block["role"] != "section_heading":
            continue
        text = (block["text"] or "").strip()
        match = SECTION_NUMBER_RE.match(text)
        number = match.group(1) if match else None
        title = match.group(2).strip() if match else text
        level = len(number.split(".")) if number else 1

        entry = {
            "pid": block["pid"],
            "page": block["page"],
            "number": number,
            "title": title,
            "level": level,
            "children": [],
        }
        while stack and stack[-1]["level"] >= level:
            stack.pop()
        if stack:
            stack[-1]["children"].append(entry)
        else:
            sections.append(entry)
        stack.append(entry)
    return sections


def build_tables(blocks):
    tables = []
    current = None
    for block in blocks:
        if block["role"] == "table_header":
            current = {
                "page": block["page"],
                "header": block.get("cells") or [block["text"]],
                "header_pid": block["pid"],
                "rows": [],
                "row_pids": [],
            }
            tables.append(current)
        elif block["role"] == "table_row" and current is not None:
            current["rows"].append(block.get("cells") or [block["text"]])
            current["row_pids"].append(block["pid"])
        elif block["role"] in ("body", "caption", "reference"):
            if block["role"] == "caption" and current is not None:
                label = FIGURE_LABEL_RE.match(block["text"] or "")
                if label and label.group(1).lower().startswith(("table", "tab")):
                    current["caption_pid"] = block["pid"]
                    current["label"] = label.group(0).strip()
            current = current if block["role"] == "caption" else None
    return tables


def build_figures(blocks):
    figures = []
    for block in blocks:
        if block["role"] != "caption":
            continue
        match = FIGURE_LABEL_RE.match(block["text"] or "")
        if not match:
            continue
        kind = match.group(1).lower()
        figures.append(
            {
                "pid": block["pid"],
                "page": block["page"],
                "kind": "table" if kind.startswith("tab") else "figure",
                "label": match.group(0).strip(),
                "number": match.group(2),
                "text": (block["text"] or "")[:600],
            }
        )
    return figures


# --------------------------------------------------------------------------
# Gates
# --------------------------------------------------------------------------


def run_gates(blocks, extraction, segmentation, paras):
    issues = []

    def add(gate, severity, detail):
        issues.append({"gate": gate, "severity": severity, "detail": detail})

    # 1. text layer
    if extraction.get("has_text_layer") is False:
        add(
            "text_layer",
            "blocker",
            "the PDF has little or no text layer; OCR or an explicit partial "
            "status is required before this structure can be trusted",
        )

    # 2. every page with text produced at least one block
    pages_with_chars = set()
    pages_with_blocks = set()
    if extraction.get("chars_per_page"):
        pages_with_blocks = {b["page"] for b in blocks}
        page_count = extraction.get("page_count") or 0
        for page in range(1, page_count + 1):
            pages_with_chars.add(page)
        missing = sorted(pages_with_chars - pages_with_blocks)
        if missing:
            add(
                "page_coverage",
                "major" if len(missing) > 1 else "minor",
                f"{len(missing)} page(s) yielded no block: {missing[:12]}",
            )

    # 3. anchors
    no_anchor = [b["pid"] for b in blocks if not b.get("page") or not b.get("bbox")]
    if no_anchor:
        add("page_anchor", "blocker", f"{len(no_anchor)} block(s) carry no page/bbox anchor")

    # 4. reading order integrity
    orders = [b.get("order") for b in blocks if isinstance(b.get("order"), int)]
    if orders and orders != sorted(orders):
        add("order", "blocker", "block order is not monotonic in reading order")
    pages_seq = [b["page"] for b in blocks if b.get("page")]
    if pages_seq != sorted(pages_seq):
        add("order", "major", "page numbers are not non-decreasing along the reading order")
    dupes = len(blocks) - len({b["pid"] for b in blocks})
    if dupes:
        add("order", "major", f"{dupes} duplicate pid(s)")

    # 5. column integrity, measured structurally rather than statistically.
    # A block that straddles the measured gutter of its page was assembled from
    # two columns, which is exactly the interleaving failure. Counting short
    # words instead would flag ordinary English, where ~35% of tokens are
    # function words.
    gutters = {}
    for page in read_jsonl(work_path(PAGES_JSONL)):
        gutter = page.get("gutter")
        if gutter:
            gutters[page["page"]] = gutter
    spanning = []
    for block in blocks:
        if block["role"] in ("title", "caption", "reference", "figure_text"):
            continue
        gutter = gutters.get(block.get("page"))
        if not gutter:
            continue
        box = block.get("bbox") or {}
        x0, x1 = box.get("x0"), box.get("x1")
        if x0 is None or x1 is None:
            continue
        if x0 < gutter - 8 and x1 > gutter + 8:
            spanning.append(block["pid"])
    if spanning:
        # Geometry alone cannot tell a legitimate full-width paragraph (an
        # abstract, a wide equation) from two columns glued together, so this is
        # reported for review rather than failed. The pids go into `uncertainty`
        # so a reviewer sees them without reading the whole report.
        add(
            "column_span_review",
            "minor",
            f"{len(spanning)} paragraph(s) span the gutter of a two-column page and "
            f"need a reading-order check: {spanning[:12]}",
        )

    # 6. heading hierarchy
    numbers = []
    for block in blocks:
        if block["role"] != "section_heading":
            continue
        match = SECTION_NUMBER_RE.match((block["text"] or "").strip())
        if match:
            numbers.append((block["pid"], match.group(1)))
    prev_level = None
    for pid, number in numbers:
        level = len(number.split("."))
        if prev_level is not None and level > prev_level + 1:
            add(
                "heading_hierarchy",
                "minor",
                f"{pid}: heading level jumps from {prev_level} to {level} ({number})",
            )
        prev_level = level

    # 7. table integrity
    tables = build_tables(blocks)
    for table in tables:
        width = len(table["header"])
        ragged = [i for i, row in enumerate(table["rows"]) if abs(len(row) - width) > 1]
        if ragged:
            add(
                "table_integrity",
                "minor",
                f"table on page {table['page']} has {len(ragged)} row(s) whose cell "
                f"count differs from the header ({width})",
            )
        empty = sum(
            1 for row in table["rows"] for cell in row if not (cell or "").strip()
        )
        if empty:
            add(
                "table_integrity",
                "minor",
                f"table on page {table['page']} has {empty} empty cell(s)",
            )

    # 8. running heads must not survive into the body
    dropped = segmentation.get("dropped_lines") or []
    dropped_texts = {d["text"].strip().lower() for d in dropped if d.get("reason", "").startswith("running")}
    survivors = [
        b["pid"]
        for b in blocks
        if (b["text"] or "").strip().lower() in dropped_texts and b["role"] == "body"
    ]
    if survivors:
        add("running_head", "major", f"running header text survived in body: {survivors[:8]}")

    # 9. character retention
    extracted = extraction.get("total_chars") or 0
    kept = sum(b.get("char_count") or 0 for b in blocks)
    if extracted and kept / float(extracted) < 0.94:
        add(
            "char_retention",
            "major",
            f"only {kept}/{extracted} extracted characters survive in the model "
            f"({kept / float(extracted):.1%}); text may have been dropped",
        )

    return issues


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def render_report(model, summary, issues):
    doc = model["document"]
    lines = [
        "# Structure report",
        "",
        f"- source: `{doc.get('path')}`",
        f"- backend: `{doc.get('backend')}`",
        f"- pages: {doc.get('page_count')} · characters: {doc.get('char_count')}",
        f"- text layer: {doc.get('has_text_layer')} · layout: `{doc.get('layout_hint')}`",
        f"- blocks: {len(model['blocks'])} · sections: {len(model['sections'])} "
        f"· tables: {len(model['tables'])} · figure/table captions: {len(model['captions'])}",
        "",
        f"**status:** `{model['status']}` — {model['status_reason']}",
        "",
        "## Role distribution",
        "",
    ]
    roles = {}
    for block in model["blocks"]:
        roles[block["role"]] = roles.get(block["role"], 0) + 1
    for role, count in sorted(roles.items(), key=lambda kv: ROLE_ORDER.get(kv[0], 99)):
        lines.append(f"- `{role}`: {count}")
    lines += ["", "## Gates", ""]
    if summary["issue_count"] == 0:
        lines.append("No gate fired.")
    else:
        for gate, counts in summary["gates"].items():
            pretty = ", ".join(f"{k} {v}" for k, v in counts.items())
            lines.append(f"- `{gate}`: {pretty}")
        lines += ["", "### Issues", ""]
        for issue in issues[:80]:
            lines.append(f"- **{issue['severity']}** `{issue['gate']}` — {issue['detail']}")
        if len(issues) > 80:
            lines.append(f"- … {len(issues) - 80} more")
    lines += ["", "## Sections", ""]
    def walk(nodes, depth=0):
        for node in nodes:
            number = f"{node['number']} " if node["number"] else ""
            lines.append("  " * depth + f"- {number}{node['title']}  *(p{node['page']}, {node['pid']})*")
            walk(node["children"], depth + 1)
    walk(model["sections"])
    return "\n".join(lines) + "\n"


def render_markdown(document, pages, sections, tables, figures):
    """A page-marked plain-text rendering, for humans and for text-only consumers."""
    out = [
        f"# {os.path.basename(str(document.get('path') or 'document'))}",
        "",
        f"- pages: {document.get('page_count')} · characters: {document.get('char_count')}",
        f"- backend: {document.get('backend')} · layout: {document.get('layout_hint')}",
        f"- sections: {len(sections)} · tables: {len(tables)} · captions: {len(figures)}",
        "",
    ]
    for page in pages:
        out.append(f"\n---\n\n## Page {page['page']}\n")
        out.append(page["text"])
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------


def main(argv=None):
    parser = argparse.ArgumentParser(description="Parse a scientific PDF into a structure model.")
    parser.add_argument("--input", default=None, help="PDF or text file")
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--out-dir", default=os.environ.get("OUTPUT_DIR", "/app/output"))
    parser.add_argument("--prefer", default=None, help="force one extraction backend")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    case = emit.resolve_case(args.case)
    source = emit.find_input_path(case, extra=args.input)
    if not source:
        result = emit.build(
            case,
            {"document": None, "blocks": []},
            SCHEMA,
            "failed",
            "no input document could be located from case.json or /input",
        )
        emit.write_outputs(args.out_dir, result)
        print("[parse] failed: no input document", file=sys.stderr)
        return 2

    # Deterministic stages.
    import extract
    import segment

    # Save an honest stub before doing any work. The execution budget can end the
    # run at any moment; a contract-shaped file with a truthful status beats no
    # file at all.
    try:
        stub = emit.build(
            case,
            {"structure": None, "blocks": []},
            SCHEMA,
            "partial",
            "parse in progress at the time this file was written",
        )
        emit.write_outputs(args.out_dir, stub)
    except Exception:
        pass

    extraction = extract.run(source, prefer=args.prefer)
    segmentation = segment.run()
    paras = read_jsonl(work_path(PARAS_JSONL))

    blocks = build_blocks(paras)
    sections = build_sections(blocks)
    tables = build_tables(blocks)
    figures = build_figures(blocks)

    issues = run_gates(blocks, extraction, segmentation, paras)
    by_gate, by_severity = summarize(issues)
    blockers = by_severity.get("blocker", 0)

    coverage_ratio = 1.0 if extraction.get("has_text_layer") else 0.0
    majors = by_severity.get("major", 0)
    # A major finding is a defect a reviewer would object to, so it cannot
    # coexist with a `success` claim.
    passed = blockers == 0 and majors == 0 and bool(blocks)
    status, reason = emit.status_from_gates(passed, coverage_ratio, bool(blocks))
    if status == "success" and by_severity.get("minor"):
        status = "success_with_warnings"
        reason = (
            "all gates passed; "
            f"{by_severity['minor']} minor finding(s) listed for the reviewer"
        )

    uncertainty = []
    if extraction.get("has_text_layer") is False:
        uncertainty.append(
            {
                "what": "no usable text layer",
                "why": "characters per page fell below the threshold",
                "action": "run OCR or accept a partial structure",
            }
        )
    for issue in issues:
        if issue["gate"] == "column_span_review":
            for pid in re.findall(r"p\d{4}", issue["detail"]):
                uncertainty.append(
                    {
                        "pid": pid,
                        "page": next(
                            (b["page"] for b in blocks if b["pid"] == pid), None
                        ),
                        "what": "paragraph spans both columns",
                        "why": "either a legitimate full-width block or two columns merged",
                        "action": "compare the block against the page before trusting its order",
                    }
                )
        elif issue["severity"] == "blocker" and issue["gate"] != "text_layer":
            uncertainty.append({"what": issue["detail"], "gate": issue["gate"]})

    document = {
        "path": extraction.get("source"),
        "backend": extraction.get("backend"),
        "page_count": extraction.get("page_count"),
        "char_count": extraction.get("total_chars"),
        "chars_per_page": extraction.get("chars_per_page"),
        "has_text_layer": extraction.get("has_text_layer"),
        "layout_hint": extraction.get("layout_hint"),
        "two_column_pages": segmentation.get("two_column_pages"),
        "table_blocks": segmentation.get("table_blocks"),
        "running_lines_removed": segmentation.get("dropped_line_count"),
        "body_font_size": segmentation.get("body_font_size"),
    }

    pages_model = []
    by_page = {}
    for block in blocks:
        by_page.setdefault(block["page"], []).append(block)
    for page_no in sorted(by_page):
        page_blocks = sorted(by_page[page_no], key=lambda b: b.get("order") or 0)
        pages_model.append(
            {
                "page": page_no,
                "block_count": len(page_blocks),
                "chars": sum(b.get("char_count") or 0 for b in page_blocks),
                "text": "\n".join(b.get("text") or "" for b in page_blocks),
            }
        )
    full_text = "\n\n".join(page["text"] for page in pages_model)

    # `structure` describes the document's shape. The block list lives at the top
    # level only: repeating it here doubled result.json for no gain.
    structure = {
        "document": document,
        "sections": sections,
        "tables": tables,
        "captions": figures,
    }
    payload = {
        "structure": structure,
        # The whole document, and page by page: a consumer that only wants text
        # should not have to reassemble it from blocks.
        "text": full_text,
        "pages": pages_model,
        "document": document,
        "blocks": blocks,
        "sections": sections,
        "tables": tables,
        "captions": figures,
        "uncertainty": uncertainty,
        "verification": {
            "passed": passed,
            "issue_count": len(issues),
            "severity": by_severity,
            "gates": by_gate,
            "block_count": len(blocks),
            "section_count": len(sections),
            "table_count": len(tables),
            "caption_count": len(figures),
        },
        "verification_issues": issues,
        "change_log": [
            {"step": "extract", "backend": extraction.get("backend")},
            {"step": "segment", "paragraphs": len(paras),
             "two_column_pages": segmentation.get("two_column_pages")},
            {"step": "model", "blocks": len(blocks)},
        ],
        "deliverables": {
            "structure_json": "structure.json",
            "report_markdown": "report.md",
            "paragraph_model": "paras.jsonl",
        },
    }

    result = emit.build(case, payload, SCHEMA, status, reason,
                        canonical_meta={"source": document})

    # A very long paper can push result.json past a megabyte. When that happens,
    # keep the contract-shaped summary and the first N blocks inline, and say
    # where the complete model is. Truncation is announced, never silent.
    MAX_RESULT_BYTES = 700 * 1024
    encoded = len(json.dumps(result, ensure_ascii=False).encode("utf-8"))
    if encoded > MAX_RESULT_BYTES and blocks:
        keep = max(50, len(blocks) // 3)
        result["blocks"] = blocks[:keep]
        result["blocks_truncated"] = {
            "kept": keep,
            "total": len(blocks),
            "reason": f"result.json would have been {encoded // 1024} KB",
            "complete_model": "structure.json / paras.json",
        }
        result["verification"]["note"] = (
            "blocks are truncated in result.json; the complete model is in structure.json"
        )
    report = render_report(result, {"issue_count": len(issues), "gates": by_gate}, issues)

    emit.write_outputs(
        args.out_dir,
        result,
        markdown=report,
        passthrough={
            "structure.json": {
                "document": document,
                "blocks": blocks,
                "sections": sections,
                "tables": tables,
                "captions": figures,
            },
            "paras.jsonl": "".join(
                json.dumps(p, ensure_ascii=False) + "\n" for p in paras
            ),
            "document.md": render_markdown(document, pages_model, sections, tables, figures),
        },
    )

    summary = {
        "status": status,
        "blocks": len(blocks),
        "sections": len(sections),
        "tables": len(tables),
        "captions": len(figures),
        "issues": len(issues),
        "severity": by_severity,
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(
            f"[parse] status={status} blocks={len(blocks)} sections={len(sections)} "
            f"tables={len(tables)} captions={len(figures)} issues={len(issues)} "
            f"severity={by_severity}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
