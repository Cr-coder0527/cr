#!/usr/bin/env python3
"""Stage 2 - repair reading order and cut the document into addressable paragraphs.

This is the part a base agent skips. It turns a page dump into an ordered list of
paragraphs that each carry a stable id, a page anchor and a structural role, so
that every translation can be traced back to a real location.

Steps
-----
1. Running header / footer removal  (cross-page repetition + bare page numbers)
2. Two-column reading-order repair   (band the page at full-width lines, then
   emit the left column before the right column inside each band)
3. Row grouping and table blocks     (cells on one visual line stay together)
4. Paragraph reconstruction          (vertical gap, indentation, hyphen de-join)
5. Role classification               (title / section_heading / caption /
   table_header / table_row / body / reference / footnote / figure_text)
6. Stable paragraph ids in reading order

Writes WORK_DIR/paras.jsonl and WORK_DIR/segmentation.json.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import (  # noqa: E402
    PAGES_JSONL,
    PARAS_JSONL,
    SEGMENTATION_JSON,
    norm_ws,
    read_jsonl,
    work_path,
    write_json,
    write_jsonl,
)

# Fractions of the page height that count as the running-header / footer band.
HEADER_BAND = 0.085
FOOTER_BAND = 0.915
# A repeated line must appear on at least this many pages to be a running head.
MIN_REPEAT_PAGES = 3
# Lines wider than this share of the text width are treated as full width.
FULL_WIDTH_SHARE = 0.72
# Lines whose tops differ by at most this many points share one visual row.
ROW_MERGE_POINTS = 1.4
# A table block needs at least this many rows of this many cells.
TABLE_MIN_ROWS = 3
TABLE_MIN_CELLS = 3

HEADING_WORDS = (
    "abstract",
    "introduction",
    "background",
    "related work",
    "related works",
    "methods",
    "method",
    "materials and methods",
    "materials & methods",
    "methodology",
    "approach",
    "experiments",
    "experimental setup",
    "results",
    "results and discussion",
    "discussion",
    "conclusion",
    "conclusions",
    "summary",
    "limitations",
    "future work",
    "acknowledgements",
    "acknowledgments",
    "references",
    "bibliography",
    "appendix",
    "supplementary information",
)

SECTION_NUM_RE = re.compile(r"^\s*(\d+(?:\.\d+){0,3})\.?\s+\S")

# An equation number on its own line: (1), (12a).
EQ_NUMBER_RE = re.compile(r"^\(\s*\d{1,3}[a-z]?\s*\)$")
# Signals that a short line is mathematics rather than prose.
MATHY_RE = re.compile(r"[=∑∏∫√±≤≥≠∂∇∞]|\^|_\{")
MATH_OPERATOR_RE = re.compile(r"[=+\-−×·/|<>→←]")
# A bare number, percentage or compact measurement: a table cell, not prose.
NUMERIC_CELL_RE = re.compile(r"^[+\-−]?[\d.,%]+$")
# A glyph that the extractor could not map to a character (PDF CID artefact).
CID_RE = re.compile(r"\(cid:\d+\)")
# Page-1 author block hints.
BYLINE_HINT_RE = re.compile(
    r"@|University|Universit|Institute|Department|Laborator|College|School of|"
    r"Research|Inc\.|Ltd|Corporation|Google|Microsoft|OpenAI|Meta |DeepMind|"
    r"Academy|Hospital|Center for",
    re.IGNORECASE,
)
NAME_TOKEN_RE = re.compile(r"^[A-Z][A-Za-z\-'\.]*$")
CAPTION_RE = re.compile(
    r"^\s*(?:fig(?:ure)?s?\.?|tab(?:le)?s?\.?|scheme|algorithm|chart|plate)"
    r"\s*[0-9]+[A-Za-z]?\s*[.:|\-–—]?\s*\S",
    re.IGNORECASE,
)
REF_ENTRY_RE = re.compile(r"^\s*(?:\[\d{1,3}\]|\d{1,3}\.\s)")
YEAR_RE = re.compile(r"(?:19|20)\d{2}")
PAGE_NUMBER_RE = re.compile(
    r"^\s*(?:page\s*)?[-–—]?\s*\d{1,4}\s*[-–—]?\s*$"
    r"|^\s*[ivxlc]{1,6}\s*$",
    re.IGNORECASE,
)

# Compound prefixes that legitimately keep their hyphen at a line break.
HYPHEN_KEEP = {
    "self", "non", "pre", "post", "multi", "cross", "anti", "co", "re", "semi",
    "sub", "inter", "intra", "ultra", "meta", "quasi", "well", "high", "low",
    "long", "short", "large", "small", "real", "in", "out", "up", "down", "on",
    "off", "end", "mid", "micro", "macro", "nano", "bio", "chemo", "immuno",
    "electro", "photo", "thermo", "hydro", "deep", "few", "zero", "one", "two",
}


# --------------------------------------------------------------------------
# Step 1: running header / footer removal
# --------------------------------------------------------------------------


def _band(key, page):
    height = page.get("height") or 792.0
    if key["top"] <= height * HEADER_BAND:
        return "header"
    if key["bottom"] >= height * FOOTER_BAND:
        return "footer"
    return "body"


def drop_running_lines(pages):
    """Return (kept_pages, dropped) where dropped lists every removed line."""
    occurrences = {}
    for page in pages:
        for line in page["lines"]:
            band = _band(line, page)
            if band == "body":
                continue
            key = norm_ws(line["text"]).lower()
            if not key:
                continue
            occurrences.setdefault((band, key), set()).add(page["page"])

    repeated = {
        key for key, pages_seen in occurrences.items() if len(pages_seen) >= MIN_REPEAT_PAGES
    }

    dropped = []
    kept_pages = []
    for page in pages:
        kept = []
        for line in page["lines"]:
            text = norm_ws(line["text"])
            band = _band(line, page)
            reason = None
            if PAGE_NUMBER_RE.match(text):
                reason = "page_number"
            elif band != "body" and (band, text.lower()) in repeated:
                reason = f"running_{band}"
            if reason:
                dropped.append(
                    {"page": page["page"], "text": text[:160], "reason": reason}
                )
                continue
            kept.append(line)
        kept_pages.append({**page, "lines": kept})
    return kept_pages, dropped


# --------------------------------------------------------------------------
# Step 2: two-column reading-order repair
# --------------------------------------------------------------------------


def column_bounds(page):
    """Estimate (left_edge, right_edge, midline) of the text block."""
    lines = page["lines"]
    gutter = page.get("gutter")
    if gutter is not None and lines:
        left = min(line["x0"] for line in lines)
        right = max(line["x1"] for line in lines)
        return left, right, gutter
    if not lines:
        width = page.get("width") or 612.0
        return 0.0, width, width / 2.0
    left = min(line["x0"] for line in lines)
    right = max(line["x1"] for line in lines)
    return left, right, (left + right) / 2.0


def is_full_width(line, left, right, midline):
    span = max(1.0, right - left)
    width = line["x1"] - line["x0"]
    if width < span * FULL_WIDTH_SHARE:
        # A short line that still straddles the gutter counts as full width.
        return line["x0"] < midline - span * 0.05 and line["x1"] > midline + span * 0.05
    return True


def detect_two_column(page):
    """Decide the reading order for a page.

    When the extractor measured a gutter, that measurement is authoritative: the
    glyph occupancy is stronger evidence than a ratio of line edges, and a page
    dominated by a figure still has a real two-column body.
    """
    lines = page["lines"]
    if len(lines) < 6:
        return False

    gutter = page.get("gutter")
    if gutter is not None:
        left_only = sum(1 for line in lines if line["x1"] <= gutter)
        right_only = sum(1 for line in lines if line["x0"] >= gutter)
        return left_only >= 3 and right_only >= 3

    left, right, midline = column_bounds(page)
    span = max(1.0, right - left)
    left_only = 0
    right_only = 0
    for line in lines:
        if line["x1"] <= midline + span * 0.04:
            left_only += 1
        elif line["x0"] >= midline - span * 0.04:
            right_only += 1
    if left_only < 4 or right_only < 4:
        return False
    share = max(left_only, right_only) / len(lines)
    return share >= 0.45


def order_page(page):
    """Return the page's lines in corrected reading order."""
    lines = list(page["lines"])
    if not lines:
        return []
    if not detect_two_column(page):
        return sorted(lines, key=lambda item: (item["top"], item["x0"]))

    left, right, midline = column_bounds(page)
    span = max(1.0, right - left)
    spanning = [line for line in lines if is_full_width(line, left, right, midline)]
    spanning.sort(key=lambda item: item["top"])
    anchored = [line for line in lines if not is_full_width(line, left, right, midline)]

    ordered = []
    cursor = -1e9
    for anchor in spanning:
        band = [line for line in anchored if cursor <= line["top"] < anchor["top"]]
        ordered.extend(_band_order(band, midline))
        ordered.append(anchor)
        cursor = anchor["top"]
    tail = [line for line in anchored if line["top"] >= cursor]
    ordered.extend(_band_order(tail, midline))
    return ordered


