"""Synthetic experiment definitions only; not an application transport codec."""
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from app.protection.patterns import CANONICAL_PLACEHOLDER

COUNTS = (1, 2, 3, 6, 10)
DIRECTIONS = (("en", "ja"), ("ja", "en"), ("en", "hi"), ("hi", "en"),
              ("en", "es"), ("es", "en"), ("en", "zh-Hans"),
              ("zh-Hans", "en"), ("zh-Hant", "en"))
# Compact fixed experiment: opaque identifier, word-like identifier, delimited identifier.
CANDIDATES = (
    ("opaque_ascii", "ZXQIASTP{number:04d}QXZ"),
    ("word_ascii", "IASTPROTECTED{number:04d}TOKEN"),
    ("bracket_ascii", "[IASTP{number:04d}]"),
)
NAMESPACE = re.compile(r"I[\W_]*A[\W_]*S[\W_]*T|ZXQ|QXZ|PROTECTED", re.IGNORECASE)

@dataclass(frozen=True)
class ExperimentCase:
    case_id: str
    source_language: str
    target_language: str
    canonical_text: str
    count: int

def markers(count: int) -> list[str]:
    return [f"__IAST_P{i:04d}__" for i in range(1, count + 1)]

def template(source: str, count: int) -> str:
    p = markers(count)
    if source == "en":
        texts = {
            1: "{0}: The controller shall display a warning.",
            2: "Transmit {0} every {1}.",
            3: "If ({0}) >= {1}, the ECU shall not deactivate {2}.",
            6: "{0}: If {1} {2}, the {3} shall issue DTC {4} within {5}.",
            10: "{0}: If ({1}) >= {2}, the {3} shall store ({4}, {5}), transmit {6} within {7}, and compare {8} with {9}.",
        }
    elif source == "ja":
        texts = {
            1: "{0}警告を表示しなければならない。",
            2: "{0}を{1}ごとに送信しなければならない。",
            3: "（{0}）>={1}の場合、{2}を無効にしてはならない。",
            6: "{0}：{1}が{2}の場合、{3}は{5}以内にDTC {4}を発行しなければならない。",
            10: "{0}：（{1}）>={2}の場合、{3}は（{4}、{5}）を保存し、{7}以内に{6}を送信し、{8}と{9}を比較しなければならない。",
        }
    elif source == "hi":
        texts = {
            1: "{0}चेतावनी दिखानी चाहिए।",
            2: "{0}को हर{1}पर भेजना चाहिए।",
            3: "यदि ({0}) >= {1}, तो {2} को निष्क्रिय नहीं करना चाहिए।",
            6: "{0}: यदि {1} {2}, तो {3} को {5} के भीतर DTC {4} जारी करना चाहिए।",
            10: "{0}: यदि ({1}) >= {2}, तो {3} को ({4}, {5}) रखना चाहिए, {7} के भीतर {6} भेजना चाहिए और {8} की तुलना {9} से करनी चाहिए।",
        }
    elif source == "es":
        texts = {
            1: "{0}: El controlador debe mostrar una advertencia.",
            2: "Transmitir {0} cada {1}.",
            3: "Si ({0}) >= {1}, la ECU no debe desactivar {2}.",
            6: "{0}: Si {1} {2}, el {3} debe emitir el DTC {4} dentro de {5}.",
            10: "{0}: Si ({1}) >= {2}, el {3} debe guardar ({4}, {5}), transmitir {6} dentro de {7} y comparar {8} con {9}.",
        }
    else:
        texts = {
            1: "{0}控制器应显示警告。",
            2: "应每{1}发送{0}。",
            3: "如果（{0}）>={1}，则不得停用{2}。",
            6: "{0}：如果{1} {2}，则{3}应在{5}内发出DTC {4}。",
            10: "{0}：如果（{1}）>={2}，则{3}应存储（{4}、{5}），在{7}内发送{6}，并比较{8}与{9}。",
        }
        if source == "zh-Hant":
            texts = {key: value.translate(str.maketrans("应显则发储与较", "應顯則發儲與較")) for key, value in texts.items()}
    return texts[count].format(*p)

def cases() -> tuple[ExperimentCase, ...]:
    matrix = [ExperimentCase(f"{source}-{target}-{count}", source, target,
                             template(source, count), count)
              for source, target in DIRECTIONS for count in COUNTS]
    matrix.append(ExperimentCase("previous-japanese-failure", "en", "ja",
        "The __IAST_P0001__ shall not activate the warning lamp when vehicle speed is below __IAST_P0002__.", 2))
    # Both separate canonical IDs stand for the same original synthetic value, 500 ms.
    matrix.append(ExperimentCase("repeated-value-distinct-ids", "en", "ja",
        "The controller shall wait __IAST_P0001__ and then wait __IAST_P0002__.", 2))
    return tuple(matrix)

def candidate_pattern(format_string: str) -> re.Pattern[str]:
    prefix, suffix = format_string.split("{number:04d}")
    return re.compile(r"(?<![A-Za-z0-9_])" + re.escape(prefix) + r"[0-9]{4}" +
                      re.escape(suffix) + r"(?![A-Za-z0-9_])")

def transport_input(text: str, format_string: str) -> tuple[str, dict[str, str]]:
    remainder = CANONICAL_PLACEHOLDER.sub("", text)
    if NAMESPACE.search(unicodedata.normalize("NFKC", remainder)):
        raise ValueError("Experimental transport namespace collision.")
    found = CANONICAL_PLACEHOLDER.findall(text)
    if len(found) != len(set(found)):
        raise ValueError("Expected distinct canonical IDs.")
    mapping = {format_string.format(number=int(token[8:12])): token for token in found}
    reverse = {value: key for key, value in mapping.items()}
    return CANONICAL_PLACEHOLDER.sub(lambda match: reverse[match.group()], text), mapping

def inspect_output(text: str, mapping: dict[str, str], format_string: str) -> dict:
    """Exact accounting; normalization is ONLY a corruption detector, never a repair."""
    pattern = candidate_pattern(format_string)
    found = Counter(pattern.findall(text))
    remainder = pattern.sub(lambda m: " " * len(m.group()), text)
    suspicious = [m.group() for m in NAMESPACE.finditer(unicodedata.normalize("NFKC", remainder))]
    report = {
        "missing": [m for m in mapping if not found[m]],
        "duplicated": sorted(m for m, n in found.items() if n > 1),
        "unknown": sorted(set(found) - set(mapping)),
        "suspicious": suspicious,
    }
    valid = not any(report.values())
    canonical = pattern.sub(lambda m: mapping[m.group()], text) if valid else None
    # No invented canonical placeholders may bypass marker validation.
    if valid and Counter(CANONICAL_PLACEHOLDER.findall(canonical)) != Counter(mapping.values()):
        report["suspicious"].append("Canonical identity mismatch")
        valid, canonical = False, None
    return {"passed": valid, "integrity": report, "canonical_output": canonical}
