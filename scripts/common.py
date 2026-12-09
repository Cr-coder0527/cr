"""Shared helpers for the term-locked bilingual translation skill.

Pure standard library. No third-party import at module import time.
Every other script in scripts/ imports from here so that the regexes and the
output schemas stay identical across extraction, verification and emission.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata

# --------------------------------------------------------------------------
# Paths (overridable so the skill works outside /app too)
# --------------------------------------------------------------------------

WORK_DIR = os.environ.get("WORK_DIR", "/app/work")
INPUT_DIR = os.environ.get("INPUT_DIR", "/input")
OUTPUT_DIR = os.environ.get("OUTPUT_DIR", "/app/output")

PARAS_JSONL = "paras.jsonl"
TRANSLATIONS_JSONL = "translations.jsonl"
PAGES_JSONL = "pages.jsonl"
EXTRACTION_JSON = "extraction.json"
SEGMENTATION_JSON = "segmentation.json"
GLOSSARY_CSV = "glossary.csv"
VERIFICATION_JSON = "verification.json"
RESULT_JSON = "result.json"

# --------------------------------------------------------------------------
# Character classes
# --------------------------------------------------------------------------

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
GREEK = "αβγδεζηθικλμνξοπρστυφχψωΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ"

# --------------------------------------------------------------------------
# Gate regexes. These are the contract of the skill: every number, unit,
# citation marker and inline formula that survives translation is checked
# against the source paragraph.
# --------------------------------------------------------------------------

# Bare Arabic numerals, including decimals, signs, exponents and thousands
# separators. Deliberately digit-only: scientific Chinese keeps Arabic numerals,
# and spelled-out numbers ("two" -> "二") are not a fidelity signal.
NUM_RE = re.compile(
    r"(?<![\w.])[-+−]?\d{1,3}(?:,\d{3})+(?:\.\d+)?(?:[eE][-+]?\d+)?(?![\w])"
    r"|(?<![\w.])[-+−]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?(?![\w])"
)

# Measurement units that must not be lost or converted.
UNIT_RE = re.compile(
    r"(?<![\w])(?:"
    r"mg|kg|µg|ug|ng|pg|g|mol|mmol|µmol|umol|nmol|"
    r"mL|ml|µL|uL|L|dL|cL|"
    r"nm|µm|um|mm|cm|km|m|"
    r"ms|µs|us|ns|ps|s|min|h|hr|hrs|day|days|week|weeks|month|months|year|years|"
    r"K|°C|°F|kPa|MPa|Pa|GPa|bar|atm|mbar|Torr|"
    r"mM|µM|uM|nM|pM|M|mN|N|kN|"
    r"mg/mL|mg/kg|µg/mL|ug/mL|ng/mL|"
    r"Da|kDa|MDa|bp|kb|Mb|Gb|"
    r"Hz|kHz|MHz|GHz|THz|"
    r"V|mV|kV|A|mA|µA|W|kW|MW|mW|"
    r"J|kJ|MJ|cal|kcal|eV|keV|MeV|GeV|"
    r"rpm|g/L|mol/L|mM|µM|"
    r"wt%|vol%|mol%|at%|v/v|w/w|w/v"
    r")(?![\w])"
)

PERCENT_RE = re.compile(r"\d\s*[%％‰]")

# Citation markers: bracketed numeric refs and author-year refs.
CITE_BRACKET_RE = re.compile(r"\[\s*\d+(?:\s*[-–—,;]\s*\d+)*\s*\]")
CITE_AUTHOR_YEAR_RE = re.compile(
    r"\((?:[A-Z][A-Za-z'’\-]+(?:\s+(?:et\s+al\.?|and\s+[A-Z][A-Za-z'’\-]+))?"
    r"(?:,\s*)?(?:19|20)\d{2}[a-z]?(?:\s*[;,]\s*)?)+\)"
)
CITE_SUP_RE = re.compile(r"(?<![\w])\^\s*\{\s*\d+(?:\s*,\s*\d+)*\s*\}")

# In-text cross references that must survive verbatim in meaning.
FIGTAB_RE = re.compile(
    r"(?i)\b(?:fig(?:ure)?s?\.?|tab(?:le)?s?\.?|eq(?:uation)?s?\.?|"
    r"sec(?:tion)?s?\.?|appendix|algorithm|scheme|supplementary)\s*"
    r"(?:\(?\d+[A-Za-z]?(?:\.\d+)*\)?|[IVX]+)(?:\s*\(?[a-z]\)?)?"
)

# Math-ish tokens: TeX delimiters, sub/superscripts, Greek, operator runs.
MATH_DELIM_RE = re.compile(r"\$[^$]{1,200}\$|\$\$[^$]{1,500}\$\$")
GREEK_RE = re.compile("[" + GREEK + "]")
MATH_TOKEN_RE = re.compile(
    r"[A-Za-zα-ωΑ-Ω]\s*(?:_\{?[\w,]+\}?|\^\{?[\w,]+\}?)"
    r"|\\[A-Za-z]{2,12}"
    r"|[≤≥≈≠∝±×÷∑∏∫√∞∂∇∈∉⊂⊆∪∩→←↔⇒⇔]"
)

# Discourse and polarity markers. Translation must keep the polarity count
# and the hedge/claim strength, otherwise the scientific claim changes.
NEGATION_EN = re.compile(
    r"(?i)\b(?:not|no|none|never|neither|nor|without|cannot|can't|"
    r"fail(?:ed|s|ure)?|lack(?:s|ed)?|absence|absent|unable|"
    r"unlikely|insignificant|non-?significant|no\s+longer|rather than)\b"
)
NEGATION_ZH = re.compile(
    r"不|未|无|非|没|缺乏|未见|并未|不能|无法|并非|而非|没有|否"
)
HEDGE_EN = re.compile(
    r"(?i)\b(?:may|might|could|suggest(?:s|ed)?|appears?|seems?|"
    r"likely|probably|possibly|presumably|tend(?:s|ed)?\s+to|"
    r"we\s+assume|it\s+is\s+possible|approximately|roughly|about|"
    r"consistent\s+with|indicate(?:s|d)?|imply|implies)\b"
)
HEDGE_ZH = re.compile(
    r"可能|或许|也许|推测|提示|表明|表明可能|似乎|大约|大致|约|倾向于|"
    r"一致|意味着|暗示|假定|假设|估计"
)

# Whitespace-insensitive normalisation for exact containment checks.
WS_RE = re.compile(r"\s+")
# Compare numeric evidence independent of thousands separators.
DIGIT_GROUP_RE = re.compile(r"(?<=\d)[,\uFF0C](?=\d{3}\b)")


LIGATURES = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
    "\u00a0": " ",   # no-break space
    "\u2007": " ",   # figure space
    "\u202f": " ",   # narrow no-break space
    "\u00ad": "",    # soft hyphen
    "\u200b": "",    # zero-width space
    "\u200c": "",    # zero-width non-joiner
    "\ufeff": "",    # BOM
}

_LIG_RE = re.compile("|".join(re.escape(k) for k in LIGATURES))


def denormalize_ligatures(text: str) -> str:
    """Expand typographic ligatures and invisible characters.

    A PDF text layer routinely renders "fi" as U+FB01. Left as-is, the character
    is lost by every downstream model, so it is expanded before anything reads
    the text.
    """
    if not text:
        return ""
    return _LIG_RE.sub(lambda m: LIGATURES[m.group(0)], text)


def norm_ws(text: str) -> str:
    """Collapse all whitespace runs to a single space, strip ends."""
    if not text:
        return ""
    return WS_RE.sub(" ", denormalize_ligatures(text)).strip()


def norm_digits(text: str) -> str:
    """Full-width digits and separators to ASCII, drop thousands separators."""
    if not text:
        return ""
    table = {ord("０") + i: ord("0") + i for i in range(10)}
    table[ord("．")] = ord(".")
    table[ord("－")] = ord("-")
    table[ord("＋")] = ord("+")
    text = "".join(chr(table[ord(c)]) if ord(c) in table else c for c in text)
    text = DIGIT_GROUP_RE.sub("", text)
    return unicodedata.normalize("NFKC", text) if text else text


def tokens_match(a: str, b: str) -> bool:
    """True when two numeric tokens carry the same value modulo formatting."""
    da = norm_digits(a).replace("−", "-").replace(" ", "")
    db = norm_digits(b).replace("−", "-").replace(" ", "")
    if da == db:
        return True
    try:
        return abs(float(da) - float(db)) <= 1e-12 * max(1.0, abs(float(da)))
    except (TypeError, ValueError):
        return False


# --------------------------------------------------------------------------
# IO helpers
# --------------------------------------------------------------------------


def read_json(path: str, default=None):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default if default is None else default


def write_json(path: str, obj) -> None:
    ensure_parent(path)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(obj, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def read_jsonl(path: str):
    rows = []
    try:
        with open(path, "r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        return []
    return rows


def write_jsonl(path: str, rows) -> None:
    ensure_parent(path)
    with open(path, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def write_text(path: str, text: str) -> None:
    ensure_parent(path)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def ensure_parent(path: str) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)


def resolve(path: str, base: str = None) -> str:
    """Resolve a possibly relative path against base (default: cwd)."""
    if os.path.isabs(path):
        return path
    return os.path.join(base or os.getcwd(), path)


def work_path(*parts: str) -> str:
    return os.path.join(WORK_DIR, *parts)


def out_path(*parts: str) -> str:
    return os.path.join(OUTPUT_DIR, *parts)
