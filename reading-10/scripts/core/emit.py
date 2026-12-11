"""Contract-adaptive result assembly.

The platform hands each case a `case.json` with an `output_contract` whose field
names are not fixed. Every skill in this suite emits its own payload, and this
module writes it in a shape the case can grade:

* `case_id` is carried through verbatim;
* every declared contract field is filled when the payload has a matching value;
* a declared field with no match is written as ``null`` with a note explaining
  why — never invented;
* the canonical payload is always present regardless of the contract.

Shared by all reading and writing skills so that the honesty rule is identical
everywhere: a gap is reported, not papered over.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import read_json, write_json  # noqa: E402

# Contract field name -> payload key(s), most generic first.
DEFAULT_ALIASES = {
    "result": ["result", "main_result", "answer", "output", "content"],
    "structure": ["structure", "parse", "parsed", "document", "layout"],
    "document": ["document", "metadata", "source_info"],
    "blocks": ["blocks", "paragraphs", "spans", "segments"],
    "text": ["text", "full_text", "fulltext", "document_text", "content"],
    "pages": ["pages", "page_texts", "text_by_page"],
    "tables": ["tables", "table_cells", "grids"],
    "captions": ["captions", "figures", "figure_captions"],
    "sections": ["sections", "section_tree", "outline", "headings"],
    "notes": ["notes", "summary", "card", "structured_notes"],
    "assertions": ["assertions", "nanopublications", "nanopubs", "claims"],
    "graph": ["graph", "knowledge_graph", "nodes", "edges"],
    "edits": ["edits", "changes", "revisions", "patches"],
    "references": ["references", "bibliography", "refs", "bib"],
    "citations": ["citations", "in_text_citations"],
    "sections": ["sections", "draft", "text", "outline"],
    "latex": ["latex", "tex", "sources"],
    "evidence": ["evidence", "sources", "anchors", "evidence_map"],
    "uncertainty": ["uncertainty", "uncertainties", "unknowns", "limitations"],
    "verification": ["verification", "checks", "quality", "self_check"],
    "change_log": ["change_log", "changes", "repairs", "revisions"],
    "status": ["status", "run_status"],
}


def resolve_case(path):
    """Read a case file defensively; the exact shape is platform-defined."""
    payload = read_json(path, default={}) or {}
    if not isinstance(payload, dict):
        payload = {}
    case_id = None
    for key in ("case_id", "caseId", "id", "task_id"):
        if key in payload:
            case_id = payload[key]
            break
    contract = None
    for key in ("output_contract", "outputContract", "contract"):
        if key in payload:
            contract = payload[key]
            break
    inputs = None
    for key in ("input", "inputs", "files", "materials", "source"):
        if key in payload:
            inputs = payload[key]
            break
    return {"raw": payload, "case_id": case_id, "contract": contract, "inputs": inputs}


def find_input_path(case, extra=None):
    """Locate the material the case points at, without guessing its content."""
    candidates = []
    if extra:
        candidates.append(extra)
    inputs = case.get("inputs")
    if isinstance(inputs, str):
        candidates.append(inputs)
    elif isinstance(inputs, list):
        for item in inputs:
            if isinstance(item, str):
                candidates.append(item)
            elif isinstance(item, dict):
                for key in ("path", "file", "pdf", "src", "text"):
                    if isinstance(item.get(key), str):
                        candidates.append(item[key])
    elif isinstance(inputs, dict):
        for value in inputs.values():
            if isinstance(value, str):
                candidates.append(value)
    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return candidate
    if os.path.isdir("/input"):
        for name in sorted(os.listdir("/input")):
            if name.lower().endswith((".pdf", ".txt", ".md")):
                return os.path.join("/input", name)
    return None


def normalize_contract(contract):
    if isinstance(contract, dict):
        return dict(contract)
    if isinstance(contract, list):
        return {str(name): None for name in contract}
    return {}


def build(case, payload, schema, status, status_reason, canonical_meta=None,
          aliases=None, extra=None):
    """Assemble the result object."""
    aliases = aliases or DEFAULT_ALIASES
    contract = normalize_contract(case.get("contract"))

    result = {
        "schema": schema,
        "case_id": case.get("case_id"),
        "status": status,
        "status_reason": status_reason,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if canonical_meta:
        result.update(canonical_meta)
    result.update(payload)
    if extra:
        result.update(extra)

    result["output_contract"] = contract
    status_map = {}
    for field_name in contract:
        matched = None
        for payload_key, names in aliases.items():
            if field_name in names or field_name == payload_key:
                matched = payload_key
                break
        if field_name in result and field_name not in payload:
            status_map[field_name] = "filled from a top-level result field"
            continue
        if matched and matched in payload:
            if field_name != matched and field_name not in result:
                result[field_name] = payload[matched]
            status_map[field_name] = f"filled from `{matched}`"
        else:
            if field_name not in result:
                result[field_name] = None
            status_map[field_name] = (
                "not produced by this skill; left null rather than invented"
            )
    result["output_contract_status"] = status_map
    return result


def write_outputs(out_dir, result, markdown=None, markdown_name="report.md",
                  passthrough=None):
    os.makedirs(out_dir, exist_ok=True)
    write_json(os.path.join(out_dir, "result.json"), result)
    if markdown is not None:
        path = os.path.join(out_dir, markdown_name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(markdown)
    for name, content in (passthrough or {}).items():
        path = os.path.join(out_dir, name)
        if isinstance(content, (dict, list)):
            write_json(path, content)
        else:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(content)
    return out_dir


def status_from_gates(passed, coverage_ratio, has_payload, min_coverage=1.0):
    """One place that decides success / partial / failed for the whole suite."""
    if not has_payload:
        return "failed", "no result payload was produced"
    if passed and coverage_ratio >= min_coverage:
        return "success", "all deterministic gates passed"
    if coverage_ratio < min_coverage:
        return "partial", (
            f"coverage {coverage_ratio:.2f} is below the required {min_coverage:.2f}"
        )
    return "partial", "deterministic gates reported blockers"


def dumps(obj, limit=None):
    text = json.dumps(obj, ensure_ascii=False, indent=2)
    return text[:limit] if limit else text
