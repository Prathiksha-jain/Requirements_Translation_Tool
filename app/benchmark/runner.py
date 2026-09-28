"""Sequential application-pipeline benchmarking with safe case isolation."""
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter_ns
from uuid import UUID, uuid4

from app.benchmark.dataset import validate_dataset
from app.benchmark.enums import ErrorCode
from app.benchmark.exceptions import ArtifactError
from app.benchmark.manifest import git_metadata, runtime_metadata
from app.benchmark.models import BenchmarkCase, BenchmarkDataset, BenchmarkResult, BenchmarkRun
from app.benchmark.reporting import write_artifacts
from app.config import PROJECT_ROOT, get_settings
from app.domain.exceptions import (InvalidTranslationUnitError, TranslationEngineError,
    EngineOutputError, ModelNotInstalledError, ModelIntegrityError, EngineCapabilityError, InputTooLongError)
from app.translation.metadata import EngineMetadata
from app.translation.qwen_metadata import QwenMetadata
from app.domain.models import SourceReference, TranslationUnit
from app.protection.exceptions import PlaceholderIntegrityError, ProtectionError
from app.translation.service import TranslationService


def _safe_error(error: Exception) -> tuple[ErrorCode, str, bool | None]:
    from app.translation.structured.slots import StructuredOutputError
    if isinstance(error, StructuredOutputError):
        return ErrorCode(error.code), "Constrained segment output rejected.", None
    if isinstance(error, EngineOutputError):
        return ErrorCode(error.reason), "Local engine output contract failed.", None
    typed_errors = (
        (ModelNotInstalledError, ErrorCode.MODEL_NOT_INSTALLED, "Local model is not installed."),
        (ModelIntegrityError, ErrorCode.MODEL_INTEGRITY, "Local model integrity failed."),
        (EngineCapabilityError, ErrorCode.UNSUPPORTED_ENGINE_DIRECTION, "Direction unsupported by selected engine."),
        (InputTooLongError, ErrorCode.INPUT_TOO_LONG, "Atomic requirement exceeds engine input limit."),
    )
    for kind, code, message in typed_errors:
        if isinstance(error, kind):
            return code, message, None
    if isinstance(error, PlaceholderIntegrityError):
        return ErrorCode.PLACEHOLDER_INTEGRITY, "Engineering placeholder integrity failed.", False
    if isinstance(error, ProtectionError):
        return ErrorCode.PROTECTION_ERROR, "Engineering token protection failed.", None
    if isinstance(error, InvalidTranslationUnitError):
        return ErrorCode.INVALID_UNIT, "Translation unit validation failed.", None
    if isinstance(error, TranslationEngineError):
        return ErrorCode.ENGINE_ERROR, "Local engine failed or returned invalid output.", None
    return ErrorCode.INTERNAL_ERROR, "Unexpected local pipeline failure.", None


class BenchmarkRunner:
    run_model = BenchmarkRun
    def __init__(
        self, translation_service: TranslationService, output_dir: Path | None = None,
        engine_metadata: EngineMetadata | QwenMetadata | None = None,
    ) -> None:
        self._service = translation_service
        self._engine_metadata = engine_metadata
        self._output_dir = output_dir if output_dir is not None else get_settings().benchmark_output_dir

    def _run_case(self, case: BenchmarkCase, run_id: UUID) -> BenchmarkResult:
        raw: list[str] = []
        final: str | None = None
        success = False
        integrity: bool | None = None
        code: ErrorCode | None = None
        message: str | None = None
        unit = TranslationUnit(
            unit_id=case.case_id, source_text=case.source_text,
            source_language=case.source_language, target_language=case.target_language,
            source_reference=SourceReference(source_type="text", location=case.case_id),
        )
        start = perf_counter_ns()
        try:
            translated = self._service.translate(
                unit, explicit_terms=case.protected_terms, observe_engine_output=raw.append,
            )
            final = translated.translated_text
            success, integrity = True, True
        except Exception as error:
            if isinstance(error, EngineOutputError):
                raw.append(error.raw_output)
            code, message, integrity = _safe_error(error)
        duration_ms = (perf_counter_ns() - start) / 1_000_000
        return BenchmarkResult(
            result_id=uuid4(), run_id=run_id, case_id=case.case_id,
            engine_id=self._service.engine_id,
            source_language=case.source_language, target_language=case.target_language,
            category=case.category, source_text=case.source_text,
            protected_terms=case.protected_terms, notes=case.notes,
            raw_translation=raw[-1] if raw else None, final_translation=final,
            duration_ms=duration_ms, success=success, placeholder_integrity_passed=integrity,
            error_code=code, error_message=message,
        )

    def run(self, dataset: BenchmarkDataset) -> BenchmarkRun:
        dataset = validate_dataset(dataset)
        run_id = uuid4()
        directory = self._output_dir / str(run_id)
        try:
            directory.mkdir(parents=True, exist_ok=False)
        except OSError as exc:
            raise ArtifactError("Cannot create a new local benchmark run directory.") from exc
        commit, dirty = git_metadata(PROJECT_ROOT)
        started = datetime.now(timezone.utc)
        results = tuple(self._run_case(case, run_id) for case in dataset.cases)
        completed = datetime.now(timezone.utc)
        successes = sum(result.success for result in results)
        run = self.run_model(
            run_id=run_id, engine_id=self._service.engine_id, engine_metadata=self._engine_metadata,
            dataset_filename=dataset.dataset_name, dataset_sha256=dataset.dataset_sha256,
            dataset_schema_version=dataset.schema_version,
            started_at=started, completed_at=completed, total_cases=len(results),
            successful_cases=successes, failed_cases=len(results) - successes,
            git_commit=commit, git_dirty=dirty, **runtime_metadata(),
        )
        write_artifacts(directory, run, dataset, results)
        return run
