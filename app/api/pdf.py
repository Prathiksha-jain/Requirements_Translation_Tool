"""The browser's multipart upload, persisted review, export and download contract."""
from collections.abc import Callable
from typing import Literal, TypeVar
from urllib.parse import quote
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException

from app.domain.enums import Language
from app.domain.languages import is_supported_pair
from app.documents.pdf import DocumentError
from app.documents.jobs import PdfJobManager, ReviewConflict

router = APIRouter(prefix='/api/v1/pdf')
T = TypeVar('T')


def manager(request: Request) -> PdfJobManager:
    return request.app.state.pdf_jobs


def boundary(action: Callable[[], T]) -> T:
    try:
        return action()
    except KeyError as exc:
        raise HTTPException(404, 'Job not found or expired.') from exc
    except ReviewConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except DocumentError as exc:
        raise HTTPException(422, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(503, 'Local job storage is unavailable. Your previous saved state has not been replaced.') from exc


class EditUnit(BaseModel):
    model_config = ConfigDict(extra='forbid')
    current_translation: str = Field(max_length=100000)
    revision: int = Field(ge=0)


class ApproveUnits(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revisions: dict[str, int] = Field(min_length=1, max_length=1000)


class RetryUnit(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: int = Field(ge=0)


@router.post('/jobs', status_code=202)
async def upload(request: Request) -> dict:
    if not request.headers.get('content-type', '').lower().startswith('multipart/form-data;'):
        raise HTTPException(415, 'Upload a multipart form containing file and source_language.')
    maximum = manager(request).settings.pdf_max_upload_mb * 1024 * 1024
    received = 0

    async def bounded_receive() -> dict:
        nonlocal received
        message = await request.receive()
        received += len(message.get('body', b''))
        if received > maximum + 65536:
            raise HTTPException(413, 'PDF exceeds the configured upload limit.')
        return message

    bounded = Request(request.scope, receive=bounded_receive)
    try:
        async with bounded.form(max_files=1, max_fields=4, max_part_size=65536) as form:
            if not {'file', 'source_language'} <= set(form) <= {'file', 'source_language', 'target_language', 'engine', 'meaning_check'}:
                raise HTTPException(422, 'Upload requires file and source_language, with an optional target_language.')
            file = form['file']
            if not isinstance(file, UploadFile) or not file.filename:
                raise HTTPException(422, 'Select a named PDF file.')
            try:
                source = Language(form['source_language'])
            except (ValueError, TypeError):
                raise HTTPException(422, 'Select a supported source language.')
            try:
                target = Language(form.get('target_language') or Language.ENGLISH.value)
            except (ValueError, TypeError):
                raise HTTPException(422, 'Select a supported target language.')
            if source == target:
                raise HTTPException(422, 'Select a target language different from the source language.')
            if not is_supported_pair(source, target):
                raise HTTPException(422, 'Translate PDFs from or into English (English paired with another supported language).')
            engine = form.get('engine') or None
            if engine not in (None, 'qwen', 'qwen14b'):
                raise HTTPException(422, 'Select a supported local model.')
            meaning_check = str(form.get('meaning_check') or '').lower() in ('1', 'true', 'on', 'yes')
            content = await file.read(maximum + 1)
            if len(content) > maximum:
                raise HTTPException(413, 'PDF exceeds the configured upload limit.')
            job_id = await run_in_threadpool(boundary,
                lambda: manager(request).create(file.filename, source, content, target,
                                                engine=engine, meaning_check=meaning_check))
            return {'job_id': job_id}
    except MultiPartException as exc:
        raise HTTPException(422, 'Invalid PDF upload form.') from exc


@router.get('/jobs/{job_id}')
@router.get('/jobs/{job_id}/review')
def status(job_id: str, request: Request) -> dict:
    return boundary(lambda: manager(request).snapshot(job_id))


@router.patch('/jobs/{job_id}/units/{unit_id}')
def edit(job_id: str, unit_id: str, payload: EditUnit, request: Request) -> dict:
    return boundary(lambda: manager(request).edit(job_id, unit_id,
        payload.current_translation, payload.revision))


@router.post('/jobs/{job_id}/approve')
def approve(job_id: str, payload: ApproveUnits, request: Request) -> dict:
    return boundary(lambda: manager(request).approve(job_id, payload.revisions))


@router.post('/jobs/{job_id}/units/{unit_id}/retry', status_code=202)
def retry(job_id: str, unit_id: str, payload: RetryUnit, request: Request) -> dict:
    return boundary(lambda: manager(request).retry_unit(job_id, unit_id, payload.revision))


@router.post('/jobs/{job_id}/reprocess', status_code=202)
def reprocess(job_id: str, request: Request) -> dict:
    return boundary(lambda: manager(request).reprocess(job_id))


@router.post('/jobs/{job_id}/export')
def export(job_id: str, request: Request, layout: Literal['original', 'reflow'] = 'original') -> dict:
    job = boundary(lambda: manager(request).export(job_id, layout))
    return {'job': job, 'download_url': f'/api/v1/pdf/jobs/{job_id}/download'}


@router.get('/jobs/{job_id}/download')
def download(job_id: str, request: Request) -> Response:
    filename, content = boundary(lambda: manager(request).download(job_id))
    return Response(content, media_type='application/pdf', headers={
        'Content-Disposition': "attachment; filename*=UTF-8''" + quote(filename),
        'Cache-Control': 'no-store'})


@router.delete('/jobs/{job_id}', status_code=204)
def delete(job_id: str, request: Request) -> None:
    boundary(lambda: manager(request).delete(job_id))