def _band_order(band, midline):
    left_col = sorted(
        [line for line in band if line["x1"] <= midline + 6],
        key=lambda item: (item["top"], item["x0"]),
    )
    right_col = sorted(
        [line for line in band if line["x0"] >= midline - 6],
        key=lambda item: (item["top"], item["x0"]),
    )
    straddling = [line for line in band if line not in left_col and line not in right_col]
    straddling.sort(key=lambda item: (item["top"], item["x0"]))
    return left_col + right_col + straddling


# --------------------------------------------------------------------------
# Step 3: rows and table blocks
# --------------------------------------------------------------------------


def group_rows(ordered_lines):
    """Group already-ordered lines into visual rows (same baseline, same column).

    Grouping runs over the ordered sequence rather than re-sorting by `top`, so
    the left-column-before-right-column order established by order_page is never
    destroyed by a one-point baseline jitter between the two columns.
    """
    rows = []
    for line in ordered_lines:
        same_row = False
        if rows:
            last = rows[-1][-1]
            last_row = last.get("row")
            if last_row is not None and line.get("row") is not None:
                # The extractor already told us which visual row each line came
                # from; trust it rather than re-deriving geometry.
                same_row = line["row"] == last_row
            else:
                same_row = abs(line["top"] - last["top"]) <= ROW_MERGE_POINTS
        if rows and same_row:
            rows[-1].append(line)
        else:
            rows.append([line])
    for row in rows:
        row.sort(key=lambda item: item["x0"])
    return rows


