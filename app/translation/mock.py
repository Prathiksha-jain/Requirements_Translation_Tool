"""Deterministic local architecture test double, not genuine translation."""
from app.domain.models import TranslationRequest, TranslationResult


class MockTranslationEngine:
    @property
    def engine_id(self) -> str:
        return "mock-local"

    def translate(self, request: TranslationRequest) -> TranslationResult:
        request = TranslationRequest.model_validate(request)
        unit = request.unit
        return TranslationResult(
            unit_id=unit.unit_id,
            source_text=unit.source_text,
            translated_text=f"[MOCK {unit.target_language.value}] {unit.source_text}",
            source_language=unit.source_language,
            target_language=unit.target_language,
            engine_id=self.engine_id,
        )
