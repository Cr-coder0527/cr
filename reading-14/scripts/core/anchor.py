"""Evidence anchoring: prove that a claimed quotation really is in the paper.

Every one of these skills has to answer the same question from a reviewer:
*where in the source does this claim come from?* A page number is not enough — a
model can attach a plausible page to an invented sentence. The rule this module
enforces is stricter and checkable:

    a quotation attached to paragraph ``pid`` must be a literal substring of
    that paragraph's text, after whitespace and ligature normalisation.

That single rule catches the failure that matters most in reading and writing
tasks: a fluent claim with a confident-looking citation that the paper never
made.
"""

from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import (  # noqa: E402
    PARAS_JSONL,
    denormalize_ligatures,
    norm_ws,
    read_jsonl,
    work_path,
)

# Hyphenation left by a line break ("informa- tion") is normalised away so that a
# quote copied from a PDF text layer still matches.
LINEBREAK_HYPHEN_RE = re.compile(r"(\w)-\s+(\w)")
PUNCT_MAP = {
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "-", "\u2212": "-", "\u00a0": " ",
}


def norm_quote(text: str) -> str:
    """Normalise text for literal containment checks.

    Lowercases, expands ligatures, drops line-break hyphenation, folds curly
    quotes and dashes, and collapses all whitespace to single spaces.
    """
    if not text:
        return ""
    text = denormalize_ligatures(text)
    text = "".join(PUNCT_MAP.get(ch, ch) for ch in text)
    text = LINEBREAK_HYPHEN_RE.sub(r"\1\2", text)
    text = text.lower()
    text = re.sub(r"\s+", " ", text)
    return text.strip()


class AnchorIndex:
    """Lookup structure over the paragraph model."""

    def __init__(self, paras):
        self.paras = paras
        self.by_pid = {row["pid"]: row for row in paras if row.get("pid")}
        self.norm = {
            pid: norm_quote(row.get("text") or "") for pid, row in self.by_pid.items()
        }

    @classmethod
    def load(cls, path=None):
        return cls(read_jsonl(path or work_path(PARAS_JSONL)))

    def page(self, pid):
        row = self.by_pid.get(pid)
        return row.get("page") if row else None

    def text(self, pid):
        row = self.by_pid.get(pid)
        return (row.get("text") if row else "") or ""

    def contains(self, pid, quote, min_chars=12):
        """Is `quote` a literal substring of the paragraph's normalised text?"""
        needle = norm_quote(quote)
        if len(needle) < min_chars:
            return False, "quote is too short to be evidence"
        hay = self.norm.get(pid)
        if hay is None:
            return False, f"pid {pid} does not exist in the paragraph model"
        if needle in hay:
            return True, ""
        return False, "quote is not a literal substring of the cited paragraph"

    def locate(self, quote, min_chars=12):
        """Find which paragraphs literally contain this quote."""
        needle = norm_quote(quote)
        if len(needle) < min_chars:
            return []
        return [pid for pid, hay in self.norm.items() if needle in hay]

    def best_pid(self, quote, prefer=None, min_chars=12):
        """Return (pid, ok) for a quote, preferring an already-chosen pid."""
        if prefer and self.contains(prefer, quote, min_chars)[0]:
            return prefer, True
        hits = self.locate(quote, min_chars)
        if hits:
            return hits[0], True
        return prefer, False


def check_evidence(index, pid, quote, require=True):
    """Return a list of issue dicts for one (pid, quote) pair."""
    if not quote:
        if require:
            return [
                {
                    "gate": "evidence_missing",
                    "severity": "blocker",
                    "detail": f"{pid}: no evidence quote attached",
                }
            ]
        return []
    ok, reason = index.contains(pid, quote)
    if ok:
        return []
    return [
        {
            "gate": "evidence_not_literal",
            "severity": "blocker",
            "detail": f"{pid}: {reason}: {quote[:80]!r}",
        }
    ]


def coverage(index, pids):
    """Share of the given pids that exist in the model."""
    pids = [p for p in pids if p]
    if not pids:
        return 0.0
    present = sum(1 for pid in pids if pid in index.by_pid)
    return present / float(len(pids))


def summarize(issues):
    """Group issues by gate and severity."""
    by_gate = {}
    by_severity = {}
    for issue in issues:
        gate = issue.get("gate", "unknown")
        severity = issue.get("severity", "minor")
        by_gate.setdefault(gate, {})
        by_gate[gate][severity] = by_gate[gate].get(severity, 0) + 1
        by_severity[severity] = by_severity.get(severity, 0) + 1
    return by_gate, by_severity
