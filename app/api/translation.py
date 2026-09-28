"""Temporary development endpoint; output is explicitly mock text."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_mock_translation_service
from app.domain.exceptions import (
    InvalidTranslationUnitError,
    TranslationEngineError,
    UnsupportedLanguagePairError,
)
from app.domain.models import TranslationResult, TranslationUnit
from app.protection.exceptions import PlaceholderIntegrityError, ProtectionError
from app.translation.service import TranslationService

router = APIRouter(prefix="/api/v1/translate", tags=["development mock"])


@router.post("/mock", response_model=TranslationResult)
def translate_mock(
    unit: TranslationUnit,
    service: Annotated[TranslationService, Depends(get_mock_translation_service)],
) -> TranslationResult:
    try:
        return service.translate(unit)
    except (InvalidTranslationUnitError, UnsupportedLanguagePairError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except PlaceholderIntegrityError as exc:
        raise HTTPException(status_code=500, detail={
            "code": "placeholder_integrity_error",
            "message": str(exc),
            "report": exc.report.model_dump(),
        }) from exc
    except ProtectionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except TranslationEngineError as exc:
        # Adapter exception messages can contain source text or local paths.
        raise HTTPException(
            status_code=500, detail="Local translation engine failed."
        ) from exc
