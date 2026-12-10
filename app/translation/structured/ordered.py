"""Validated movable slots. Model text never supplies engineering values."""
from collections import Counter
import json
import re
import unicodedata

from pydantic import Field, StrictInt, StrictStr, ValidationError

from app.domain.models import DomainModel
from app.protection.patterns import PLACEHOLDER_LIKE, RECOGNIZERS
from app.translation.structured.slots import StructuredOutputError, StructuredTranslationPlan, _unique_object


class OrderedTranslation(DomainModel):
    # Integers are slot IDs; strings are translated prose. No coercion of IDs.
    parts: tuple[StrictStr | StrictInt, ...] = Field(min_length=1)


class TextPart(DomainModel):
    t: StrictStr


class SlotPart(DomainModel):
    s: StrictStr


class SlotResponse(DomainModel):
    parts: tuple[TextPart | SlotPart, ...] = Field(min_length=1)


SLOT_LIKE = re.compile(r"(?<![A-Za-z0-9_])S\s*[0-9]+(?![A-Za-z0-9_])|\[\s*[0-9]+\s*\]", re.I)
TEXT_PATTERN = r"^[^\[\]<>_`]*$"
WRAPPER = re.compile(
    r"<\s*/?\s*(?:think|analysis)\b|<\||`|\*\*|(?:^|\n)\s*#{1,6}\s|\[[^\]]+\]\([^)]+\)|"
    r"(?:^|\n)\s*(?:translation|explanation|reasoning|analysis|翻訳|翻译|翻譯|traducción|अनुवाद)\s*[:：]|"
    r"^\s*(?:here is the translation|sure[,!:])", re.I)


def abstract_source(plan: StructuredTranslationPlan) -> str:
    if any(SLOT_LIKE.search(s.source_text) for s in plan.segments):
        raise StructuredOutputError("SEGMENT_CONTENT_ERROR")
    output = []
    for index, segment in enumerate(plan.segments):
        output.append(segment.source_text)
        if index < len(plan.slots):
            output.append(f"[S{index + 1}]")
    return "".join(output)


def ordered_schema(slot_count: int) -> dict:
    # Keep abstract/canonical marker syntax out of strings during decoding too.
    text = {"type": "object", "properties": {"t": {"type": "string", "pattern": TEXT_PATTERN}},
            "required": ["t"], "additionalProperties": False}
    prefix = [text]
    for _ in range(slot_count):
        prefix.extend([{"type": "object", "properties": {"s": {"enum": [f'S{i}' for i in range(1,slot_count+1)]}},
                        "required": ["s"], "additionalProperties": False}, text])
    return {"type": "object", "properties": {"parts": {
        "type": "array", "prefixItems": prefix, "items": False,
        "minItems": len(prefix), "maxItems": len(prefix),
    }}, "required": ["parts"], "additionalProperties": False}


def ordered_grammar(slot_count: int) -> str:
    """Explicit JSON-safe GBNF: the installed pattern converter omits quote escaping.

    Both JSON syntax and text/ID alternation are constrained during sampling.
    Escaped characters still undergo decoded-text validation after json.loads.
    """
    sequence = 'prose' + ' "," ws slotpart "," ws prose' * slot_count
    rules = [
        'root ::= "{" ws "\\\"parts\\\"" ws ":" ws "[" ws ' + sequence + ' "]" ws "}" ws',
        r'prose ::= "{" ws "\"t\"" ws ":" ws text "}" ws',
        r'text ::= "\"" chars "\"" ws',
        r'chars ::= [^"\\\x00-\x1f\[\]<>_`] chars | escape chars | ""',
        r'escape ::= "\\" (["\\/bfnrt] | "u" [0-9a-fA-F] [0-9a-fA-F] [0-9a-fA-F] [0-9a-fA-F])',
        r'ws ::= [ \t\n\r]*',
    ]
    if slot_count:
        rules.append(r'slotpart ::= "{" ws "\"s\"" ws ":" ws slot "}" ws')
        rules.append('slot ::= (' + ' | '.join('"\\\"S' + str(i) + '\\\""' for i in range(1,slot_count+1)) + ') ws')
    return '\n'.join(rules)


def _normalized(text: str) -> str:
    # Detection only. Never use this text for restoration or model input.
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).casefold()


