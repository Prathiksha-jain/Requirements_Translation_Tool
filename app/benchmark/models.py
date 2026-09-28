"""Versioned immutable benchmark contracts; no reference translations."""
from datetime import datetime
from hashlib import sha256
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, StrictBool, field_validator, model_validator

from app.benchmark.enums import BenchmarkCategory, ErrorCode, ReviewDimension, ReviewStatus
from app.domain.enums import Language
from app.domain.languages import require_supported_pair
from app.domain.models import DomainModel, NonBlankString

from app.translation.metadata import EngineMetadata
from app.translation.qwen_metadata import QwenMetadata

SCHEMA_VERSION = 1
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class BenchmarkCase(DomainModel):
    case_id: NonBlankString
    source_language: Language
    target_language: Language
    category: BenchmarkCategory
    source_text: NonBlankString
    protected_terms: tuple[NonBlankString, ...] = ()
    notes: str = ""

    @model_validator(mode="after")
    def validate_case(self) -> Self:
        require_supported_pair(self.source_language, self.target_language)
        if self.case_id != self.case_id.strip():
            raise ValueError("Case ID must not have outer whitespace.")
        if len(set(self.protected_terms)) != len(self.protected_terms):
            raise ValueError("Duplicate protected terms.")
        return self


class BenchmarkDataset(DomainModel):
    schema_version: Literal[1] = SCHEMA_VERSION
    dataset_name: NonBlankString
    dataset_sha256: Digest
    source_bytes: bytes = Field(exclude=True, repr=False)
    cases: tuple[BenchmarkCase, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_dataset(self) -> Self:
        if any(c in self.dataset_name for c in "/\\\0"):
            raise ValueError("Dataset name must be a filename, not a path.")
        if sha256(self.source_bytes).hexdigest() != self.dataset_sha256:
            raise ValueError("Dataset hash mismatch.")
        if len({c.case_id for c in self.cases}) != len(self.cases):
            raise ValueError("Duplicate case IDs.")
        return self


class BenchmarkResult(DomainModel):
    result_id: UUID
    run_id: UUID
    case_id: NonBlankString
    engine_id: NonBlankString
    source_language: Language
    target_language: Language
    category: BenchmarkCategory
    source_text: NonBlankString
    protected_terms: tuple[NonBlankString, ...] = ()
    notes: str = ""
    raw_translation: str | None = None
    final_translation: str | None = None
    duration_ms: float = Field(ge=0, allow_inf_nan=False)
    success: StrictBool
    placeholder_integrity_passed: StrictBool | None = None
    error_code: ErrorCode | None = None
    error_message: str | None = None

    @model_validator(mode="after")
    def validate_outcome(self) -> Self:
        require_supported_pair(self.source_language, self.target_language)
        if self.success:
            if self.raw_translation is None or not self.final_translation or not self.final_translation.strip():
                raise ValueError("Successful result requires raw and final output.")
            if self.placeholder_integrity_passed is not True or self.error_code or self.error_message:
                raise ValueError("Inconsistent successful result.")
        else:
            if not self.error_code or not self.error_message or self.final_translation is not None:
                raise ValueError("Failed result requires an error and no final output.")
            if self.placeholder_integrity_passed is True:
                raise ValueError("Failed result cannot claim integrity passed.")
        return self


class BenchmarkRunV1(DomainModel):
    benchmark_schema_version: Literal[1] = SCHEMA_VERSION
    dataset_schema_version: Literal[1] = SCHEMA_VERSION
    run_id: UUID
    engine_id: NonBlankString
    dataset_filename: NonBlankString
    dataset_sha256: Digest
    started_at: datetime
    completed_at: datetime
    total_cases: int = Field(gt=0)
    successful_cases: int = Field(ge=0)
    failed_cases: int = Field(ge=0)
    python_version: NonBlankString
    operating_system: NonBlankString
    machine_architecture: NonBlankString
    git_commit: Annotated[str, Field(pattern=r"^[0-9a-f]{40,64}$")] | None = None
    git_dirty: StrictBool | None = None

    @model_validator(mode="after")
    def validate_run(self) -> Self:
        if any(c in self.dataset_filename for c in "/\\\0"):
            raise ValueError("Dataset filename cannot contain a path.")
        if self.successful_cases + self.failed_cases != self.total_cases:
            raise ValueError("Run counts do not balance.")
        if self.started_at.tzinfo is None or self.completed_at.tzinfo is None:
            raise ValueError("Run timestamps must be timezone-aware.")
        if self.completed_at < self.started_at:
            raise ValueError("Completion precedes start.")
        return self


class BenchmarkRunV2(BenchmarkRunV1):
    benchmark_schema_version: Literal[2] = 2
    engine_metadata: EngineMetadata | None = None


class BenchmarkRun(BenchmarkRunV1):
    benchmark_schema_version: Literal[3] = 3
    engine_metadata: EngineMetadata | QwenMetadata | None = None


class HumanReview(DomainModel):
    result_id: UUID
    review_status: ReviewStatus
    issue_dimensions: tuple[ReviewDimension, ...] = ()
    review_comment: str = ""
    corrected_translation: NonBlankString | None = None
    reviewer_reference: NonBlankString | None = None

    @field_validator("issue_dimensions")
    @classmethod
    def unique_dimensions(cls, value: tuple[ReviewDimension, ...]) -> tuple[ReviewDimension, ...]:
        if len(set(value)) != len(value):
            raise ValueError("Duplicate issue dimensions.")
        return value


class LatencySummary(DomainModel):
    count: int = Field(ge=0)
    minimum: float | None
    median: float | None
    mean: float | None
    p95: float | None
    maximum: float | None
