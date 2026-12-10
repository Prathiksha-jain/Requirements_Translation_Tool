"""Sequential PDF work over authoritative, atomic JSON state (one server worker)."""
from concurrent.futures import ThreadPoolExecutor
import logging
from threading import Event, Thread
from time import time
from uuid import uuid4

from app.config import Settings
from app.domain.enums import Language
from app.domain.languages import require_supported_pair
from app.domain.models import TranslationUnit
from app.domain.exceptions import EngineOutputError, InputTooLongError, ModelNotInstalledError, ModelIntegrityError
from app.protection.exceptions import PlaceholderIntegrityError
from app.translation.structured.slots import StructuredOutputError
from app.documents.pdf import DocumentError, PdfTextExtractor, safe_filename
from app.documents.review import validate_review
from app.documents.state import PdfJob, PdfUnit
from app.documents.unitization import document_units
from app.documents.store import PdfJobStore
from app.web.prototype import PrototypeTranslator
from app.translation.framing import literal_range, split_frame
from app.translation.language_quality import language_problem, protected_prose, review_warnings

logger = logging.getLogger(__name__)
ACTIVE = ('queued', 'translating')
OUTPUT_FILES = ('translated.pdf', 'translated_en.pdf')
RETRYABLE = (EngineOutputError, PlaceholderIntegrityError, StructuredOutputError)


class ReviewConflict(DocumentError):
    """A stale browser must reload instead of overwriting another saved edit."""


