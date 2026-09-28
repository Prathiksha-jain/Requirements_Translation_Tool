"""Port for synchronous, exclusively local translation adapters."""
from typing import Protocol

from app.domain.models import TranslationRequest, TranslationResult


class TranslationEngine(Protocol):
    """Adapters must process text locally; hosted/remote adapters are prohibited."""

    @property
    def engine_id(self) -> str:
        ...

    def translate(self, request: TranslationRequest) -> TranslationResult:
        ...
