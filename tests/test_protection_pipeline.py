"""End-to-end service/API tests with deliberately untrustworthy local engines."""
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_mock_engine
from app.domain.models import TranslationRequest, TranslationResult, TranslationUnit
from app.protection.exceptions import PlaceholderIntegrityError, ProtectionError
from app.translation.mock import MockTranslationEngine
from app.translation.service import TranslationService

SOURCE = "REQ_BMS_102: If SOC < 10%, the BMS shall issue DTC P0A7F within 500 ms."


class CapturingEngine:
    engine_id = "capturing-local"

    def __init__(self, mutate: Callable[[str], str] | None = None) -> None:
        self.requests: list[TranslationRequest] = []
        self.mutate = mutate

    def translate(self, request: TranslationRequest) -> TranslationResult:
        self.requests.append(request)
        text = request.unit.source_text
        return TranslationResult(
            unit_id=request.unit.unit_id,
            source_text=text,
            translated_text=self.mutate(text) if self.mutate else f"[LOCAL TEST] {text}",
            source_language=request.unit.source_language,
            target_language=request.unit.target_language,
            engine_id=self.engine_id,
        )


def test_service_engine_receives_only_protected_text(payload: dict[str, Any]) -> None:
    payload["source_text"] = SOURCE
    unit = TranslationUnit(**payload)
    engine = CapturingEngine()
    result = TranslationService(engine).translate(unit, explicit_terms={"SOC", "BMS"})
    assert len(engine.requests) == 1
    submitted = engine.requests[0].unit
    assert submitted.source_text == (
        "__IAST_P0001__: If __IAST_P0002__ __IAST_P0003__, the __IAST_P0004__ "
        "shall issue DTC __IAST_P0005__ within __IAST_P0006__."
    )
    assert submitted.source_reference == unit.source_reference
    assert submitted.unit_id == unit.unit_id
    assert unit.source_text == SOURCE
    assert result.source_text == SOURCE
    assert result.translated_text == f"[LOCAL TEST] {SOURCE}"
    assert result.engine_id == engine.engine_id


@pytest.mark.parametrize(("source", "target"), [
    ("en", "ja"), ("ja", "en"), ("en", "zh-Hans"), ("en", "zh-Hant"),
    ("en", "hi"), ("en", "es"),
])
def test_mock_service_round_trip(
    payload: dict[str, Any], source: str, target: str
) -> None:
    payload.update(source_text=SOURCE, source_language=source, target_language=target)
    unit = TranslationUnit(**payload)
    result = TranslationService(MockTranslationEngine()).translate(unit)
    assert result.source_text == SOURCE
    assert result.translated_text == f"[MOCK {target}] {SOURCE}"


@pytest.mark.parametrize(("replacement", "field"), [
    ("", "missing"),
    ("__IAST_P0001__ __IAST_P0001__", "duplicated"),
    ("__IAST_P9999__", "unknown"),
    ("__IAST-P0001__", "suspicious"),
])
def test_service_corruption_is_structured(
    payload: dict[str, Any], replacement: str, field: str
) -> None:
    payload["source_text"] = "Respond within 500 ms."
    engine = CapturingEngine(lambda text: text.replace("__IAST_P0001__", replacement))
    with pytest.raises(PlaceholderIntegrityError) as caught:
        TranslationService(engine).translate(TranslationUnit(**payload))
    assert getattr(caught.value.report, field)


def test_reserved_input_does_not_reach_engine(payload: dict[str, Any]) -> None:
    payload["source_text"] = "Source __IAST_P0001__."
    engine = CapturingEngine()
    with pytest.raises(ProtectionError, match="reserved"):
        TranslationService(engine).translate(TranslationUnit(**payload))
    assert engine.requests == []


def test_api_returns_restored_mock(api_client: TestClient, payload: dict[str, Any]) -> None:
    payload["source_text"] = SOURCE
    response = api_client.post("/api/v1/translate/mock", json=payload)
    assert response.status_code == 200
    assert response.json()["source_text"] == SOURCE
    assert response.json()["translated_text"] == f"[MOCK ja] {SOURCE}"


def test_api_returns_integrity_report(api_client: TestClient, payload: dict[str, Any]) -> None:
    payload["source_text"] = "Wait 500 ms."
    engine = CapturingEngine(lambda text: text.replace("__IAST_P0001__", ""))
    api_client.app.dependency_overrides[get_mock_engine] = lambda: engine
    try:
        response = api_client.post("/api/v1/translate/mock", json=payload)
        assert response.status_code == 500
        detail = response.json()["detail"]
        assert detail["code"] == "placeholder_integrity_error"
        assert detail["report"]["missing"] == ["__IAST_P0001__"]
        assert "500 ms" not in response.text
    finally:
        api_client.app.dependency_overrides.clear()


def test_api_rejects_reserved_source(api_client: TestClient, payload: dict[str, Any]) -> None:
    payload["source_text"] = "Source __IAST_P0001__."
    response = api_client.post("/api/v1/translate/mock", json=payload)
    assert response.status_code == 422
    assert "reserved" in response.text
