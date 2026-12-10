"""Application coordination independent of HTTP and concrete engines."""
from collections.abc import Callable, Collection

from pydantic import ValidationError

from app.domain.exceptions import InvalidTranslationUnitError, TranslationEngineError
from app.domain.models import TranslationRequest, TranslationResult, TranslationUnit
from app.protection.protector import EngineeringTokenProtector
from app.translation.base import TranslationEngine


class TranslationService:
    def __init__(self, engine: TranslationEngine) -> None:
        self._engine = engine
        self._protector = EngineeringTokenProtector()

    @property
    def engine_id(self) -> str:
        return self._engine.engine_id

    def translate(
        self, unit: TranslationUnit, explicit_terms: Collection[str] | None = None,
        *, observe_engine_output: Callable[[str], None] | None = None
    ) -> TranslationResult:
        try:
            # Revalidate even instances produced with model_construct/model_copy.
            # TranslationUnit delegates direction checking to the central policy.
            original = TranslationRequest(unit=unit).unit
        except ValidationError as exc:
            raise InvalidTranslationUnitError("Invalid translation unit.") from exc

        protection = self._protector.protect(original.source_text, explicit_terms)
        protected_unit = TranslationUnit.model_validate({
            **original.model_dump(), "source_text": protection.protected_text,
        })
        request = TranslationRequest(unit=protected_unit,
            protected_values=tuple(span.original_text for span in protection.protected_spans),
            protected_semantics=tuple(span.semantic_type for span in protection.protected_spans))
        try:
            engine_result = self._engine.translate(request)
            # Optional local observer preserves pre-restoration output, including
            # output subsequently rejected by validation. No mutable trace state.
            if (observe_engine_output is not None and isinstance(engine_result, TranslationResult)
                    and isinstance(engine_result.translated_text, str)):
                observe_engine_output(engine_result.translated_text)
            result = TranslationResult.model_validate(engine_result)
            self._check_result_identity(request.unit, result)
        except TranslationEngineError:
            raise
        except Exception as exc:
            raise TranslationEngineError("Local translation engine failed.") from exc

        # Protection failures remain structured domain errors, not generic engine errors.
        restored = self._protector.restore(result.translated_text, protection)
        return TranslationResult.model_validate({
            **result.model_dump(),
            "source_text": original.source_text,
            "translated_text": restored,
        })

    def _check_result_identity(
        self, unit: TranslationUnit, result: TranslationResult
    ) -> None:
        """Check adapter contract integrity, not linguistic translation quality."""
        expected = (
            unit.unit_id, unit.source_text, unit.source_language,
            unit.target_language, self._engine.engine_id,
        )
        actual = (
            result.unit_id, result.source_text, result.source_language,
            result.target_language, result.engine_id,
        )
        if actual != expected:
            raise TranslationEngineError("Engine result does not match the request.")
