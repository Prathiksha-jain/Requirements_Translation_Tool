from typing import Any

import pytest
from pydantic import ValidationError

from app.domain.exceptions import InvalidTranslationUnitError, TranslationEngineError
from app.domain.models import TranslationRequest, TranslationResult, TranslationUnit
from app.translation.mock import MockTranslationEngine
from app.translation.service import TranslationService


class RecordingEngine:
    """Independent structural adapter: no inheritance or concrete model needed."""
    engine_id = "recording-local"

    def __init__(self) -> None:
        self.requests: list[TranslationRequest] = []

    def translate(self, request: TranslationRequest) -> TranslationResult:
        self.requests.append(request)
        return TranslationResult(
            unit_id=request.unit.unit_id, source_text=request.unit.source_text,
            translated_text="TEST OUTPUT",
            source_language=request.unit.source_language,
            target_language=request.unit.target_language,
            engine_id=self.engine_id,
        )


@pytest.mark.parametrize(("source", "target"), [
    ("en", "ja"), ("ja", "en"), ("en", "zh-Hans"), ("zh-Hans", "en"),
    ("en", "zh-Hant"), ("zh-Hant", "en"), ("en", "hi"), ("hi", "en"),
    ("en", "es"), ("es", "en"),
])
def test_mock_determinism_and_identity(
    payload: dict[str, Any], source: str, target: str
) -> None:
    payload.update(source_language=source, target_language=target)
    request = TranslationRequest(unit=TranslationUnit(**payload))
    engine = MockTranslationEngine()
    result = engine.translate(request)
    assert result == engine.translate(request)
    assert result.translated_text == f"[MOCK {target}] {payload['source_text']}"
    assert result.engine_id == "mock-local"
    assert result.unit_id == payload["unit_id"]
    assert result.source_text == payload["source_text"]
    assert result.source_language == source
    assert result.target_language == target


def test_service_uses_injected_structural_engine(payload: dict[str, Any]) -> None:
    engine = RecordingEngine()
    unit = TranslationUnit(**payload)
    result = TranslationService(engine).translate(unit)
    assert engine.requests == [TranslationRequest(unit=unit)]
    assert result.engine_id == "recording-local"
    assert result.translated_text == "TEST OUTPUT"


@pytest.mark.parametrize("error", [
    RuntimeError("sensitive internal details"), TranslationEngineError("known failure")
])
def test_engine_failures(payload: dict[str, Any], error: Exception) -> None:
    class FailingEngine(RecordingEngine):
        def translate(self, request: TranslationRequest) -> TranslationResult:
            raise error

    with pytest.raises(TranslationEngineError) as caught:
        TranslationService(FailingEngine()).translate(TranslationUnit(**payload))
    if isinstance(error, TranslationEngineError):
        assert caught.value is error
    else:
        assert caught.value.__cause__ is error
        assert str(caught.value) == "Local translation engine failed."


@pytest.mark.parametrize("updates", [
    {"source_text": " "}, {"source_language": "hi"}, {"target_language": "en"}
])
def test_service_revalidates_before_call(
    payload: dict[str, Any], updates: dict[str, Any]
) -> None:
    engine = RecordingEngine()
    invalid = TranslationUnit(**payload).model_copy(update=updates)
    with pytest.raises(InvalidTranslationUnitError):
        TranslationService(engine).translate(invalid)
    assert engine.requests == []


@pytest.mark.parametrize("updates", [
    {"unit_id": "OTHER"}, {"source_text": "other"}, {"source_language": "es"},
    {"target_language": "hi"}, {"engine_id": "other"}, {"translated_text": " "},
])
def test_service_rejects_bad_engine_contract(
    payload: dict[str, Any], updates: dict[str, Any]
) -> None:
    class BadEngine(RecordingEngine):
        def translate(self, request: TranslationRequest) -> TranslationResult:
            return super().translate(request).model_copy(update=updates)

    with pytest.raises(TranslationEngineError):
        TranslationService(BadEngine()).translate(TranslationUnit(**payload))


def test_mock_revalidates_request(payload: dict[str, Any]) -> None:
    unit = TranslationUnit(**payload).model_copy(update={"source_text": ""})
    invalid_request = TranslationRequest.model_construct(unit=unit)
    with pytest.raises(ValidationError):
        MockTranslationEngine().translate(invalid_request)
