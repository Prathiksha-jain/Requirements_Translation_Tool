"""Composition boundary: this development endpoint uses only the local mock."""
from typing import Annotated

from fastapi import Depends

from app.translation.base import TranslationEngine
from app.translation.mock import MockTranslationEngine
from app.translation.service import TranslationService


def get_mock_engine() -> TranslationEngine:
    return MockTranslationEngine()


def get_mock_translation_service(
    engine: Annotated[TranslationEngine, Depends(get_mock_engine)],
) -> TranslationService:
    return TranslationService(engine)
