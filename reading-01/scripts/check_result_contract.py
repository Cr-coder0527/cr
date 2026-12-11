#!/usr/bin/env python3
"""Verify that result.json honours the case's output_contract before delivery.

    python3 scripts/check_result_contract.py --case /input/case.json \
        --result /app/output/result.json --check-files

This is the last gate: it does not re-read the paper, it checks that the artifact
speaks the language the case asked for. It fails loudly on the mistakes that make
a complete parse score zero — a missing case_id, a contract field silently absent,
a deliverable path that does not exist.
"""

from __future__ import annotations

import argparse
import json
import os
import sys


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except OSError:
        return None
    except ValueError:
        return None


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check result.json against the case contract.")
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--check-files", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    problems = []
    case = load(args.case)
    result = load(args.result)

    if result is None:
        print(f"[contract] FAIL: result file missing or unparseable: {args.result}", file=sys.stderr)
        return 2

    # 1. case_id must survive
    expected_id = None
    if isinstance(case, dict):
        for key in ("case_id", "caseId", "id", "task_id"):
            if key in case:
                expected_id = case[key]
                break
    actual_id = result.get("case_id")
    if expected_id is not None and actual_id is None:
        problems.append("result.json has no case_id")
    elif expected_id is not None and str(actual_id) != str(expected_id):
        problems.append(f"case_id mismatch: case={expected_id!r} result={actual_id!r}")

    # 2. every declared contract field must be present
    contract = None
    if isinstance(case, dict):
        for key in ("output_contract", "outputContract", "contract"):
            if key in case:
                contract = case[key]
                break
    if isinstance(contract, dict):
        for field in contract:
            if field not in result:
                problems.append(f"contract field `{field}` is absent from result.json")
    declared = result.get("output_contract")
    if isinstance(contract, dict) and declared is None:
        problems.append("result.json does not echo `output_contract`")

    # 3. status must use the agreed vocabulary
    allowed = {"success", "success_with_warnings", "partial", "failed"}
    if result.get("status") not in allowed:
        problems.append(f"status {result.get('status')!r} not in {sorted(allowed)}")

    # 4. deliverables must exist and be non-empty
    if args.check_files:
        base = os.path.dirname(os.path.abspath(args.result))
        deliverables = result.get("deliverables") or {}
        if isinstance(deliverables, dict):
            for name, rel in deliverables.items():
                if not rel:
                    continue
                path = rel if os.path.isabs(rel) else os.path.join(base, rel)
                if not os.path.exists(path):
                    problems.append(f"deliverable `{name}` missing: {path}")
                elif os.path.getsize(path) == 0:
                    problems.append(f"deliverable `{name}` is empty: {path}")

    payload = {"ok": not problems, "problems": problems,
               "case_id": actual_id, "status": result.get("status")}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        if problems:
            print(f"[contract] FAIL: {len(problems)} problem(s)")
            for problem in problems:
                print(f"  - {problem}")
        else:
            print(f"[contract] OK: case_id={actual_id} status={result.get('status')} "
                  f"contract fields present")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
