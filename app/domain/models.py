"""Validated, model-independent contracts for one semantic translation unit."""
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator, model_validator

from app.domain.enums import Language, SourceType, SemanticType
from app.domain.languages import require_supported_pair

NonBlankString = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]


class DomainModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, revalidate_instances="always"
    )


class SourceReference(DomainModel):
    source_type: SourceType
    document_id: NonBlankString | None = None
    location: NonBlankString | None = None


class TranslationUnit(DomainModel):
    unit_id: NonBlankString
    source_text: str
    source_language: Language
    target_language: Language
    source_reference: SourceReference

    @field_validator("source_text")
    @classmethod
    def source_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Source text must not be blank.")
        return value

    @model_validator(mode="after")
    def validate_language_pair(self) -> Self:
        require_supported_pair(self.source_language, self.target_language)
        return self


class TranslationRequest(DomainModel):
    """An engine receives exactly one validated semantic unit."""
    unit: TranslationUnit
    # Span metadata from the service protection result. The English adapter may expose
    # ID/DTC/EXPR values inside immutable anchors; all values remain validation context.
    protected_values: tuple[NonBlankString, ...] = ()
    protected_semantics: tuple[SemanticType, ...] = ()


class TranslationResult(DomainModel):
    unit_id: NonBlankString
    source_text: NonBlankString
    translated_text: NonBlankString
    source_language: Language
    target_language: Language
    engine_id: NonBlankString

    @model_validator(mode="after")
    def validate_language_pair(self) -> Self:
        require_supported_pair(self.source_language, self.target_language)
        return self