def find_table_runs(rows):
    """Index ranges of consecutive multi-cell rows that form a table block."""
    rich = [len(row) >= TABLE_MIN_CELLS for row in rows]
    runs = []
    index = 0
    while index < len(rows):
        if not rich[index]:
            index += 1
            continue
        end = index
        while end + 1 < len(rows) and rich[end + 1]:
            end += 1
        if end - index + 1 >= TABLE_MIN_ROWS:
            runs.append((index, end))
        index = end + 1
    return runs


# --------------------------------------------------------------------------
# Step 4 + 5: paragraphs and roles
# --------------------------------------------------------------------------


def weighted_body_size(pages):
    """Font size that carries the most characters.

    A plain median over lines is skewed by tables and figure labels, which are
    numerous but short. Weighting by characters recovers the prose size.
    """
    weights = {}
    for page in pages:
        for line in page["lines"]:
            size = round(line.get("size") or 0.0, 1)
            if size <= 0:
                continue
            weights[size] = weights.get(size, 0) + len(line.get("text") or "")
    if not weights:
        return 10.0
    return max(weights.items(), key=lambda item: item[1])[0]


def _ends_sentence(text):
    return bool(re.search(r"[.!?。！？:：；;]\s*$", text))


def _is_equation(text):
    """True for a line of mathematics or a bare equation number."""
    stripped = text.strip()
    if not stripped:
        return False
    if EQ_NUMBER_RE.match(stripped):
        return True
    words = stripped.split()
    if len(words) > 14:
        return False
    if CID_RE.search(stripped):
        return True
    letters = sum(1 for ch in stripped if ch.isalpha())
    symbols = sum(1 for ch in stripped if not ch.isalpha() and not ch.isspace())
    # No letters at all and at least two symbols: an operator fragment such as
    # "· −" or "| | | |" that a typesetter emitted as its own run.
    if letters == 0 and len(stripped) >= 2 and symbols >= 1:
        return True
    if (
        len(stripped) >= 4
        and symbols / max(1, len(stripped)) > 0.22
        and MATH_OPERATOR_RE.search(stripped)
    ):
        return True
    if MATHY_RE.search(stripped) and len(words) <= 10 and not stripped.endswith("."):
        return True
    return False