class PdfJobManager:
    def __init__(self, settings: Settings, translator: PrototypeTranslator) -> None:
        self.settings, self.translator = settings, translator
        self.extractor = PdfTextExtractor()
        self.store = PdfJobStore(settings.pdf_work_dir)
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='pdf-local')
        self._stop = Event()
        self._janitor: Thread | None = None

    def start(self) -> None:
        self.store.root.mkdir(parents=True, exist_ok=True)
        with self.store.lock:
            for job_id in self.store.ids():
                try:
                    job = self.store.load(job_id)
                    if job.status in ACTIVE:
                        self._interrupt(job)
                        self.store.save(job)
                except (KeyError, DocumentError):
                    continue
        self.cleanup()
        self._janitor = Thread(target=self._clean_loop, daemon=True, name='pdf-cleanup')
        self._janitor.start()

    def _interrupt(self, job: PdfJob) -> None:
        for unit in job.units:
            if unit.translation_status in ('pending', 'translating'):
                unit.translation_status = 'failed'
                unit.translation_error = 'Processing was interrupted. Enter a translation for review.'
        job.current_unit = None
        job.status = 'review_required' if job.units else 'failed'
        if not job.units:
            job.error = 'Processing was interrupted before extraction. Upload the PDF again.'

    def _clean_loop(self) -> None:
        while not self._stop.wait(30):
            try:
                self.cleanup()
            except (OSError, DocumentError):
                logger.warning('PDF cleanup deferred; local artifact unavailable.')

    def cleanup(self) -> None:
        with self.store.lock:
            if not self.store.root.exists():
                return
            for job_id in self.store.ids():
                try:
                    job = self.store.load(job_id)
                    if job.status in ACTIVE:
                        continue
                    modified = job.updated
                except KeyError:
                    modified = self.store.folder(job_id).stat().st_mtime
                except DocumentError:
                    continue  # Never discard unreadable state as if it were empty.
                if time() - modified >= self.settings.pdf_retention_seconds:
                    self.store.remove(job_id)

    def close(self) -> None:
        self._stop.set()
        self._executor.shutdown(wait=True, cancel_futures=True)
        if self._janitor:
            self._janitor.join(timeout=2)
        # Persisted reviews and source artifacts survive restart until retention expiry.

    def create(self, filename: str, source: Language, content: bytes,
               target: Language = Language.ENGLISH, *, engine: str | None = None,
               meaning_check: bool = False) -> str:
        require_supported_pair(source, target)
        filename = safe_filename(filename)
        if not content:
            raise DocumentError('The uploaded PDF is empty.')
        if len(content) > self.settings.pdf_max_upload_mb * 1024 * 1024:
            raise DocumentError('PDF exceeds the configured upload limit.')
        if b'%PDF-' not in content[:1024]:
            raise DocumentError('The uploaded content is not a PDF.')
        self.cleanup()
        job_id = uuid4().hex
        with self.store.lock:
            if len(self.store.ids()) >= self.settings.pdf_max_jobs:
                raise DocumentError('Local job limit reached. Delete a completed job before uploading another.')
            self.store.folder(job_id).mkdir()
            self.store.path(job_id, 'source.pdf').write_bytes(content)
        try:
            # Upload finishes only after extraction validates the PDF. Invalid/empty
            # documents never become translation jobs. This runs off the event loop.
            blocks = self.extractor.extract(self.store.path(job_id, 'source.pdf'),
                max_pages=self.settings.pdf_max_pages, max_units=self.settings.pdf_max_units,
                max_characters=self.settings.pdf_max_characters)
            job = PdfJob(job_id=job_id, filename=filename, source_language=source.value,
                target_language=Language(target), units=document_units(blocks),
                engine=engine, meaning_check=meaning_check)
            with self.store.lock:
                self.store.save(job)
                self._executor.submit(self._run, job_id)
            return job_id
        except Exception:
            with self.store.lock:
                self.store.remove(job_id)
            raise

    @staticmethod
    def _message(exc: Exception) -> str:
        if isinstance(exc, InputTooLongError):
            return 'This block exceeds the local model limit. Enter the translation manually.'
        if isinstance(exc, (ModelNotInstalledError, ModelIntegrityError)):
            return 'The local model is unavailable or could not be verified. Human translation is available.'
        if isinstance(exc, RETRYABLE):
            return 'Model output failed safety validation. Human review is required.'
        return 'Local translation failed. Enter a translation for review.'

    def _translate(self, job: PdfJob, item: PdfUnit) -> str:
        return self._translate_full(job, item)['text']

    def _memory_match(self, job: PdfJob, item: PdfUnit) -> str | None:
        memory = getattr(self.translator, 'memory', None)
        if memory is None or not self.settings.use_translation_memory:
            return None
        match = memory.exact(job.source_language, str(job.target_language), item.original_text)
        return match['target_text'] if match else None

    def _translate_full(self, job: PdfJob, item: PdfUnit) -> dict:
        """Translation text plus origin and optional meaning-check result."""
        remembered = self._memory_match(job, item)
        if remembered is not None:
            return {'text': remembered, 'origin': 'translation_memory', 'meaning': None}
        # A leading requirement ID, section number or bullet is kept verbatim
        # and outside the model input, so it cannot move inside the sentence.
        prefix, body = split_frame(item.original_text)
        ranged = literal_range(body, str(job.target_language))
        if ranged is not None:
            return {'text': prefix + ranged, 'origin': 'model', 'meaning': None}
        unit = TranslationUnit(unit_id=item.unit_id, source_text=body,
            source_language=job.source_language, target_language=job.target_language, source_reference={
                'source_type': 'pdf_block', 'document_id': job.job_id,
                'location': f'{job.filename}: page {item.page}, block {item.order}'})
        options = {}
        if job.engine is not None:
            options['engine'] = job.engine
        if job.meaning_check:
            options['meaning_check'] = True
        result = self.translator.translate(unit, (), **options)
        text = result['translated_text']
        if not isinstance(text, str) or not text.strip():
            raise EngineOutputError('OUTPUT_CONTRACT', '')
        return {'text': prefix + text, 'origin': 'model', 'meaning': result.get('meaning_check'),
                'missing_terms': result.get('missing_terms') or [], 'fallback_from': result.get('fallback_from')}

    def _run(self, job_id: str, selected_ids: tuple[str, ...] | None = None) -> None:
        # This cache lives only for this job/worker invocation. The model,
        # prompt, direction and protection configuration are constant here.
        # Exact text keys prevent normalization from merging different inputs.
        accepted: dict[str, str] = {}
        try:
            with self.store.lock:
                job = self.store.load(job_id)
                ids = [unit.unit_id for unit in job.units if unit.kind == 'prose'
                       and (selected_ids is None or unit.unit_id in selected_ids)]
            for unit_id in ids:
                if self._stop.is_set():
                    with self.store.lock:
                        job = self.store.load(job_id)
                        self._interrupt(job)
                        self.store.save(job)
                    return
                failure = None
                text = None
                reused = False
                extra: dict = {}
                # The English adapter owns the bounded, contract-aware retry.
                with self.store.lock:
                    job = self.store.load(job_id)
                    item = self._unit(job, unit_id)
                    # Only explicitly queued work may enter inference. Existing
                    # successful results and reviewer drafts are never rerun.
                    if item.translation_status != 'pending':
                        continue
                    if item.original_text not in accepted:
                        item.attempts += 1
                    item.translation_status = 'translating'
                    job.status, job.current_unit = 'translating', unit_id
                    self.store.save(job)
                try:
                    if item.original_text in accepted:
                        text, extra = accepted[item.original_text]
                        # Reuse only a complete service-validated result; keep
                        # the review gate independent and never reuse approval.
                        validate_review(item.original_text, text, approve=True)
                        reused = True
                    else:
                        extra = self._translate_full(job, item)
                        text = extra['text']
                        accepted[item.original_text] = (text, extra)
                    failure = None
                except Exception as exc:
                    failure = exc
                with self.store.lock:
                    # Reload, never persist an object captured before inference.
                    job = self.store.load(job_id)
                    item = self._unit(job, unit_id)
                    item.reused_translation = reused
                    if failure is None:
                        item.machine_translation = item.current_translation = text
                        item.translation_status = 'translated'
                        item.translation_error = None
                        item.quality_warnings = self._warnings(job, item.original_text, text)
                        item.translation_origin = extra.get('origin')
                        meaning = extra.get('meaning') or {}
                        item.meaning_verdict = meaning.get('verdict')
                        item.back_translation = meaning.get('back_translation')
                        if meaning.get('verdict') in ('minor', 'different'):
                            item.quality_warnings.append(meaning['summary'])
                        if extra.get('fallback_from'):
                            item.quality_warnings.append('The selected model could not produce a valid translation; '
                                                         'this one comes from the other local model.')
                        for term in extra.get('missing_terms', []):
                            item.quality_warnings.append(
                                f'Glossary term not used: "{term["source"]}" should be "{term["target"]}".')
                    else:
                        item.translation_status = 'failed'
                        item.translation_error = self._message(failure)
                        logger.warning('PDF unit failed: job=%s unit=%s error=%s',
                            job_id, unit_id, type(failure).__name__)
                    self.store.save(job)
            with self.store.lock:
                job = self.store.load(job_id)
                job.status = 'review_required' if ids else 'ready'
                job.current_unit = None
                self.store.save(job)
        except Exception as exc:
            logger.error('PDF worker stopped: %s', type(exc).__name__)
            with self.store.lock:
                job = self.store.load(job_id)
                self._interrupt(job)
                self.store.save(job)

    @staticmethod
    def _warnings(job: PdfJob, source: str, text: str) -> list[str]:
        try:
            return review_warnings(source, text, str(job.source_language), str(job.target_language))
        except Exception:  # Advisory only; never block saving a translation.
            logger.warning('Review warning check failed: job=%s', job.job_id)
            return []

    @staticmethod
    def _unit(job: PdfJob, unit_id: str) -> PdfUnit:
        for unit in job.units:
            if unit.unit_id == unit_id:
                return unit
        raise DocumentError('Unknown translation unit.')

    @staticmethod
    def _reviewable(job: PdfJob) -> None:
        if job.status not in ('review_required', 'ready', 'exported'):
            raise DocumentError('Wait for translation to finish before reviewing.')

    @staticmethod
    def _revision(unit: PdfUnit, revision: int) -> None:
        if unit.revision != revision:
            raise ReviewConflict('This unit changed in another request. Reload the review before saving or approving.')

    def _invalidate(self, job: PdfJob) -> None:
        job.output_pdf_path = job.output_layout = None
        job.export_warnings = []
        job.status = 'ready' if job.units and all(u.approved or u.kind == 'passthrough' for u in job.units) else 'review_required'
        self.store.save(job)  # Revoke the download before removing stale bytes.
        self._remove_outputs(job.job_id)

    def _remove_outputs(self, job_id: str) -> None:
        for name in OUTPUT_FILES:
            self.store.path(job_id, name).unlink(missing_ok=True)

    def snapshot(self, job_id: str) -> dict:
        with self.store.lock:
            return self.store.load(job_id).public()

    def reprocess(self, job_id: str) -> dict:
        """Re-extract saved source and queue only changed or unsuccessful prose.

        Saved successful translations survive only when all source/document
        identity fields match exactly. Reviewer drafts and approvals prevent
        reprocessing, so extraction changes cannot overwrite reviewed content.
        """
        with self.store.lock:
            job = self.store.load(job_id)
            self._reviewable(job)
            if any(unit.approved or unit.edited for unit in job.units):
                raise DocumentError('Reprocessing would replace reviewed content. Upload the PDF as a new job instead.')
            if any(unit.kind == 'prose' and unit.current_translation != (unit.machine_translation or '')
                    for unit in job.units):
                raise DocumentError('Reprocessing would replace a saved translation draft. Upload the PDF as a new job instead.')

            # Extraction must complete before any state changes. An invalid or
            # unavailable source leaves the previous saved review untouched.
            blocks = self.extractor.extract(self.store.path(job_id, 'source.pdf'),
                max_pages=self.settings.pdf_max_pages, max_units=self.settings.pdf_max_units,
                max_characters=self.settings.pdf_max_characters)
            fresh_units = document_units(blocks)
            previous = {unit.unit_id: unit for unit in job.units}
            units: list[PdfUnit] = []
            selected: list[str] = []
            identity_fields = ('original_text', 'page', 'order', 'labels', 'heading', 'kind')
            for fresh in fresh_units:
                old = previous.get(fresh.unit_id)
                unchanged = old is not None and all(
                    getattr(old, field) == getattr(fresh, field) for field in identity_fields)
                if unchanged and old.translation_status in ('translated', 'passthrough'):
                    old.layout = fresh.layout  # Positions improve with the extractor.
                    units.append(old)
                    continue
                if old is not None:
                    fresh.attempts = old.attempts
                    fresh.revision = old.revision + 1
                if fresh.kind == 'prose':
                    selected.append(fresh.unit_id)
                units.append(fresh)

            job.units = units
            job.current_unit, job.error, job.output_pdf_path = None, None, None
            job.output_layout, job.export_warnings = None, []
            job.status = ('queued' if selected else
                'review_required' if any(unit.kind == 'prose' for unit in units) else 'ready')
            self.store.save(job)
            try:
                # Revoke stale downloads before workers begin. A queue failure
                # leaves corrected source visible, successful results intact,
                # and pending work explicitly failed rather than stranded.
                self._remove_outputs(job_id)
                if selected:
                    self._executor.submit(self._run, job_id, tuple(selected))
            except Exception as exc:
                for unit in job.units:
                    if unit.translation_status == 'pending':
                        unit.translation_status = 'failed'
                        unit.translation_error = 'Reprocessing could not be queued. Try again after restarting the project.'
                job.status = 'review_required' if any(unit.kind == 'prose' for unit in units) else 'ready'
                self.store.save(job)
                raise DocumentError('Reprocessing could not be queued. Restart the project and try again.') from exc
            return job.public()

    def retry_unit(self, job_id: str, unit_id: str, revision: int) -> dict:
        """Queue one failed, empty unit without replacing saved reviewer text."""
        with self.store.lock:
            job = self.store.load(job_id)
            self._reviewable(job)
            item = self._unit(job, unit_id)
            self._revision(item, revision)
            if (item.kind != 'prose' or item.translation_status != 'failed'
                    or item.current_translation != '' or item.approved):
                raise DocumentError('Only failed units with no saved translation can be retried.')
            # Revoke any export before scheduling work. A storage failure here
            # leaves the unit failed and reviewable, rather than stuck pending.
            self._invalidate(job)
            previous_error = item.translation_error
            item.translation_status = 'pending'
            item.translation_error = None
            item.machine_translation = None
            item.quality_warnings = []
            item.meaning_verdict = item.back_translation = item.translation_origin = None
            item.edited = item.reused_translation = False
            item.revision += 1
            job.status, job.current_unit, job.error = 'queued', None, None
            self.store.save(job)
            try:
                self._executor.submit(self._run, job_id, (unit_id,))
            except RuntimeError as exc:
                # Executor shutdown must not persist a queue that cannot run.
                item.translation_status = 'failed'
                item.translation_error = previous_error or 'Retry could not be queued. Try again after restarting the project.'
                job.status = 'review_required'
                self.store.save(job)
                raise DocumentError('Retry could not be queued. Restart the project and try again.') from exc
            return job.public()

    def edit(self, job_id: str, unit_id: str, text: str, revision: int) -> dict:
        with self.store.lock:
            job = self.store.load(job_id)
            self._reviewable(job)
            item = self._unit(job, unit_id)
            self._revision(item, revision)
            if item.kind == 'passthrough':
                raise DocumentError('Structural content must remain unchanged.')
            # Save exact reviewer content, including unfinished/empty drafts. Safety
            # validation is an approval gate; rejection must never lose a saved edit.
            item.current_translation = text
            item.quality_warnings = self._warnings(job, item.original_text, text) if text.strip() else []
            item.meaning_verdict = item.back_translation = None
            item.edited, item.approved = True, False
            item.revision += 1
            self._invalidate(job)
            return self.store.load(job_id).public()

    def approve(self, job_id: str, revisions: dict[str, int]) -> dict:
        with self.store.lock:
            job = self.store.load(job_id)
            self._reviewable(job)
            selected = [self._unit(job, key) for key in revisions]
            for item in selected:
                self._revision(item, revisions[item.unit_id])
            try:
                for item in selected:
                    validate_review(item.original_text, item.current_translation, approve=True)
            except DocumentError:
                for item in selected:
                    item.approved = False
                self._invalidate(job)
                raise
            for item in selected:
                item.approved = True
                item.revision += 1
            self._remember(job, selected)
            self._invalidate(job)
            return self.store.load(job_id).public()

    def _remember(self, job: PdfJob, units: list[PdfUnit]) -> None:
        """Approved translations become reusable translation-memory entries."""
        memory = getattr(self.translator, 'memory', None)
        if memory is None or not self.settings.use_translation_memory:
            return
        for item in units:
            if item.kind != 'prose' or not item.current_translation.strip():
                continue
            # Never remember a copied or wrong-language "translation" (for
            # example source text approved unchanged after a model failure).
            if language_problem(protected_prose(item.original_text), protected_prose(item.current_translation),
                                job.source_language, str(job.target_language)):
                continue
            try:
                memory.add(job.source_language, str(job.target_language), item.original_text,
                           item.current_translation, origin='pdf_review')
            except Exception:  # Memory is a convenience; approval must still succeed.
                logger.warning('Translation memory update failed: job=%s', job.job_id)

    def _exportable(self, job: PdfJob) -> None:
        self._reviewable(job)
        unresolved = sum((not u.approved and u.kind != 'passthrough') or not u.current_translation.strip() for u in job.units)
        if unresolved or not job.units:
            raise DocumentError(f'{unresolved} units still require review/approval.')
        for item in job.units:
            if item.kind == 'passthrough' and item.current_translation != item.original_text:
                raise DocumentError('Structural content must remain unchanged.')
            validate_review(item.original_text, item.current_translation, approve=True)

    def export(self, job_id: str, layout: str = 'original') -> dict:
        """Generate the translated PDF.

        ``original`` rebuilds every source page with translated text in place
        (tables, images and drawings kept). ``reflow`` writes a plain,
        accessible text document. A job without saved positions (created by an
        older version) falls back to ``reflow`` and says so.
        """
        from app.exporters.layout import export_layout_pdf
        from app.exporters.pdf import export_pdf
        if layout not in ('original', 'reflow'):
            raise DocumentError('Choose the original layout or the reflowed text export.')
        with self.store.lock:
            job = self.store.load(job_id)
            self._exportable(job)
            temporary = self.store.path(job_id, 'output.tmp')
            warnings: list[str] = []
            try:
                if layout == 'original' and not any(u.layout for u in job.units if u.kind == 'prose'):
                    layout = 'reflow'
                    warnings.append('This job has no saved page positions; the reflowed text export was used. Upload the PDF again to get the original layout.')
                if layout == 'original':
                    content, layout_warnings = export_layout_pdf(self.store.path(job_id, 'source.pdf'), job)
                    warnings.extend(layout_warnings)
                else:
                    content = export_pdf(job.public())
                if not content.startswith(b'%PDF-'):
                    raise ValueError('Invalid generated PDF')
                temporary.write_bytes(content)
                self._remove_outputs(job_id)
                temporary.replace(self.store.path(job_id, 'translated.pdf'))
                job.output_pdf_path, job.status = 'translated.pdf', 'exported'
                job.output_layout, job.export_warnings = layout, warnings[:200]
                self.store.save(job)
                return self.store.load(job_id).public()
            except Exception as exc:
                logger.error('PDF export failed: %s', type(exc).__name__)
                raise DocumentError('PDF generation failed. Approved text is saved; retry generation.') from exc
            finally:
                temporary.unlink(missing_ok=True)

    def download(self, job_id: str) -> tuple[str, bytes]:
        with self.store.lock:
            job = self.store.load(job_id)
            self._exportable(job)
            if job.output_pdf_path is None:
                raise DocumentError('Generated PDF is missing. Generate the translated PDF again.')
            path = self.store.path(job_id, job.output_pdf_path)
            if not path.is_file() or path.stat().st_size == 0:
                raise DocumentError('Generated PDF is missing. Generate the translated PDF again.')
            content = path.read_bytes()
            if not content.startswith(b'%PDF-'):
                raise DocumentError('Generated PDF is invalid. Generate it again.')
            return f'{safe_filename(job.filename)[:-4]}_translated_{job.target_language}.pdf', content

    def delete(self, job_id: str) -> None:
        with self.store.lock:
            if self.store.load(job_id).status in ACTIVE:
                raise DocumentError('Wait until processing finishes before deleting this job.')
            self.store.remove(job_id)
