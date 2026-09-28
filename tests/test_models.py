from typing import Any

import pytest
from pydantic import ValidationError

from app.domain.enums import SourceType
from app.domain.models import (
    SourceReference, TranslationRequest, TranslationResult, TranslationUnit,
)


@pytest.mark.parametrize("text", ["", " ", "\t\r\n", "\u3000"])
def test_blank_source_rejected(payload: dict[str, Any], text: str) -> None:
    payload["source_text"] = text
    with pytest.raises(ValidationError, match="Source text must not be blank"):
        TranslationUnit(**payload)


@pytest.mark.parametrize(("source", "target"), [
    ("ja", "es"), ("hi", "ja"), ("zh-Hans", "hi"), ("en", "en"), ("ja", "ja")
])
def test_unsupported_pairs_rejected(
    payload: dict[str, Any], source: str, target: str
) -> None:
    payload.update(source_language=source, target_language=target)
    with pytest.raises(ValidationError, match="Unsupported language pair"):
        TranslationUnit(**payload)


@pytest.mark.parametrize("field", ["source_language", "target_language"])
def test_unknown_language_rejected(payload: dict[str, Any], field: str) -> None:
    payload[field] = "auto"
    with pytest.raises(ValidationError):
        TranslationUnit(**payload)


def test_explicit_languages_required(payload: dict[str, Any]) -> None:
    del payload["source_language"]
    with pytest.raises(ValidationError):
        TranslationUnit(**payload)


@pytest.mark.parametrize("kind", list(SourceType))
def test_source_reference_types(kind: SourceType) -> None:
    reference = SourceReference(source_type=kind, document_id="DOC-1", location="1")
    assert reference.source_type == kind
    assert reference.document_id == "DOC-1"
    assert reference.location == "1"


def test_source_reference_optional_location() -> None:
    assert SourceReference(source_type="text").location is None


@pytest.mark.parametrize("model_name", ["source", "unit", "request", "result"])
def test_extra_fields_forbidden(payload: dict[str, Any], model_name: str) -> None:
    unit = TranslationUnit(**payload)
    cases = {
        "source": (SourceReference, {"source_type": "text"}),
        "unit": (TranslationUnit, payload),
        "request": (TranslationRequest, {"unit": unit}),
        "result": (TranslationResult, {
            key: value for key, value in {
                **payload, "translated_text": "[MOCK ja] text", "engine_id": "mock-local"
            }.items() if key != "source_reference"
        }),
    }
    model, values = cases[model_name]
    with pytest.raises(ValidationError, match="Extra inputs"):
        model(**values, accidental_field="unexpected")


@pytest.mark.parametrize("text", ["", " ", "\t\n", "\u3000"])
def test_blank_result_rejected(payload: dict[str, Any], text: str) -> None:
    payload.pop("source_reference")
    with pytest.raises(ValidationError):
        TranslationResult(**payload, translated_text=text, engine_id="mock-local")


def test_source_whitespace_preserved(payload: dict[str, Any]) -> None:
    payload["source_text"] = "  Requirement.\n"
    unit = TranslationUnit(**payload)
    assert unit.source_text == payload["source_text"]
    with pytest.raises(ValidationError, match="frozen"):
        unit.source_text = "changed"


def test_nested_extra_fields_rejected(payload: dict[str, Any]) -> None:
    payload["source_reference"]["secret_option"] = True
    with pytest.raises(ValidationError, match="Extra inputs"):
        TranslationRequest(unit=payload)
