#!/usr/bin/env python3
"""Stage 1 - extract the real text layer of the case PDF, page by page.

Writes WORK_DIR/pages.jsonl (line-level geometry) and WORK_DIR/extraction.json
(a truthful report of which backend ran, how much text came back, and whether
the document looks like a scan).

Design rules
------------
* Only the actual file is read. Nothing is inferred from the file name or from
  the topic label in case.json.
* Backends are tried in quality order and the first one that returns text wins.
  The chosen backend is recorded so a reviewer can reproduce the run.
* A document with (almost) no text layer is NOT silently retried forever: it is
  flagged `has_text_layer: false` so the caller can decide between OCR and an
  honest partial result.

Why a character-gap model
-------------------------
Many typeset PDFs (LaTeX, Type1 subset fonts) emit no space characters at all:
the only signal that two glyphs are different words is the horizontal gap.
Reading `page.extract_words()` on such files yields "Providedproperattribution",
and grouping words by vertical position alone smears two columns into one line.
So the pdfplumber backend rebuilds words from `page.chars` using a gap threshold,
and splits each visual row into column segments at gaps wider than a word space.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import (  # noqa: E402
    EXTRACTION_JSON,
    PAGES_JSONL,
    norm_ws,
    read_text,
    work_path,
    write_json,
    write_jsonl,
)

# A page needs at least this many characters to count as having a text layer.
MIN_CHARS_PER_PAGE = 120
TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".jsonl", ".tex"}

# Horizontal gap, as a share of the font size, that separates two words.
SPACE_GAP_SHARE = 0.14
# Gap that separates table cells (never crossed by a single text run).
CELL_GAP_POINTS = 24.0
CELL_GAP_SHARE = 2.6
# Vertical tolerance for grouping glyphs into one visual row, in font sizes.
ROW_TOLERANCE_SHARE = 0.55
# Ink within this many points of the gutter means the row crosses it.
GUTTER_CLEARANCE = 6.0


def _line_record(text, x0, top, x1, bottom, size, row=None):
    return {
        "text": norm_ws(text),
        "row": row,
        "x0": round(float(x0), 2),
        "x1": round(float(x1), 2),
        "top": round(float(top), 2),
        "bottom": round(float(bottom), 2),
        "size": round(float(size or 0), 2),
    }


# --------------------------------------------------------------------------
# Backend: PyMuPDF (best geometry + font size, correct spacing)
# --------------------------------------------------------------------------


def extract_fitz(path):
    import fitz  # type: ignore

    pages = []
    doc = fitz.open(path)
    try:
        for index, page in enumerate(doc, start=1):
            raw = page.get_text("dict")
            lines = []
            for block in raw.get("blocks", []):
                if block.get("type") != 0:
                    continue  # image block
                for line in block.get("lines", []):
                    spans = line.get("spans", [])
                    if not spans:
                        continue
                    text = "".join(span.get("text", "") for span in spans)
                    if not text.strip():
                        continue
                    size = max((span.get("size") or 0) for span in spans)
                    x0, top, x1, bottom = line.get("bbox", (0, 0, 0, 0))
                    lines.append(
                        _line_record(text, x0, top, x1, bottom, size, len(lines))
                    )
            pages.append(
                {
                    "page": index,
                    "width": round(page.rect.width, 2),
                    "height": round(page.rect.height, 2),
                    "lines": lines,
                    "chars": sum(len(line["text"]) for line in lines),
                }
            )
    finally:
        doc.close()
    return pages


# --------------------------------------------------------------------------
# Backend: pdfplumber, rebuilt from glyphs
# --------------------------------------------------------------------------


def _chars_to_rows(chars):
    """Group glyphs into visual rows by vertical overlap.

    Matching on a running centroid drifts after a few superscripts and then
    swallows the neighbouring row, which interleaves two lines character by
    character. Overlap with the row's own extent is stable instead.
    """
    ordered = sorted(
        chars, key=lambda c: (float(c.get("top", 0)), float(c.get("x0", 0)))
    )
    rows = []
    for char in ordered:
        if not (char.get("text") or ""):
            continue
        size = float(char.get("size") or 0) or 10.0
        top = float(char.get("top", 0))
        bottom = float(char.get("bottom", top + size))
        placed = False
        for row in reversed(rows[-6:]):
            overlap = min(bottom, row["bottom"]) - max(top, row["top"])
            shortest = max(1.0, min(bottom - top, row["bottom"] - row["top"]))
            if overlap / shortest >= 0.80:
                row["chars"].append(char)
                row["top"] = min(row["top"], top)
                row["bottom"] = max(row["bottom"], bottom)
                row["size"] = max(row["size"], size)
                placed = True
                break
        if not placed:
            rows.append(
                {"top": top, "bottom": bottom, "size": size, "chars": [char]}
            )
    for row in rows:
        row["centre"] = (row["top"] + row["bottom"]) / 2.0
    rows.sort(key=lambda r: r["centre"])
    return rows


def _weighted_mode(pairs):
    """Most common value on a 2pt grid, weighted by character count."""
    buckets = {}
    for value, weight in pairs:
        key = round(float(value) / 2.0) * 2.0
        buckets[key] = buckets.get(key, 0) + weight
    if not buckets:
        return None
    return max(buckets.items(), key=lambda item: item[1])[0]


def clip_to_text_block(rows):
    """Drop margin stamps that sit as their own tiny row outside the text block.

    Preprint servers stamp an identifier in the left margin and older PDFs carry
    line numbers; those glyphs share baselines with real text and interleave into
    the abstract. Only a *short* row whose glyphs all sit left of the block edge
    is removed. Long rows are never touched, because a paragraph that starts near
    the block edge is real content and cutting it would delete characters.
    """
    if not rows:
        return rows, 0
    left = _weighted_mode(
        (row["chars"][0].get("x0", 0), len(row["chars"])) for row in rows if row["chars"]
    )
    if left is None:
        return rows, 0

    dropped = 0
    clipped = []
    for row in rows:
        row_text = "".join(c.get("text") or "" for c in row["chars"])
        if len(row_text.strip()) <= 3 and row["chars"]:
            if all(float(c.get("x1", 0)) < left - 4.0 for c in row["chars"]):
                dropped += len(row["chars"])
                continue
        clipped.append(row)
    return clipped, dropped


def find_gutter(rows, page_width):
    """Locate the empty vertical band that separates two text columns.

    A per-row gap threshold cannot separate columns reliably: a real journal
    gutter (~22pt) is only a little wider than a wide word space, so a fixed
    threshold either merges the columns or shreds table cells. The gutter is a
    property of the page, not of the row, so it is measured once per page.

    Ink is counted per *row*, not per glyph, so a figure or a wide table that
    happens to cross the middle of the page cannot hide a real gutter: it
    occupies a handful of rows, while body text occupies most of them.

    Returns the gutter centre x, or None for a single-column page.
    """
    if not rows:
        return None
    left = min(float(c.get("x0", 0)) for row in rows for c in row["chars"])
    right = max(float(c.get("x1", 0)) for row in rows for c in row["chars"])
    span = right - left
    if span < page_width * 0.45:
        return None

    lo = left + span * 0.25
    hi = left + span * 0.75
    step = 2.0
    cells = int((hi - lo) / step) + 1
    if cells < 10:
        return None

    covered = [0] * cells
    for row in rows:
        band = [0] * cells
        for char in row["chars"]:
            x0 = int((float(char.get("x0", 0)) - lo) / step)
            x1 = int((float(char.get("x1", 0)) - lo) / step)
            for idx in range(max(0, x0), min(cells - 1, x1) + 1):
                band[idx] = 1
        for idx, flag in enumerate(band):
            if flag:
                covered[idx] += 1

    total_rows = len(rows)
    window = max(3, int(round(18.0 / step)))
    if cells <= window:
        return None
    running = sum(covered[:window])
    best_fraction = running / float(window * total_rows)
    best_start = 0
    for start in range(1, cells - window + 1):
        running += covered[start + window - 1] - covered[start - 1]
        fraction = running / float(window * total_rows)
        if fraction < best_fraction:
            best_fraction = fraction
            best_start = start

    if best_fraction > 0.16:
        return None
    return lo + best_start * step + (window * step) / 2.0


def _row_segments(row, gutter=None, row_index=None):
    """Split one visual row into column segments and rebuild words with spaces.

    A segment is a run of glyphs that never crosses the page gutter and never
    contains a gap wide enough to be a table cell boundary. A gap above the word
    threshold inside a run inserts a space. Emitting segments (not whole rows) is
    what keeps two columns and table cells apart.
    """
    glyphs = sorted(row["chars"], key=lambda c: float(c.get("x0", 0)))

    # A row whose ink runs continuously across the gutter is a full-width line
    # (an abstract, a caption, an equation). Splitting it would tear one sentence
    # into two pseudo-columns, so the gutter is only applied to rows that are
    # actually clear of it.
    row_spans_gutter = False
    if gutter is not None:
        for char in glyphs:
            x0 = float(char.get("x0", 0))
            x1 = float(char.get("x1", x0))
            if x0 - GUTTER_CLEARANCE <= gutter <= x1 + GUTTER_CLEARANCE:
                row_spans_gutter = True
                break

    segments = []
    current = []
    previous_x1 = None

    for char in glyphs:
        size = float(char.get("size") or 0) or row["size"] or 10.0
        x0 = float(char.get("x0", 0))
        x1 = float(char.get("x1", x0))
        if previous_x1 is not None and current:
            gap = x0 - previous_x1
            crosses_gutter = (
                gutter is not None
                and not row_spans_gutter
                and previous_x1 <= gutter <= x0
                and gap > 0
            )
            if crosses_gutter:
                segments.append(current)
                current = []
            elif gap > max(CELL_GAP_POINTS, size * CELL_GAP_SHARE):
                segments.append(current)
                current = []
            elif gap > size * SPACE_GAP_SHARE:
                current.append(None)  # space marker
        current.append(char)
        previous_x1 = x1
    if current:
        segments.append(current)

    records = []
    for segment in segments:
        pieces = []
        real = []
        for item in segment:
            if item is None:
                pieces.append(" ")
                continue
            real.append(item)
            pieces.append(item.get("text") or "")
        if not real:
            continue
        text = "".join(pieces)
        if not text.strip():
            continue
        size = max(float(c.get("size") or 0) for c in real) or row["size"] or 10.0
        records.append(
            _line_record(
                text,
                float(real[0].get("x0", 0)),
                float(row["centre"]) - size / 2.0,
                float(real[-1].get("x1", 0)),
                float(row["centre"]) + size / 2.0,
                size,
                row_index,
            )
        )
    return records


def extract_pdfplumber(path):
    import pdfplumber  # type: ignore

    pages = []
    margin_dropped_total = 0
    with pdfplumber.open(path) as pdf:
        for index, page in enumerate(pdf.pages, start=1):
            width = round(float(page.width), 2)
            height = round(float(page.height), 2)
            try:
                chars = page.chars or []
            except Exception:  # noqa: BLE001 - a broken page must not kill the run
                chars = []
            lines = []
            if chars:
                rows = _chars_to_rows(chars)
                rows, margin_dropped = clip_to_text_block(rows)
                margin_dropped_total += margin_dropped
                gutter = find_gutter(rows, width)
                for row_index, row in enumerate(rows):
                    lines.extend(_row_segments(row, gutter, row_index))
                lines.sort(key=lambda item: (round(item["top"], 1), item["x0"]))
            else:
                # No glyph access: fall back to the plain text extractor.
                text = page.extract_text() or ""
                top = 0.0
                for raw in text.split("\n"):
                    raw = norm_ws(raw)
                    if not raw:
                        top += 12.0
                        continue
                    lines.append(_line_record(raw, 0.0, top, width, top + 12.0, 10.0))
                    top += 12.0
            pages.append(
                {
                    "page": index,
                    "width": width,
                    "height": height,
                    "gutter": round(gutter, 2) if gutter is not None else None,
                    "lines": lines,
                    "chars": sum(len(line["text"]) for line in lines),
                }
            )
    return pages


# --------------------------------------------------------------------------
# Backend: pypdf (geometry-less fallback)
# --------------------------------------------------------------------------


def extract_pypdf(path):
    from pypdf import PdfReader  # type: ignore

    reader = PdfReader(path)
    if getattr(reader, "is_encrypted", False):
        try:
            reader.decrypt("")
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"encrypted PDF and empty password failed: {exc}") from exc
    pages = []
    for index, page in enumerate(reader.pages, start=1):
        box = page.mediabox
        text = page.extract_text() or ""
        lines = []
        top = 0.0
        for raw in text.split("\n"):
            raw = norm_ws(raw)
            if not raw:
                top += 12.0
                continue
            lines.append(
                _line_record(raw, 0.0, top, float(box.width or 612), top + 12.0, 10.0)
            )
            top += 12.0
        pages.append(
            {
                "page": index,
                "width": round(float(box.width or 612), 2),
                "height": round(float(box.height or 792), 2),
                "lines": lines,
                "chars": sum(len(line["text"]) for line in lines),
            }
        )
    return pages


# --------------------------------------------------------------------------
# Backend: poppler pdftotext
# --------------------------------------------------------------------------


def extract_pdftotext(path):
    proc = subprocess.run(
        ["pdftotext", "-layout", "-enc", "UTF-8", path, "-"],
        capture_output=True,
        text=True,
        timeout=180,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"pdftotext failed: {proc.stderr.strip()[:200]}")
    pages = []
    for index, chunk in enumerate(proc.stdout.split("\f"), start=1):
        lines = []
        top = 0.0
        for raw in chunk.split("\n"):
            raw = norm_ws(raw)
            if not raw:
                top += 12.0
                continue
            lines.append(_line_record(raw, 0.0, top, 612.0, top + 12.0, 10.0))
            top += 12.0
        if not lines:
            continue
        pages.append(
            {
                "page": index,
                "width": 612.0,
                "height": 792.0,
                "lines": lines,
                "chars": sum(len(line["text"]) for line in lines),
            }
        )
    return pages


# --------------------------------------------------------------------------
# --------------------------------------------------------------------------
# Backend: poppler pdftohtml -xml (coordinates + correct spacing)
# --------------------------------------------------------------------------


def extract_pdfhtml(path):
    """Parse `pdftohtml -xml` output: one <text> run per positioned fragment.

    poppler maps glyphs to Unicode itself, so this path avoids the two problems
    that plague raw PDF parsing: missing space characters and unmapped CID fonts.
    It also gives a real width for every run, which is what column detection and
    the paragraph merge rules need.
    """
    proc = subprocess.run(
        ["pdftohtml", "-xml", "-i", "-stdout", "-q", path],
        capture_output=True, text=True, timeout=240,
    )
    if proc.returncode != 0 or "<page" not in proc.stdout:
        raise RuntimeError(
            f"pdftohtml failed or produced nothing: {proc.stderr.strip()[:200]}"
        )
    xml = proc.stdout
    font_sizes = {}
    for match in re.finditer(r'<fontspec\s+id="(\d+)"[^>]*size="([\d.]+)"', xml):
        font_sizes[match.group(1)] = float(match.group(2))

    pages = []
    for page_no, page_match in enumerate(
        re.finditer(r"<page\b([^>]*)>(.*?)</page>", xml, re.S), start=1
    ):
        attrs, body = page_match.group(1), page_match.group(2)
        width = _attr(attrs, "width") or 612.0
        height = _attr(attrs, "height") or 792.0
        lines = []
        for text_match in re.finditer(r"<text\b([^>]*)>(.*?)</text>", body, re.S):
            tattrs, raw = text_match.group(1), text_match.group(2)
            text = norm_ws(_unescape_xml(raw))
            if not text:
                continue
            left = _attr(tattrs, "left") or 0.0
            top = _attr(tattrs, "top") or 0.0
            w = _attr(tattrs, "width") or 0.0
            h = _attr(tattrs, "height") or 10.0
            font_id = re.search(r'font="(\d+)"', tattrs)
            size = font_sizes.get(font_id.group(1), 10.0) if font_id else h
            lines.append(
                _line_record(text, left, top, left + w, top + h, size, len(lines))
            )
        pages.append(
            {
                "page": page_no,
                "width": width,
                "height": height,
                "gutter": None,
                "lines": lines,
                "chars": sum(len(line["text"]) for line in lines),
            }
        )
    return pages


def _attr(attrs, name):
    match = re.search(name + r'="([-\d.]+)"', attrs or "")
    return float(match.group(1)) if match else None


def _unescape_xml(text):
    return (text.replace("&lt;", "<").replace("&gt;", ">")
                .replace("&quot;", '"').replace("&apos;", "'")
                .replace("&amp;", "&"))


# --------------------------------------------------------------------------
# Backend: pure standard library (last resort, always available)
# --------------------------------------------------------------------------


def extract_purepdf(path):
    """Extract with the bundled stdlib-only PDF reader.

    This backend exists so that the skill still produces a text layer in a
    sandbox with no PDF libraries and no poppler. It is honest about quality: a
    low printable-character ratio raises instead of returning mojibake.
    """
    import purepdf

    pages = purepdf.extract_pages(path)
    text = "".join(
        line["text"] for page in pages for line in page.get("lines", [])
    )
    if not text.strip():
        raise RuntimeError("pure-python extractor returned no text")
    ratio = purepdf.printable_ratio(text)
    if ratio < 0.75:
        raise RuntimeError(f"pure-python output is not text (printable ratio {ratio:.2f})")
    return pages


# Backend: plain text / markdown input
# --------------------------------------------------------------------------


def extract_text_file(path):
    text = read_text(path)
    if not text.strip():
        raise RuntimeError("input text file is empty")
    lines = []
    top = 0.0
    for raw in text.split("\n"):
        raw = norm_ws(raw)
        if not raw:
            top += 12.0
            continue
        lines.append(_line_record(raw, 0.0, top, 612.0, top + 12.0, 10.0))
        top += 12.0
    return [
        {
            "page": 1,
            "width": 612.0,
            "height": 792.0,
            "lines": lines,
            "chars": sum(len(line["text"]) for line in lines),
        }
    ]


# pdfplumber goes first because its glyph geometry is what the reading-order
# repair and the table reconstruction need. PyMuPDF produces cleaner text on
# some scans, so it is the first fallback rather than the default.
BACKENDS = [
    ("pdftohtml", extract_pdfhtml),
    ("pdfplumber", extract_pdfplumber),
    ("fitz", extract_fitz),
    ("pypdf", extract_pypdf),
    ("pdftotext", extract_pdftotext),
    # Always available: no third-party package, no external binary.
    ("purepdf", extract_purepdf),
]


def run(source_path, prefer=None):
    suffix = os.path.splitext(source_path)[1].lower()
    attempts = []

    if suffix in TEXT_SUFFIXES:
        try:
            pages = extract_text_file(source_path)
            attempts.append({"backend": "text", "ok": True})
            return _finish(pages, "text", attempts, source_path)
        except Exception as exc:  # noqa: BLE001
            attempts.append({"backend": "text", "ok": False, "error": str(exc)})
            return _fail(source_path, attempts, str(exc))

    if not os.path.exists(source_path):
        return _fail(source_path, attempts, f"input file does not exist: {source_path}")

    ordered = BACKENDS
    forced = os.environ.get("EXTRACT_BACKENDS")
    if forced:
        # EXTRACT_BACKENDS=purepdf forces one backend, which is how the
        # dependency-free path is tested and how a deployment can pin behaviour.
        wanted = [name.strip() for name in forced.split(",") if name.strip()]
        ordered = [pair for pair in BACKENDS if pair[0] in wanted] or BACKENDS
    elif prefer:
        ordered = [pair for pair in BACKENDS if pair[0] == prefer] + [
            pair for pair in BACKENDS if pair[0] != prefer
        ]

    for name, backend in ordered:
        try:
            pages = backend(source_path)
        except Exception as exc:  # noqa: BLE001 - try the next backend
            attempts.append({"backend": name, "ok": False, "error": str(exc)[:300]})
            continue
        total = sum(page["chars"] for page in pages)
        attempts.append({"backend": name, "ok": True, "chars": total})
        if total > 0:
            return _finish(pages, name, attempts, source_path)

    return _fail(
        source_path,
        attempts,
        "no backend returned text; the PDF may be a scan without a text layer",
    )


def _finish(pages, backend, attempts, source_path):
    total_chars = sum(page["chars"] for page in pages)
    page_count = len(pages) or 1
    per_page = total_chars / page_count
    has_text_layer = per_page >= MIN_CHARS_PER_PAGE

    narrow = 0
    seen = 0
    for page in pages:
        width = page.get("width") or 612.0
        for line in page["lines"]:
            seen += 1
            if line["x1"] < width * 0.56:
                narrow += 1
    narrow_share = (narrow / seen) if seen else 0.0

    report = {
        "status": "ok",
        "source": os.path.abspath(source_path),
        "backend": backend,
        "attempts": attempts,
        "page_count": len(pages),
        "total_chars": total_chars,
        "chars_per_page": round(per_page, 1),
        "has_text_layer": has_text_layer,
        "narrow_line_share": round(narrow_share, 3),
        "layout_hint": "two_column_likely" if narrow_share >= 0.32 else "single_column_likely",
        "line_count": seen,
        "warnings": [],
    }
    if not has_text_layer:
        report["warnings"].append(
            "text layer is thin or absent: treat as a scan; OCR or an honest "
            "partial status is required before translating"
        )
    if any(page.get("geometry_estimated") for page in pages):
        report["warnings"].append(
            "line geometry was estimated by the stdlib reader; two-column order "
            "repair is approximate on this input"
        )
    if backend in {"pypdf", "pdftotext"}:
        report["warnings"].append(
            "backend returned no per-line coordinates; two-column reading order "
            "cannot be repaired on this input"
        )

    write_jsonl(work_path(PAGES_JSONL), pages)
    write_json(work_path(EXTRACTION_JSON), report)
    return report


def _fail(source_path, attempts, error):
    report = {
        "status": "failed",
        "source": os.path.abspath(source_path),
        "backend": None,
        "attempts": attempts,
        "page_count": 0,
        "total_chars": 0,
        "has_text_layer": False,
        "error": error,
        "warnings": ["no text could be extracted; do not invent page content"],
    }
    write_jsonl(work_path(PAGES_JSONL), [])
    write_json(work_path(EXTRACTION_JSON), report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Extract the case PDF text layer by page.")
    parser.add_argument("--input", required=True, help="path to the case PDF or text file")
    parser.add_argument("--prefer", default=None, help="prefer one backend by name")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = run(args.input, prefer=args.prefer)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"[extract] status={report['status']} backend={report['backend']} "
            f"pages={report['page_count']} chars={report['total_chars']} "
            f"text_layer={report['has_text_layer']} layout={report.get('layout_hint')}"
        )
    return 0 if report["status"] == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
