#!/usr/bin/env python3
"""Report what this runtime actually provides, before anything depends on it.

The skill is deliberately written so that it never claims a capability it has not
checked. This script is the check: it lists the PDF backends that import, the
external tools on PATH, whether `environment/resources.yaml` declares anything,
and what the case directory contains. Nothing here is inferred — a missing tool
is reported as missing.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import platform
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

PY_MODULES = [
    ("fitz", "PyMuPDF — best text + geometry"),
    ("pdfplumber", "pdfplumber — glyph geometry, used first when present"),
    ("pypdf", "pypdf — text only, no geometry"),
    ("pdfminer", "pdfminer.six — low level"),
]

BINARIES = [
    ("pdftotext", "poppler text extraction"),
    ("pdfinfo", "poppler page metadata"),
    ("pdftoppm", "poppler page rasteriser"),
    ("tesseract", "OCR engine"),
    ("ocrmypdf", "OCR pipeline"),
    ("qpdf", "PDF repair / decryption"),
    ("mutool", "MuPDF CLI"),
]

RESOURCE_CANDIDATES = [
    os.path.join("environment", "resources.yaml"),
    "/app/environment/resources.yaml",
    "/input/resources.yaml",
]


def probe_modules():
    found = {}
    for name, note in PY_MODULES:
        try:
            module = __import__(name)
            version = getattr(module, "__version__", None) or getattr(
                module, "VersionBind", None
            )
            found[name] = {"ok": True, "version": str(version) if version else None, "note": note}
        except Exception as exc:  # noqa: BLE001
            found[name] = {"ok": False, "error": str(exc)[:120], "note": note}
    return found


def probe_binaries():
    found = {}
    for name, note in BINARIES:
        path = shutil.which(name)
        found[name] = {"ok": bool(path), "path": path, "note": note}
    return found


def probe_resources():
    for candidate in RESOURCE_CANDIDATES:
        if os.path.exists(candidate):
            try:
                with open(candidate, "r", encoding="utf-8") as handle:
                    return {"found": True, "path": candidate, "content": handle.read()[:4000]}
            except OSError as exc:
                return {"found": True, "path": candidate, "error": str(exc)}
    return {"found": False, "searched": RESOURCE_CANDIDATES}


def probe_inputs(input_dir="/input"):
    if not os.path.isdir(input_dir):
        return {"exists": False, "path": input_dir}
    rows = []
    for name in sorted(os.listdir(input_dir)):
        path = os.path.join(input_dir, name)
        if os.path.isfile(path):
            rows.append({"name": name, "bytes": os.path.getsize(path)})
    return {"exists": True, "path": input_dir, "files": rows}


def probe_writable():
    report = {}
    for key, default in (("WORK_DIR", "/app/work"), ("OUTPUT_DIR", "/app/output")):
        target = os.environ.get(key, default)
        try:
            os.makedirs(target, exist_ok=True)
            probe = os.path.join(target, ".probe")
            with open(probe, "w", encoding="utf-8") as handle:
                handle.write("ok")
            os.remove(probe)
            report[key] = {"path": target, "writable": True}
        except OSError as exc:
            report[key] = {"path": target, "writable": False, "error": str(exc)[:200]}
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Report the runtime capabilities this skill needs.")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = {
        "python": {
            "version": platform.python_version(),
            "executable": sys.executable,
            "platform": platform.platform(),
            "stdlib_only_scripts": True,
        },
        "pdf_modules": probe_modules(),
        "binaries": probe_binaries(),
        "environment_resources": probe_resources(),
        "inputs": probe_inputs(),
        "writable": probe_writable(),
        "case_file": {"path": args.input, "exists": os.path.exists(args.input)},
        "warnings": [],
    }

    report["usable_backend"] = next(
        (name for name, info in report["pdf_modules"].items() if info["ok"]), None
    )
    if report["usable_backend"] is None and not report["binaries"]["pdftotext"]["ok"]:
        report["warnings"].append(
            "no PDF backend available: install pypdf or pdfplumber, or put pdftotext on PATH"
        )
    if not report["writable"]["OUTPUT_DIR"]["writable"]:
        report["warnings"].append("OUTPUT_DIR is not writable; results cannot be emitted")

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"python {report['python']['version']}  backend={report['usable_backend']}")
        for name, info in report["pdf_modules"].items():
            print(f"  module {name:12s} {'ok' if info['ok'] else 'missing'}")
        for name, info in report["binaries"].items():
            if info["ok"]:
                print(f"  binary {name:12s} {info['path']}")
        print(f"  resources.yaml: {report['environment_resources'].get('path', 'not found')}")
        for warning in report["warnings"]:
            print(f"  WARNING {warning}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
