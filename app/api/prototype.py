"""Sanitized HTTP boundary for the real local prototype."""
from typing import Annotated, Literal, Self
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, model_validator
from app.domain.models import DomainModel, NonBlankString, TranslationUnit
from app.domain.enums import Language
from app.domain.languages import require_supported_pair
from app.domain.exceptions import TranslationEngineError, InputTooLongError, ModelNotInstalledError, ModelIntegrityError, EngineOutputError
from app.protection.exceptions import ProtectionError, PlaceholderIntegrityError
from app.translation.structured.slots import StructuredOutputError
from app.web.prototype import PrototypeTranslator

router = APIRouter(prefix="/api/v1")

class PrototypeRequest(DomainModel):
    engine: Literal["qwen", "qwen14b"] | None = None
    meaning_check: bool = False
    use_memory: bool = True
    source_language: Language
    target_language: Language
    source_text: NonBlankString = Field(max_length=20000)
    protected_terms: tuple[NonBlankString, ...] = Field(default=(), max_length=100)

    @model_validator(mode="after")
    def supported(self) -> Self:
        require_supported_pair(self.source_language, self.target_language)
        return self

def get_prototype(request: Request) -> PrototypeTranslator:
    return request.app.state.prototype

@router.get("/engines")
def engines(translator: Annotated[PrototypeTranslator, Depends(get_prototype)]) -> dict:
    return translator.availability()

@router.post("/translate")
def translate(payload: PrototypeRequest, translator: Annotated[PrototypeTranslator, Depends(get_prototype)]) -> dict:
    unit = TranslationUnit(unit_id="manual", source_text=payload.source_text,
        source_language=payload.source_language, target_language=payload.target_language,
        source_reference={"source_type": "text"})
    try:
        return translator.translate(unit, payload.protected_terms, engine=payload.engine,
                                    meaning_check=payload.meaning_check, use_memory=payload.use_memory)
    except InputTooLongError:
        code, message, status = "input_too_long", "This translation unit exceeds the current local model limit.", 422
    except (ModelNotInstalledError, ModelIntegrityError):
        code, message, status = "model_unavailable", "Local Qwen model is not available or could not be verified.", 503
    except StructuredOutputError:
        code, message, status = "structured_output_error", "The local model did not return a valid translation structure.", 422
    except EngineOutputError:
        code, message, status = "output_rejected", "Translation rejected because the local output did not satisfy the translation safety contract.", 422
    except PlaceholderIntegrityError:
        code, message, status = "integrity_error", "Translation rejected because protected engineering information could not be preserved safely.", 422
    except ProtectionError:
        code, message, status = "protection_error", "Input contains invalid protected terms or reserved placeholder text.", 422
    except TranslationEngineError:
        code, message, status = "engine_error", "Local Qwen translation failed. No alternative engine was used.", 503
    raise HTTPException(status_code=status, detail={"code": code, "message": message})


class GlossaryEntry(DomainModel):
    en: NonBlankString = Field(max_length=200)
    de: str | None = Field(default=None, max_length=200)
    fr: str | None = Field(default=None, max_length=200)
    es: str | None = Field(default=None, max_length=200)
    it: str | None = Field(default=None, max_length=200)
    pt: str | None = Field(default=None, max_length=200)
    ja: str | None = Field(default=None, max_length=200)
    zh_Hans: str | None = Field(default=None, max_length=200, alias="zh-Hans")
    zh_Hant: str | None = Field(default=None, max_length=200, alias="zh-Hant")
    ko: str | None = Field(default=None, max_length=200)
    hi: str | None = Field(default=None, max_length=200)


class MemoryEntry(DomainModel):
    source_language: Language
    target_language: Language
    source_text: NonBlankString = Field(max_length=20000)
    target_text: NonBlankString = Field(max_length=20000)

    @model_validator(mode="after")
    def supported(self) -> Self:
        require_supported_pair(self.source_language, self.target_language)
        return self


@router.get("/glossary")
def glossary(translator: Annotated[PrototypeTranslator, Depends(get_prototype)]) -> dict:
    return {"terms": translator.glossary.entries()}


@router.put("/glossary")
def save_glossary(payload: GlossaryEntry, translator: Annotated[PrototypeTranslator, Depends(get_prototype)]) -> dict:
    try:
        return translator.glossary.save_entry(payload.model_dump(by_alias=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "invalid_term", "message": str(exc)})


@router.delete("/glossary", status_code=204)
def delete_glossary(en: str, translator: Annotated[PrototypeTranslator, Depends(get_prototype)]) -> None:
    translator.glossary.delete_entry(en)


@router.get("/memory")
def memory(translator: Annotated[PrototypeTranslator, Depends(get_prototype)]) -> dict:
    return {"count": translator.memory.count(), "entries": translator.memory.entries()}


@router.post("/memory", status_code=201)
def add_memory(payload: MemoryEntry, translator: Annotated[PrototypeTranslator, Depends(get_prototype)]) -> dict:
    try:
        translator.memory.add(payload.source_language, payload.target_language, payload.source_text,
                              payload.target_text, origin="text_review")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "invalid_memory", "message": str(exc)})
    return {"count": translator.memory.count()}


@router.delete("/memory/{entry_id}", status_code=204)
def delete_memory(entry_id: int, translator: Annotated[PrototypeTranslator, Depends(get_prototype)]) -> None:
    translator.memory.delete(entry_id)
