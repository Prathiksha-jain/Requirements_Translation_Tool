"""Deterministic splitting, strict JSON validation and source-order reassembly."""
import json
import re
import unicodedata
from typing import Self
from pydantic import Field, model_validator
from app.domain.models import DomainModel
from app.domain.exceptions import TranslationEngineError
from app.protection.patterns import CANONICAL_PLACEHOLDER, PLACEHOLDER_LIKE

class StructuredOutputError(TranslationEngineError):
    def __init__(self, code: str, raw_output: str = "") -> None:
        self.code = code
        self.raw_output = raw_output
        super().__init__("Structured translation rejected: " + code)

class ProtectedSlot(DomainModel):
    index: int = Field(ge=1)
    placeholder: str = Field(pattern=r"^__IAST_P[0-9]{4}__$")

class SourceSegment(DomainModel):
    index: int = Field(ge=0)
    source_text: str

class StructuredTranslationPlan(DomainModel):
    protected_source: str
    segments: tuple[SourceSegment, ...]
    slots: tuple[ProtectedSlot, ...]

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if len(self.segments) != len(self.slots) + 1:
            raise ValueError("N slots require N+1 segments.")
        for i, segment in enumerate(self.segments):
            if segment.index != i or PLACEHOLDER_LIKE.search(segment.source_text):
                raise ValueError("Invalid segment sequence.")
        for i, slot in enumerate(self.slots, 1):
            if slot.index != i or slot.placeholder != f"__IAST_P{i:04d}__":
                raise ValueError("Slots must be unique and in canonical source order.")
        if reconstruct(self) != self.protected_source:
            raise ValueError("Plan does not reconstruct its source.")
        return self

def reconstruct(plan: StructuredTranslationPlan, translations: dict[str, str] | None = None) -> str:
    names = field_names(plan)
    parts = []
    for i, segment in enumerate(plan.segments):
        parts.append(segment.source_text if translations is None else translations[names[i]])
        if i < len(plan.slots):
            parts.append(plan.slots[i].placeholder)
    return "".join(parts)

def split_source(text: str) -> StructuredTranslationPlan:
    segments, slots, cursor = [], [], 0
    for i, match in enumerate(CANONICAL_PLACEHOLDER.finditer(text), 1):
        if match.group() != f"__IAST_P{i:04d}__":
            raise StructuredOutputError("SEGMENT_SCHEMA_ERROR")
        segments.append(SourceSegment(index=i-1, source_text=text[cursor:match.start()]))
        slots.append(ProtectedSlot(index=i, placeholder=match.group()))
        cursor = match.end()
    segments.append(SourceSegment(index=len(slots), source_text=text[cursor:]))
    # No normalization of text: NFKC here is detection only.
    for segment in segments:
        if PLACEHOLDER_LIKE.search(unicodedata.normalize("NFKC", segment.source_text)):
            raise StructuredOutputError("SEGMENT_CONTENT_ERROR")
    return StructuredTranslationPlan(protected_source=text, segments=tuple(segments), slots=tuple(slots))

def field_names(plan: StructuredTranslationPlan) -> tuple[str, ...]:
    return tuple(f"segment_{i:04d}" for i in range(len(plan.segments))) if plan.slots else ("translation",)

def response_schema(plan: StructuredTranslationPlan) -> dict:
    properties = {}
    for name, segment in zip(field_names(plan), plan.segments):
        # Empty/whitespace/punctuation-only segments have no language to translate.
        # Constrain these to the exact source value, avoiding invented prose.
        spec = {"type": "string"}
        if not any(c.isalpha() for c in segment.source_text):
            spec["enum"] = [segment.source_text]
        properties[name] = spec
    return {"type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False}

def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key.")
        result[key] = value
    return result

def parse_translation(raw: str, plan: StructuredTranslationPlan) -> dict[str, str]:
    try:
        value = json.loads(raw, object_pairs_hook=_unique_object)
    except (ValueError, TypeError) as exc:
        raise StructuredOutputError("STRUCTURED_OUTPUT_ERROR", raw) from exc
    names = field_names(plan)
    if not isinstance(value, dict) or set(value) != set(names) or any(type(v) is not str for v in value.values()):
        raise StructuredOutputError("SEGMENT_SCHEMA_ERROR", raw)
    for name, segment in zip(names, plan.segments):
        output = value[name]
        if (PLACEHOLDER_LIKE.search(unicodedata.normalize("NFKC", output))
                or re.search(r"<\s*/?\s*(think|analysis)\b|<\||```", output, re.I)
                or re.search(r"^\s*(Translation:|Explanation:|Here is the translation|Sure:)", output, re.I)):
            raise StructuredOutputError("SEGMENT_CONTENT_ERROR", raw)
        if any(c.isalpha() for c in segment.source_text):
            if not output.strip():
                raise StructuredOutputError("SEGMENT_CONTENT_ERROR", raw)
        elif output != segment.source_text:
            raise StructuredOutputError("SEGMENT_CONTENT_ERROR", raw)
    return value
