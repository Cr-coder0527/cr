#!/usr/bin/env python3
"""Assemble the deliverables the case contract asks for.

The platform hands us /input/case.json with an `output_contract`. We do not know
its exact field names in advance, so this script is contract-adaptive:

* every field the case declares is copied into the result and filled when we have
  a matching value, or set to null with an explicit note when we do not;
* the canonical bilingual payload, verification summary, uncertainty list and
  change log are always present, whatever the contract asks for;
* `case_id` is always carried through.

Writes OUTPUT_DIR/result.json, OUTPUT_DIR/bilingual.md and OUTPUT_DIR/glossary.csv.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import glossary as glossary_mod  # noqa: E402
from common import (  # noqa: E402
    EXTRACTION_JSON,
    GLOSSARY_CSV,
    PARAS_JSONL,
    RESULT_JSON,
    SEGMENTATION_JSON,
    TRANSLATIONS_JSONL,
    VERIFICATION_JSON,
    norm_ws,
    out_path,
    read_json,
    read_jsonl,
    work_path,
    write_json,
    write_text,
)

# Field names that a contract may use for the same idea, most specific first.
CONTRACT_ALIASES = {
    "translation": [
        "translation",
        "bilingual",
        "bilingual_paragraphs",
        "paragraphs",
        "translated_paragraphs",
        "main_result",
        "result",
    ],
    "glossary": ["glossary", "terms", "term_table", "term_glossary"],
    "evidence": ["evidence", "sources", "citations", "anchors", "evidence_map"],
    "uncertainty": ["uncertainty", "uncertainties", "unknowns", "limitations"],
    "status": ["status", "run_status"],
    "verification": ["verification", "checks", "quality", "self_check"],
    "change_log": ["change_log", "changes", "repairs", "revisions"],
}


def _dig(obj, *keys, default=None):
    for key in keys:
        if isinstance(obj, dict) and key in obj:
            return obj[key]
    return default


def resolve_case(case_path):
    """Read the case file defensively: the exact shape is platform-defined."""
    payload = read_json(case_path, default={}) or {}
    case_id = _dig(payload, "case_id", "caseId", "id", "task_id", default=None)
    contract = _dig(payload, "output_contract", "outputContract", "contract", default=None)
    inputs = _dig(payload, "input", "inputs", "files", "materials", default=None)
    target_lang = None
    if isinstance(payload, dict):
        target_lang = _dig(payload, "target_lang", "target_language", "lang", default=None)
    if isinstance(contract, dict):
        target_lang = target_lang or _dig(
            contract, "target_lang", "target_language", default=None
        )
    return {
        "raw": payload,
        "case_id": case_id,
        "contract": contract,
        "inputs": inputs,
        "target_lang": target_lang or "zh",
    }


def find_source_path(case, work_input=None):
    """Locate the PDF the case actually points at, without guessing content."""
    candidates = []
    if work_input:
        candidates.append(work_input)
    inputs = case.get("inputs")
    if isinstance(inputs, str):
        candidates.append(inputs)
    elif isinstance(inputs, list):
        for item in inputs:
            if isinstance(item, str):
                candidates.append(item)
            elif isinstance(item, dict):
                for key in ("path", "file", "pdf", "src"):
                    value = item.get(key)
                    if isinstance(value, str):
                        candidates.append(value)
    elif isinstance(inputs, dict):
        for value in inputs.values():
            if isinstance(value, str):
                candidates.append(value)
    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return candidate
    # Last resort: any single PDF in /input.
    input_dir = "/input"
    if os.path.isdir(input_dir):
        pdfs = [f for f in sorted(os.listdir(input_dir)) if f.lower().endswith(".pdf")]
        if len(pdfs) == 1:
            return os.path.join(input_dir, pdfs[0])
    return None


def build_result(case, paras, translations, verification, extraction, segmentation, glossary_rows):
    trans_by_pid = {row.get("pid"): row for row in translations if row.get("pid")}
    translate_roles = {
        "title", "section_heading", "body", "caption", "table_header", "table_row",
    }

    paragraphs = []
    uncertainty = []
    for para in paras:
        row = trans_by_pid.get(para["pid"])
        role = para.get("role")
        translated = role in translate_roles
        target = (row.get("target") or row.get("text") or "") if row else ""
        item = {
            "pid": para["pid"],
            "page": para.get("page"),
            "role": role,
            "source": para.get("text"),
            "target": target if translated else para.get("text"),
            "translated": translated and bool(target),
            "anchor": {
                "page": para.get("page"),
                "role": role,
                "top": para.get("top"),
                "x0": para.get("x0"),
                "font_size": para.get("font_size"),
            },
            "status": (row or {}).get("status")
            or ("verbatim" if not translated else "translated"),
            "evidence": (row or {}).get("evidence")
            or (
                f"source page {para.get('page')}, {role} block at y={para.get('top')}"
            ),
        }
        if translated and not target:
            item["status"] = "missing"
            uncertainty.append(
                {
                    "pid": para["pid"],
                    "page": para.get("page"),
                    "what": "no translation was produced for a translatable paragraph",
                    "why": "model budget or extraction failure",
                }
            )
        if (row or {}).get("uncertainty"):
            item["uncertainty"] = row["uncertainty"]
            uncertainty.append(
                {"pid": para["pid"], "page": para.get("page"), **(row["uncertainty"]
                 if isinstance(row["uncertainty"], dict)
                 else {"what": str(row["uncertainty"])})}
            )
        paragraphs.append(item)

    summary = (verification or {}).get("summary") or {}
    issues = (verification or {}).get("issues") or []

    extraction = extraction or {}
    status = "success"
    reasons = []
    if not paras:
        status = "failed"
        reasons.append("no source paragraphs were extracted")
    elif summary.get("translated_paragraphs", 0) == 0:
        status = "failed"
        reasons.append("no paragraph was translated")
    elif not summary.get("passed", False):
        status = "partial"
        reasons.append("deterministic gates reported blockers or incomplete coverage")
    if extraction.get("has_text_layer") is False:
        status = "partial" if status == "success" else status
        reasons.append("PDF text layer is thin; OCR was required")

    structural = {}
    for para in paras:
        role = para.get("role")
        if role in translate_roles:
            continue
        structural.setdefault(role, {"count": 0, "examples": []})
        structural[role]["count"] += 1
        if len(structural[role]["examples"]) < 5:
            structural[role]["examples"].append(
                {"pid": para["pid"], "page": para.get("page"), "text": para.get("text", "")[:300]}
            )

    contract = case.get("contract")
    if isinstance(contract, dict):
        contract = dict(contract)
    elif isinstance(contract, list):
        contract = {str(name): None for name in contract}
    else:
        contract = {}

    result = {
        "schema": "bilingual-translation-result/v1",
        "case_id": case.get("case_id"),
        "status": status,
        "status_reason": "; ".join(reasons) if reasons else "all deterministic gates passed",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": {
            "path": extraction.get("source"),
            "backend": extraction.get("backend"),
            "page_count": extraction.get("page_count"),
            "char_count": extraction.get("total_chars"),
            "has_text_layer": extraction.get("has_text_layer"),
            "layout_hint": extraction.get("layout_hint"),
            "two_column_pages": (segmentation or {}).get("two_column_pages"),
            "table_blocks": (segmentation or {}).get("table_blocks"),
            "dropped_running_lines": (segmentation or {}).get("dropped_line_count"),
        },
        "target_lang": case.get("target_lang"),
        "translation": {
            "paragraph_count": len(paragraphs),
            "translated_count": sum(1 for item in paragraphs if item["translated"]),
            "paragraphs": paragraphs,
        },
        "glossary": glossary_rows,
        "structural_elements": structural,
        "verification": summary,
        "verification_issues": issues,
        "uncertainty": uncertainty,
        "change_log": build_change_log(),
        "output_contract": contract,
        "output_contract_status": {},
        "deliverables": {
            "bilingual_markdown": "bilingual.md",
            "glossary_csv": "glossary.csv",
            "verification_json": "verification.json",
            "manual_review_markdown": "manual_review.md",
            "paragraph_model_jsonl": "paras.jsonl",
        },
        "runtime_notes": [
            "paragraph ids are stable in reading order; page numbers are the PDF page index",
            "references, footnotes and figure-internal labels are carried verbatim, not translated",
            "no model score, benchmark number or test result is reported here",
        ],
    }

    if contract:
        for field_name in contract:
            matched = False
            for canonical, aliases in CONTRACT_ALIASES.items():
                if field_name in aliases or field_name == canonical:
                    result["output_contract_status"][field_name] = f"filled from {canonical}"
                    result[field_name if field_name not in result else canonical] = result.get(
                        canonical
                    )
                    matched = True
                    break
            if not matched:
                result[field_name] = None
                result["output_contract_status"][field_name] = (
                    "not produced by this skill; left null rather than invented"
                )

    return result


def build_change_log():
    path = work_path("changes.jsonl")
    rows = read_jsonl(path)
    if not rows:
        return [
            {
                "step": "bootstrap",
                "note": "no repair round was recorded; run pass 1 only",
            }
        ]
    return rows


def render_bilingual(result, limit=None):
    lines = [
        "# Bilingual aligned translation",
        "",
        f"- case: `{result.get('case_id')}`",
        f"- status: **{result.get('status')}** — {result.get('status_reason')}",
        f"- target language: {result.get('target_lang')}",
        "",
        "Every block below is one source paragraph. The pid and the page are the",
        "anchor a reviewer needs to check the translation against the PDF.",
        "",
    ]
    paragraphs = result["translation"]["paragraphs"]
    if limit:
        paragraphs = paragraphs[:limit]
    current_page = None
    for item in paragraphs:
        if item["page"] != current_page:
            current_page = item["page"]
            lines.append(f"\n---\n\n## Page {current_page}\n")
        heading = f"### {item['pid']} · {item['role']}"
        lines.append(heading)
        lines.append("")
        lines.append("**Source**")
        lines.append("")
        lines.append("> " + (item["source"] or "").strip())
        lines.append("")
        lines.append("**Target**")
        lines.append("")
        if item["translated"] and item["target"]:
            lines.append("> " + item["target"].strip())
        else:
            lines.append(f"*({item['status']}: carried verbatim, not translated)*")
            lines.append("")
            lines.append("> " + (item["target"] or "").strip())
        lines.append("")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Emit result.json and bilingual.md.")
    parser.add_argument("--case", default=os.path.join("/input", "case.json"))
    parser.add_argument("--paras", default=work_path(PARAS_JSONL))
    parser.add_argument("--translations", default=work_path(TRANSLATIONS_JSONL))
    parser.add_argument("--glossary", default=work_path(GLOSSARY_CSV))
    parser.add_argument("--verification", default=work_path(VERIFICATION_JSON))
    parser.add_argument("--extraction", default=work_path(EXTRACTION_JSON))
    parser.add_argument("--segmentation", default=work_path(SEGMENTATION_JSON))
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--bilingual-limit", type=int, default=None)
    args = parser.parse_args(argv)

    out_dir = args.out_dir or os.environ.get("OUTPUT_DIR", "/app/output")
    os.makedirs(out_dir, exist_ok=True)

    case = resolve_case(args.case)
    paras = read_jsonl(args.paras)
    translations = read_jsonl(args.translations)
    verification = read_json(args.verification, default={})
    extraction = read_json(args.extraction, default={})
    segmentation = read_json(args.segmentation, default={})
    glossary_rows = glossary_mod.load_glossary(args.glossary)

    result = build_result(
        case, paras, translations, verification, extraction, segmentation, glossary_rows
    )
    write_json(os.path.join(out_dir, RESULT_JSON), result)
    write_text(
        os.path.join(out_dir, "bilingual.md"),
        render_bilingual(result, args.bilingual_limit),
    )

    if os.path.exists(args.glossary):
        shutil.copyfile(args.glossary, os.path.join(out_dir, GLOSSARY_CSV))
    if os.path.exists(args.verification):
        shutil.copyfile(args.verification, os.path.join(out_dir, "verification.json"))
    review = work_path("manual_review.md")
    if os.path.exists(review):
        shutil.copyfile(review, os.path.join(out_dir, "manual_review.md"))
    if os.path.exists(args.paras):
        shutil.copyfile(args.paras, os.path.join(out_dir, "paras.jsonl"))

    print(
        f"[emit] wrote {os.path.join(out_dir, RESULT_JSON)} "
        f"status={result['status']} paragraphs={result['translation']['paragraph_count']} "
        f"translated={result['translation']['translated_count']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