def _is_table_cell(text):
    """True for a compact numeric or measured value, which belongs to a table."""
    stripped = text.strip()
    if not stripped or len(stripped) > 18:
        return False
    if NUMERIC_CELL_RE.match(stripped.replace(" ", "")):
        return True
    return len(stripped.split()) == 1 and bool(re.search(r"\d", stripped)) and len(stripped) <= 12


def _is_byline(text):
    """True for an author / affiliation / contact line on the first page."""
    stripped = text.strip()
    if not stripped or len(stripped) > 160:
        return False
    if BYLINE_HINT_RE.search(stripped):
        return True
    words = stripped.split()
    if not (1 <= len(words) <= 8):
        return False
    if any(ch.isdigit() for ch in stripped):
        return False
    # A name list: every token is capitalised (initials and suffixes allowed).
    tokens = [w.strip(".,;").strip("\u2217*") for w in words]
    tokens = [t for t in tokens if t]
    return bool(tokens) and all(NAME_TOKEN_RE.match(t) for t in tokens)


def _is_heading_text(text):
    stripped = text.strip()
    if len(stripped) > 140:
        return False
    lowered = stripped.lower().rstrip(" :")
    if lowered in HEADING_WORDS:
        return True
    if SECTION_NUM_RE.match(stripped) and len(stripped) < 110:
        return not _ends_sentence(stripped) or stripped.rstrip().endswith(":")
    return False


def block_left_edge(rows):
    """Char-weighted left edge of the text block on one page."""
    pairs = []
    for row in rows:
        if not row:
            continue
        pairs.append((row[0]["x0"], len(" ".join(item["text"] for item in row))))
    if not pairs:
        return 0.0
    buckets = {}
    for value, weight in pairs:
        key = round(value / 2.0) * 2.0
        buckets[key] = buckets.get(key, 0) + weight
    return max(buckets.items(), key=lambda item: item[1])[0]


def build_paragraphs(lines, block_left=None, lenient=False):
    """Merge consecutive lines into paragraph records."""
    paragraphs = []
    current = None

    def flush():
        nonlocal current
        if current and current["lines"]:
            paragraphs.append(current)
        current = None

    for index, line in enumerate(lines):
        text = norm_ws(line["text"])
        if not text:
            continue
        # A lone glyph left over from a margin stamp or a figure label is not a
        # translatable paragraph; keeping it would inflate the paragraph count.
        if len(text) <= 2 and not re.search(r"\d", text):
            continue
        prev = lines[index - 1] if index else None

        starts_new = current is None
        if not starts_new and prev is not None:
            gap = line["top"] - prev["bottom"]
            body_size = current["size"] or 10.0
            # With estimated geometry the baseline and right edge are guesses, so
            # the tight rules below would shatter one paragraph into many. Only a
            # clear vertical break is trusted in that mode.
            if gap > body_size * 0.62:
                starts_new = True
            if line["x0"] - current["x0"] > body_size * 0.9 and gap > body_size * 0.12:
                starts_new = True
            if _ends_sentence(current["text"]) and gap > body_size * 0.30:
                starts_new = True
            if _is_heading_text(current["text"]) and len(current["text"]) < 120:
                starts_new = True
            if abs((line["size"] or 0) - body_size) > body_size * 0.22:
                starts_new = True
            # Every numbered reference entry starts a new paragraph even when
            # the list is set with no extra leading between entries.
            if REF_ENTRY_RE.match(text):
                starts_new = True
            # Hard anti-column-merge guard: two lines that do not overlap
            # horizontally belong to different columns, never to one prose
            # paragraph. Comparing x origins instead would break justified text
            # wherever a line is indented.
            cur_width = current["x1"] - current["x0"]
            line_width = line["x1"] - line["x0"]
            shorter = min(cur_width, line_width)
            overlap = min(current["x1"], line["x1"]) - max(current["x0"], line["x0"])
            if not lenient and shorter > 1.0 and overlap < shorter * 0.30:
                starts_new = True

        if starts_new:
            flush()
            current = {
                "text": text,
                "x0": line["x0"],
                "x1": line["x1"],
                "top": line["top"],
                "bottom": line["bottom"],
                "size": line["size"],
                "lines": [text],
            }
        else:
            current["text"] = _join_lines(current["text"], text)
            current["lines"].append(text)
            current["x1"] = max(current["x1"], line["x1"])
            current["bottom"] = max(current["bottom"], line["bottom"])
            current["x0"] = min(current["x0"], line["x0"])

    flush()
    return paragraphs


