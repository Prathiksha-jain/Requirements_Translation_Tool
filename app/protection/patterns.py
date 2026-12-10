"""Explicit recognizers and priorities; no I/O or language-model dependencies."""
import re
from dataclasses import dataclass

from app.protection.models import ProtectionCategory as Category

# ASCII token boundaries allow adjacent CJK/Hindi prose without normalization.
LEFT = r"(?<![A-Za-z0-9_])"
RIGHT = r"(?![A-Za-z0-9_])"
NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
SPACE = r"[^\S\r\n]*"

# Case-sensitive engineering symbols. Add new symbols here, not in a giant regex.
TIME_UNITS = ("ns", "µs", "μs", "us", "ms", "s", "min", "h", "seconds", "second")
UNITS = TIME_UNITS + (
    "km/h", "m/s²", "m/s", "rpm", "rad/s",
    "mV", "kV", "V", "µA", "μA", "mA", "A", "Ah", "mAh",
    "mW", "kW", "W", "Wh", "kWh", "Ω", "kΩ", "MΩ",
    "°C", "°F", "°", "rad", "K", "Pa", "kPa", "MPa", "bar",
    "Nm", "N", "kg", "mg", "g",
    "B", "kB", "KB", "MB", "GB", "KiB", "MiB", "GiB",
    "Hz", "kHz", "MHz", "GHz", "mm", "cm", "m", "km",
    "µm", "μm", "L", "mL",
)
UNIT = "(?:" + "|".join(re.escape(u) for u in sorted(UNITS, key=lambda u: (-len(u), u))) + ")"
VALUE = rf"(?>{NUMBER}(?:{SPACE}(?:{UNIT}|%))?)"
NUM_LEFT = r"(?<![A-Za-z0-9_.,])"
NUM_RIGHT = r"(?![A-Za-z0-9_]|[.,][0-9]|/)"
NUMBER_UNIT = re.compile(NUM_LEFT + NUMBER + SPACE + rf"(?P<unit>{UNIT})" + RIGHT)
CODE_ID = r"(?:[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+|[A-Z][A-Z0-9]*)"
CODE_VALUE = rf"(?:0[xX][0-9A-Fa-f]+|{NUMBER}(?:{SPACE}(?:{UNIT}|%))?|{CODE_ID})"

CANONICAL_PLACEHOLDER = re.compile(r"__IAST_P[0-9]{4}__")
# This namespace is intentionally reserved broadly; never guess repairs.
PLACEHOLDER_LIKE = re.compile(r"_*IAST[\s_-]*(?:P|ID|TIME|VALUE|DTC|EXPR)[\s_-]*[A-Za-z0-9]*_*", re.IGNORECASE)


@dataclass(frozen=True)
class Recognizer:
    category: Category
    priority: int
    pattern: re.Pattern[str]


RECOGNIZERS = (
    Recognizer(Category.CODE_EXPRESSION, 5, re.compile(
        LEFT + CODE_ID + r"[ \t]*(?:==|!=|>=|<=)[ \t]*" + CODE_VALUE + NUM_RIGHT)),
    Recognizer(Category.URL, 0, re.compile(r"""https?://[^\s<>"'「」『』]+""")),
    Recognizer(Category.EMAIL, 0, re.compile(
        r"(?<![A-Za-z0-9_.+%-])[A-Za-z0-9_.+%-]+@[A-Za-z0-9-]+"
        r"(?:\.[A-Za-z0-9-]+)+")),
    # REQ can appear anywhere; other uppercase multi-part hyphen IDs are supported.
    Recognizer(Category.REQUIREMENT_ID, 20, re.compile(
        LEFT + r"(?:(?=[A-Z0-9_-]*[0-9])(?:"
        r"(?:[A-Z][A-Z0-9]*[_-])*REQ(?:[_-][A-Z0-9]+)+"
        r"|(?:[A-Z][A-Z0-9]*-){2,}[A-Z0-9]*[0-9][A-Z0-9]*)"
        # Document/part codes without digits, e.g. IAST-TP-JA (3+ uppercase parts).
        r"|(?:[A-Z][A-Z0-9]+-){2,}[A-Z][A-Z0-9]+)" + RIGHT)),
    Recognizer(Category.DTC, 21, re.compile(LEFT + r"(?:DTC[ \t]+)?[PBCU][0-3][0-9A-F]{3}" + RIGHT)),
    Recognizer(Category.HEX_VALUE, 22, re.compile(LEFT + r"0[xX][0-9A-Fa-f]+" + RIGHT)),
    Recognizer(Category.TECHNICAL_IDENTIFIER, 23, re.compile(
        LEFT + r"[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+" + RIGHT)),
    Recognizer(Category.COMPARISON_VALUE, 30, re.compile(
        r"(?<![<>=!≤≥])(?:<=|>=|==|<|>|=|≤|≥)" + SPACE + VALUE + NUM_RIGHT)),
    Recognizer(Category.NUMBER_WITH_UNIT, 40, NUMBER_UNIT),
    Recognizer(Category.PERCENTAGE, 50, re.compile(
        NUM_LEFT + NUMBER + SPACE + r"%" + RIGHT)),
    Recognizer(Category.VERSION, 60, re.compile(
        LEFT + r"(?:[vV][0-9]+(?:\.[0-9]+)+|[0-9]+(?:\.[0-9]+){2,})"
        + r"(?![A-Za-z0-9_]|\.[0-9])")),
)
