"""Immutable span metadata and structured placeholder integrity results."""
from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, model_validator

from app.domain.models import DomainModel
from app.domain.enums import SemanticType


class ProtectionCategory(StrEnum):
    REQUIREMENT_ID = "requirement_id"
    DTC = "dtc"
    HEX_VALUE = "hex_value"
    NUMBER_WITH_UNIT = "number_with_unit"
    COMPARISON_VALUE = "comparison_value"
    PERCENTAGE = "percentage"
    TECHNICAL_IDENTIFIER = "technical_identifier"
    VERSION = "version"
    URL = "url"
    EMAIL = "email"
    EXPLICIT_TERM = "explicit_term"
    CODE_EXPRESSION = "code_expression"


def placeholder_for(index: int) -> str:
    if not 1 <= index <= 9999:
        raise ValueError("A unit may contain at most 9999 protected spans.")
    return f"__IAST_P{index:04d}__"


class ProtectedSpan(DomainModel):
    placeholder: str = Field(pattern=r"^__IAST_P[0-9]{4}__$")
    original_text: str = Field(min_length=1)
    category: ProtectionCategory
    start_position: int = Field(ge=0)
    end_position: int = Field(gt=0)

    @property
    def semantic_type(self) -> SemanticType:
        from app.protection.patterns import NUMBER_UNIT, TIME_UNITS
        if self.category == ProtectionCategory.DTC:
            return SemanticType.DTC
        if self.category in (ProtectionCategory.CODE_EXPRESSION, ProtectionCategory.COMPARISON_VALUE):
            return SemanticType.EXPR
        if self.category == ProtectionCategory.NUMBER_WITH_UNIT:
            match = NUMBER_UNIT.fullmatch(self.original_text)
            return SemanticType.TIME if match and match.group('unit') in TIME_UNITS else SemanticType.VALUE
        if self.category in (ProtectionCategory.PERCENTAGE, ProtectionCategory.HEX_VALUE, ProtectionCategory.VERSION):
            return SemanticType.VALUE
        return SemanticType.ID

    @model_validator(mode="after")
    def validate_length(self) -> Self:
        if self.end_position - self.start_position != len(self.original_text):
            raise ValueError("Span offsets must match the original text length.")
        return self


class ProtectionResult(DomainModel):
    original_text: str
    protected_text: str
    protected_spans: tuple[ProtectedSpan, ...]

    @model_validator(mode="after")
    def validate_mapping(self) -> Self:
        """Reject forged offsets, values, numbering, or protected text."""
        if not self.original_text.strip():
            raise ValueError("Original text must not be blank.")
        cursor = 0
        pieces: list[str] = []
        for index, span in enumerate(self.protected_spans, 1):
            if span.start_position < cursor or span.end_position > len(self.original_text):
                raise ValueError("Protected spans must be ordered, disjoint, and in bounds.")
            if self.original_text[span.start_position:span.end_position] != span.original_text:
                raise ValueError("Protected value does not match the original source.")
            if span.placeholder != placeholder_for(index):
                raise ValueError("Placeholder numbering must follow source order.")
            pieces.extend((self.original_text[cursor:span.start_position], span.placeholder))
            cursor = span.end_position
        pieces.append(self.original_text[cursor:])
        if "".join(pieces) != self.protected_text:
            raise ValueError("Protected text does not match its span mapping.")
        return self


class LiteralMultiplicity(DomainModel):
    """Exact occurrence totals for one source literal, identified only by slots."""
    token_ids: tuple[Annotated[str, Field(pattern=r"^__IAST_P[0-9]{4}__$")], ...] = Field(min_length=1)
    expected_count: int = Field(ge=1)
    actual_count: int = Field(ge=0)


class PlaceholderIntegrityReport(DomainModel):
    missing: tuple[str, ...] = ()
    duplicated: tuple[str, ...] = ()
    unknown: tuple[str, ...] = ()
    suspicious: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()
    literal_multiplicity: tuple[LiteralMultiplicity, ...] = ()

    @property
    def is_valid(self) -> bool:
        return not (self.missing or self.duplicated or self.unknown or self.suspicious
                    or self.changed or self.literal_multiplicity)
