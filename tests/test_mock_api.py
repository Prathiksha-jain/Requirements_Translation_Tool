from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_mock_engine
from app.domain.models import TranslationRequest, TranslationResult

ENDPOINT = "/api/v1/translate/mock"


@pytest.mark.parametrize(("source", "target", "text"), [
    ("en", "ja", "The ECU shall activate the warning lamp."),
    ("ja", "en", "ECUは警告灯を点灯させなければならない。"),
    ("en", "zh-Hans", "The ECU shall activate the warning lamp."),
])
def test_valid_api(
    api_client: TestClient, payload: dict[str, Any],
    source: str, target: str, text: str,
) -> None:
    payload.update(source_language=source, target_language=target, source_text=text)
    response = api_client.post(ENDPOINT, json=payload)
    assert response.status_code == 200
    assert response.json() == {
        "unit_id": payload["unit_id"], "source_text": text,
        "translated_text": f"[MOCK {target}] {text}",
        "source_language": source, "target_language": target, "engine_id": "mock-local",
    }


def test_unsupported_pair(api_client: TestClient, payload: dict[str, Any]) -> None:
    payload.update(source_language="ja", target_language="es")
    response = api_client.post(ENDPOINT, json=payload)
    assert response.status_code == 422
    assert "Unsupported language pair" in response.text
    assert "English" in response.text


@pytest.mark.parametrize("updates", [
    {"source_text": ""}, {"source_text": " \t"},
    {"source_language": "unknown"}, {"target_language": "zh"},
    {"target_language": "en"}, {"api_key": "not-allowed"},
])
def test_invalid_api_input(
    api_client: TestClient, payload: dict[str, Any], updates: dict[str, Any]
) -> None:
    payload.update(updates)
    assert api_client.post(ENDPOINT, json=payload).status_code == 422


def test_engine_dependency_and_safe_failure(
    api_client: TestClient, payload: dict[str, Any]
) -> None:
    class FailingEngine:
        engine_id = "failing-local"

        def translate(self, request: TranslationRequest) -> TranslationResult:
            raise RuntimeError("CONFIDENTIAL DOCUMENT CONTENT")

    api_client.app.dependency_overrides[get_mock_engine] = lambda: FailingEngine()
    try:
        response = api_client.post(ENDPOINT, json=payload)
        assert response.status_code == 500
        assert response.json() == {"detail": "Local translation engine failed."}
        assert "CONFIDENTIAL" not in response.text
    finally:
        api_client.app.dependency_overrides.clear()
