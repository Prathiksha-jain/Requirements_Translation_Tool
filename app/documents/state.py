"""Validated persisted PDF state; reviewer text has exactly one authoritative field."""
from time import time
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import Language


class DocumentLabel(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str
    page: int = Field(ge=1)
    order: int = Field(ge=1)


Box = tuple[float, float, float, float]


class UnitLayout(BaseModel):
    """Where and how a prose unit was drawn on its source page."""
    model_config = ConfigDict(extra='forbid')
    bbox: Box
    lines: list[Box] = Field(default_factory=list)
    font_size: float = Field(default=11, gt=0, le=500)
    color: str = Field(default='#000000', pattern=r'^#[0-9a-f]{6}$')
    bold: bool = False
    italic: bool = False
    serif: bool = False
    monospace: bool = False
    align: Literal['left', 'center', 'right', 'justify'] = 'left'
    rotation: Literal[0, 90, 180, 270] = 0


class PdfUnit(BaseModel):
    model_config = ConfigDict(extra='forbid')
    unit_id: str
    page: int = Field(ge=1)
    order: int = Field(ge=1)
    original_text: str
    heading: bool = False
    labels: list[DocumentLabel] = Field(default_factory=list)
    kind: Literal["prose", "passthrough"] = "prose"
    machine_translation: str | None = None
    current_translation: str = ''
    translation_status: Literal['pending', 'translating', 'translated', 'failed', 'passthrough'] = 'pending'
    translation_error: str | None = None
    approved: bool = False
    edited: bool = False
    revision: int = 0
    attempts: int = 0
    reused_translation: bool = False
    # 'model' or 'translation_memory' (an approved translation reused as-is).
    translation_origin: Literal['model', 'translation_memory'] | None = None
    back_translation: str | None = None
    meaning_verdict: Literal['same', 'minor', 'different', 'unavailable'] | None = None
    layout: UnitLayout | None = None
    quality_warnings: list[str] = Field(default_factory=list)

    @property
    def status(self) -> str:
        if self.approved:
            return 'approved'
        return 'edited' if self.edited else self.translation_status


class PdfJob(BaseModel):
    model_config = ConfigDict(extra='forbid')
    schema_version: Literal[1] = 1
    job_id: str = Field(pattern=r'^[0-9a-f]{32}$')
    filename: str
    source_language: str
    target_language: Language = Language.ENGLISH
    engine: Literal['qwen', 'qwen14b'] | None = None
    meaning_check: bool = False
    created: float = Field(default_factory=time)
    updated: float = Field(default_factory=time)
    status: Literal['queued', 'translating', 'review_required', 'ready', 'exported', 'failed'] = 'queued'
    current_unit: str | None = None
    units: list[PdfUnit] = Field(default_factory=list)
    error: str | None = None
    source_pdf_path: Literal['source.pdf'] = 'source.pdf'
    output_pdf_path: Literal['translated.pdf', 'translated_en.pdf'] | None = None
    output_layout: Literal['original', 'reflow'] | None = None
    export_warnings: list[str] = Field(default_factory=list)

    def public(self) -> dict:
        data = self.model_dump(exclude={'source_pdf_path', 'output_pdf_path'})
        data['units'] = [{**u.model_dump(), 'status': u.status} for u in self.units]
        data.update(total_units=len(self.units),
            completed=sum(u.translation_status in ('translated', 'failed', 'passthrough') for u in self.units),
            passthrough_units=sum(u.kind == 'passthrough' for u in self.units),
            review_units=sum(u.kind == 'prose' for u in self.units),
            translated_units=sum(u.translation_status == 'translated' for u in self.units),
            reused_units=sum(u.reused_translation for u in self.units),
            memory_units=sum(u.translation_origin == 'translation_memory' for u in self.units),
            meaning_flagged_units=sum(u.meaning_verdict == 'different' for u in self.units),
            failed_units=sum(u.translation_status == 'failed' for u in self.units),
            approved_units=sum(u.approved for u in self.units), has_output=self.output_pdf_path is not None,
            warning_units=sum(bool(u.quality_warnings) for u in self.units))
        return data