def _join_lines(previous, nxt):
    if previous.endswith("-") and re.search(r"[A-Za-z]-$", previous):
        stem = previous[:-1]
        last_word = re.split(r"[\s(]", stem)[-1].lower()
        if last_word in HYPHEN_KEEP:
            return previous + nxt.lstrip()
        return stem + nxt.lstrip()
    return previous + " " + nxt.lstrip()


def classify_role(paragraph, page_number, page_height, body_size,
                   in_references=False, page1_preamble=False):
    text = paragraph["text"].strip()
    size = paragraph["size"] or body_size

    if page_number == 1 and size >= body_size * 1.35 and len(text) < 300:
        return "title"
    if _is_heading_text(text):
        return "section_heading"
    # Mathematics is a structural element: it must never be treated as prose,
    # translated, or used as a note anchor.
    if _is_equation(text):
        return "equation_number" if EQ_NUMBER_RE.match(text) else "equation"
    if _is_table_cell(text):
        return "table_cell"
    # Author / affiliation / contact block sits before the first heading on page 1.
    if page1_preamble and _is_byline(text):
        return "byline"
    if CAPTION_RE.match(text) and len(text) < 600:
        return "caption"
    # Inside the bibliography the font is small and a single entry often runs
    # over several lines, so section context is the reliable signal there.
    if in_references:
        return "reference"
    if REF_ENTRY_RE.match(text) and YEAR_RE.search(text) and len(text) < 900:
        return "reference"
    short_label = len(text.split()) <= 3 and not _ends_sentence(text)
    threshold = body_size * (0.90 if short_label else 0.82)
    if size < threshold:
        # Small type is either a footnote at the foot of the page or a label
        # living inside a figure.
        if paragraph["top"] > page_height * 0.78 and not short_label:
            return "footnote"
        return "figure_text"
    return "body"




# --------------------------------------------------------------------------
# Post-passes: stitch maths runs and recover space-joined table rows
# --------------------------------------------------------------------------

NUMBER_TOKEN_RE = re.compile(r"\d")


def _letters_ratio(text):
    letters = sum(1 for ch in text if ch.isalpha())
    return letters / max(1, len(text))


MATH_WORDS = {"max", "min", "log", "exp", "sup", "inf", "lim", "arg", "det",
              "argmax", "argmin", "s.t.", "st"}


def _math_like(row):
    """A short, non-sentence fragment that belongs with the surrounding maths."""
    if row["role"] in ("equation", "equation_number"):
        return True
    if row["role"] != "body":
        return False
    text = row["text"]
    if text.strip().lower().rstrip(".") in MATH_WORDS:
        return True
    if len(text) > 60 or _ends_sentence(text):
        return False
    words = text.split()
    if len(words) > 6:
        return False
    return _letters_ratio(text) < 0.70


def merge_math_runs(rows):
    """Join consecutive maths fragments into one equation block.

    A displayed equation is usually emitted as several text runs (numerator,
    denominator, subscripts, the tag "(12)"). Left alone they become a swarm of
    three-character "paragraphs" that no downstream step can use.
    """
    out = []
    index = 0
    while index < len(rows):
        row = rows[index]
        if not _math_like(row):
            out.append(row)
            index += 1
            continue
        run = [row]
        j = index + 1
        while j < len(rows) and _math_like(rows[j]) and rows[j]["page"] == row["page"]:
            run.append(rows[j])
            j += 1
        if len(run) >= 2:
            merged = dict(run[0])
            merged["role"] = "equation"
            merged["text"] = " ".join(r["text"] for r in run)
            merged["char_count"] = len(merged["text"])
            merged["line_count"] = sum(r.get("line_count") or 1 for r in run)
            merged["bottom"] = max(r["bottom"] for r in run)
            out.append(merged)
        else:
            out.append(row)
        index = j
    return out