def validate_text(text: str, protected_values: tuple[str, ...]) -> None:
    normalized = _normalized(text)
    if (not re.fullmatch(TEXT_PATTERN, text) or PLACEHOLDER_LIKE.search(normalized)
            or SLOT_LIKE.search(normalized) or WRAPPER.search(normalized)):
        raise StructuredOutputError("SEGMENT_CONTENT_ERROR")
    # Reject raw/invented engineering tokens even when not in the supplied mapping.
    if any(recognizer.pattern.search(text) for recognizer in RECOGNIZERS):
        raise StructuredOutputError("SEGMENT_CONTENT_ERROR")
    for value in set(protected_values):
        literal = re.escape(_normalized(value))
        # Identifier boundaries avoid matching a protected 'ON' inside 'condition'.
        if re.search(r"(?<![a-z0-9_])" + literal + r"(?![a-z0-9_])", normalized):
            raise StructuredOutputError("SEGMENT_CONTENT_ERROR")


def parse_ordered(raw: str, plan: StructuredTranslationPlan,
                  protected_values: tuple[str, ...]) -> OrderedTranslation:
    try:
        value = json.loads(raw, object_pairs_hook=_unique_object)
        response = SlotResponse.model_validate(value)
        parts = []
        for part in response.parts:
            if isinstance(part, TextPart):
                parts.append(part.t)
            elif re.fullmatch(r'S[1-9][0-9]*', part.s):
                parts.append(int(part.s[1:]))
            else:
                raise ValueError('Invalid slot ID.')
        result = OrderedTranslation(parts=tuple(parts))
    except (ValueError, TypeError, ValidationError) as exc:
        raise StructuredOutputError("SEGMENT_SCHEMA_ERROR", raw) from exc
    expected = set(range(1, len(plan.slots) + 1))
    seen = Counter(part for part in result.parts if type(part) is int)
    if len(protected_values) != len(plan.slots) or set(seen) != expected or any(n != 1 for n in seen.values()):
        raise StructuredOutputError("SEGMENT_SCHEMA_ERROR", raw)
    if len(result.parts) != 2 * len(plan.slots) + 1 or any(
        type(part) is not (str if index % 2 == 0 else int)
        for index, part in enumerate(result.parts)
    ):
        raise StructuredOutputError("SEGMENT_SCHEMA_ERROR", raw)
    # Join consecutive prose parts so splitting a leaked token cannot evade checks.
    # Slots separate prose runs; the model cannot manufacture the slot's value.
    runs: list[str] = []
    pending = ""
    for part in result.parts:
        if type(part) is str:
            pending += part
        else:
            runs.append(pending)
            pending = ""
    runs.append(pending)
    try:
        for text in runs:
            validate_text(text, protected_values)
    except StructuredOutputError as exc:
        raise StructuredOutputError(exc.code, raw) from exc
    if not expected and not "".join(runs).strip():
        raise StructuredOutputError("SEGMENT_CONTENT_ERROR", raw)
    if any(c.isalpha() for segment in plan.segments for c in segment.source_text) and not any(
        c.isalpha() for text in runs for c in text
    ):
        raise StructuredOutputError("SEGMENT_CONTENT_ERROR", raw)
    return result


def reconstruct_ordered(plan: StructuredTranslationPlan, result: OrderedTranslation) -> str:
    return "".join(plan.slots[part - 1].placeholder if type(part) is int else part for part in result.parts)


INLINE_SLOT = re.compile(r"\[S([1-9][0-9]*)\]")


def inline_to_parts(raw: str) -> str:
    """Convert plain text with [Sn] markers into the JSON parts format.

    Adjacent markers get an empty text part between them. The result goes
    through parse_ordered, so slot counts, order rules and every text check
    are exactly those of the grammar-constrained JSON path.
    """
    text = raw.strip()
    parts: list[dict] = []
    cursor = 0
    for match in INLINE_SLOT.finditer(text):
        parts.append({"t": text[cursor:match.start()]})
        parts.append({"s": f"S{match.group(1)}"})
        cursor = match.end()
    parts.append({"t": text[cursor:]})
    return json.dumps({"parts": parts}, ensure_ascii=False)
