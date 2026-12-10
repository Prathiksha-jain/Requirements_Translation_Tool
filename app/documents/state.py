"""Validated persisted PDF state; reviewer text has exactly one authoritative field."""
from time import time
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class DocumentLabel(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str
    page: int = Field(ge=1)
    order: int = Field(ge=1)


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
    target_language: Literal['en'] = 'en'
    created: float = Field(default_factory=time)
    updated: float = Field(default_factory=time)
    status: Literal['queued', 'translating', 'review_required', 'ready', 'exported', 'failed'] = 'queued'
    current_unit: str | None = None
    units: list[PdfUnit] = Field(default_factory=list)
    error: str | None = None
    source_pdf_path: Literal['source.pdf'] = 'source.pdf'
    output_pdf_path: Literal['translated_en.pdf'] | None = None

    def public(self) -> dict:
        data = self.model_dump(exclude={'source_pdf_path', 'output_pdf_path'})
        data['units'] = [{**u.model_dump(), 'status': u.status} for u in self.units]
        data.update(total_units=len(self.units),
            completed=sum(u.translation_status in ('translated', 'failed', 'passthrough') for u in self.units),
            passthrough_units=sum(u.kind == 'passthrough' for u in self.units),
            review_units=sum(u.kind == 'prose' for u in self.units),
            translated_units=sum(u.translation_status == 'translated' for u in self.units),
            reused_units=sum(u.reused_translation for u in self.units),
            failed_units=sum(u.translation_status == 'failed' for u in self.units),
            approved_units=sum(u.approved for u in self.units), has_output=self.output_pdf_path is not None)
        return data
