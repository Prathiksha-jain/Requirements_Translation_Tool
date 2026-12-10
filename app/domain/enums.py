"""Stable language and source-location identifiers."""
from enum import StrEnum
from types import MappingProxyType
from typing import Mapping


class Language(StrEnum):
    ENGLISH = "en"
    JAPANESE = "ja"
    SIMPLIFIED_CHINESE = "zh-Hans"
    TRADITIONAL_CHINESE = "zh-Hant"
    HINDI = "hi"
    SPANISH = "es"
    GERMAN = "de"
    FRENCH = "fr"
    ITALIAN = "it"
    PORTUGUESE = "pt"
    KOREAN = "ko"


LANGUAGE_NAMES: Mapping[Language, str] = MappingProxyType({
    Language.ENGLISH: "English",
    Language.JAPANESE: "Japanese",
    Language.SIMPLIFIED_CHINESE: "Simplified Chinese",
    Language.TRADITIONAL_CHINESE: "Traditional Chinese",
    Language.HINDI: "Hindi",
    Language.SPANISH: "Spanish",
    Language.GERMAN: "German",
    Language.FRENCH: "French",
    Language.ITALIAN: "Italian",
    Language.PORTUGUESE: "Portuguese",
    Language.KOREAN: "Korean",
})


def language_display_name(language: Language | str) -> str:
    """Return an approved label; reject unknown codes rather than guessing."""
    return LANGUAGE_NAMES[Language(language)]


class SourceType(StrEnum):
    TEXT = "text"
    DOCX_PARAGRAPH = "docx_paragraph"
    DOCX_TABLE_CELL = "docx_table_cell"
    XLSX_CELL = "xlsx_cell"
    PDF_BLOCK = "pdf_block"
    OCR_BLOCK = "ocr_block"


class SemanticType(StrEnum):
    ID = "ID"
    DTC = "DTC"
    TIME = "TIME"
    VALUE = "VALUE"
    EXPR = "EXPR"