def mark_numeric_table_rows(rows, min_rows=3):
    """Flag space-joined table rows on pages that are clearly tabular.

    Some PDFs emit a whole table row as one text run with single spaces between
    cells, so the cell geometry is gone. Such rows are number-dense and very
    short; a page carrying several of them is a table, not prose.
    """
    by_page = {}
    for row in rows:
        by_page.setdefault(row["page"], []).append(row)

    for page, page_rows in by_page.items():
        dense = []
        for row in page_rows:
            if row["role"] != "body":
                continue
            text = row["text"]
            numbers = len(NUMBER_TOKEN_RE.findall(text))
            if numbers >= 2 and len(text) <= 70 and len(text.split()) <= 10:
                dense.append(row)
        if len(dense) >= min_rows:
            for row in dense:
                row["role"] = "table_row"
            # Column headers and label cells carry no numbers, so the density
            # test above misses them. On a page already proven tabular, a short
            # non-sentence run is a cell, not prose.
            for row in page_rows:
                if row["role"] != "body":
                    continue
                text = row["text"]
                if len(text) > 60 or _ends_sentence(text):
                    continue
                if len(text.split()) > 6 or text.isupper():
                    continue
                if _is_heading_text(text):
                    continue
                row["role"] = "table_row"
    return rows


def renumber(rows):
    for position, row in enumerate(rows, start=1):
        row["pid"] = f"p{position:04d}"
        row["order"] = position
    return rows


# --------------------------------------------------------------------------
# Driver
# --------------------------------------------------------------------------


def run(pages_path=None):
    pages_path = pages_path or work_path(PAGES_JSONL)
    pages = read_jsonl(pages_path)
    if not pages:
        report = {
            "status": "failed",
            "error": "no pages.jsonl rows; run extract.py first",
            "paragraph_count": 0,
        }
        write_jsonl(work_path(PARAS_JSONL), [])
        write_json(work_path(SEGMENTATION_JSON), report)
        return report

    kept_pages, dropped = drop_running_lines(pages)
    body_size = weighted_body_size(kept_pages)

    rows_out = []
    two_column_pages = 0
    table_blocks = 0
    order = 0
    seen_title = False

    in_references = False
    page1_preamble = True

    def emit(paragraph, page_number, height):
        nonlocal order, seen_title, in_references, page1_preamble
        role = classify_role(
            paragraph, page_number, height, body_size, in_references,
            page1_preamble,
        )
        if page_number == 1 and role == "section_heading":
            page1_preamble = False
        if role == "section_heading":
            head = paragraph["text"].strip().lower().rstrip(" :")
            if head.startswith("references") or head.startswith("bibliography"):
                in_references = True
            elif SECTION_NUM_RE.match(paragraph["text"]):
                in_references = False
        if role == "title":
            if seen_title:
                role = "section_heading"
            else:
                seen_title = True
        order += 1
        rows_out.append(
            {
                "pid": f"p{order:04d}",
                "order": order,
                "page": page_number,
                "role": role,
                "text": paragraph["text"],
                "char_count": len(paragraph["text"]),
                "line_count": len(paragraph["lines"]),
                "x0": round(paragraph["x0"], 2),
                "x1": round(paragraph["x1"], 2),
                "top": round(paragraph["top"], 2),
                "bottom": round(paragraph["bottom"], 2),
                "font_size": round(paragraph["size"] or body_size, 2),
            }
        )

    # An experiment worth recording: relaxing the paragraph rules when the
    # geometry is estimated (the stdlib backend) cut tiny fragments from 0.175 to
    # 0.06 — but it also merged the two columns of every CVF page into 4,000
    # character blocks, because the estimated right edge makes every cross-column
    # line look contiguous. A fragment is an annoyance; merged columns are wrong
    # output, so the strict rules stay on for every backend.
    lenient = False

    for page in kept_pages:
        if detect_two_column(page):
            two_column_pages += 1
        height = page.get("height") or 792.0
        ordered = order_page(page)
        rows = group_rows(ordered)
        page_left = block_left_edge(rows)
        table_runs = find_table_runs(rows)
        table_blocks += len(table_runs)

        # Consecutive non-table rows are buffered and merged into paragraphs, so
        # a paragraph that spans several visual lines is never cut per line.
        buffer = []

        def flush_buffer():
            if not buffer:
                return
            for paragraph in build_paragraphs(list(buffer), page_left, lenient):
                emit(paragraph, page["page"], height)
            buffer.clear()

        index = 0
        run_starts = dict(table_runs)
        while index < len(rows):
            if index in run_starts:
                flush_buffer()
                end = run_starts[index]
                for row_no, row in enumerate(rows[index : end + 1]):
                    cells = [norm_ws(cell["text"]) for cell in row]
                    if not any(cells):
                        continue
                    order += 1
                    rows_out.append(
                        {
                            "pid": f"p{order:04d}",
                            "order": order,
                            "page": page["page"],
                            "role": "table_header" if row_no == 0 else "table_row",
                            "text": " | ".join(cells),
                            "cells": cells,
                            "char_count": len(" | ".join(cells)),
                            "line_count": len(row),
                            "x0": round(min(c["x0"] for c in row), 2),
                            "x1": round(max(c["x1"] for c in row), 2),
                            "top": round(min(c["top"] for c in row), 2),
                            "bottom": round(max(c["bottom"] for c in row), 2),
                            "font_size": round(max(c["size"] for c in row), 2),
                        }
                    )
                index = end + 1
                continue
            buffer.extend(rows[index])
            index += 1
        flush_buffer()

    # Stitch maths fragments, recover space-joined table rows, then re-id.
    rows_out = merge_math_runs(rows_out)
    rows_out = mark_numeric_table_rows(rows_out)
    rows_out = renumber(rows_out)

    counts = {}
    for row in rows_out:
        counts[row["role"]] = counts.get(row["role"], 0) + 1

    # A backend without font sizes (the dependency-free one) cannot detect a
    # title by type size. Fall back to position: the first block on page 1.
    if not counts.get("title"):
        for row in rows_out:
            if row["page"] == 1 and row["role"] == "body" and row["char_count"] < 300:
                row["role"] = "title"
                counts["title"] = 1
                counts["body"] = max(0, counts.get("body", 1) - 1)
                break

    report = {
        "status": "ok",
        "paragraph_count": len(rows_out),
        "char_count": sum(row["char_count"] for row in rows_out),
        "page_count": len(kept_pages),
        "two_column_pages": two_column_pages,
        "table_blocks": table_blocks,
        "body_font_size": round(body_size, 2),
        "role_counts": counts,
        "dropped_line_count": len(dropped),
        "dropped_lines": dropped[:200],
        "warnings": [],
    }
    if two_column_pages:
        report["warnings"].append(
            f"{two_column_pages} page(s) looked two-column and were re-ordered "
            "left-column-first inside each full-width band"
        )
    if not rows_out:
        report["warnings"].append("no paragraphs were produced; check the text layer")
    if counts.get("figure_text"):
        report["warnings"].append(
            f"{counts['figure_text']} small-type fragment(s) look like labels inside "
            "figures; they are reported as structural elements, not prose"
        )

    write_jsonl(work_path(PARAS_JSONL), rows_out)
    write_json(work_path(SEGMENTATION_JSON), report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Repair reading order and cut paragraphs.")
    parser.add_argument("--pages", default=None, help="override pages.jsonl path")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = run(args.pages)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"[segment] status={report['status']} paragraphs={report['paragraph_count']} "
            f"pages={report.get('page_count')} two_col_pages={report.get('two_column_pages')} "
            f"tables={report.get('table_blocks')} dropped_lines={report.get('dropped_line_count')} "
            f"roles={report.get('role_counts')}"
        )
    return 0 if report["status"] == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
