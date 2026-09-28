"""Offline artifact validation and provenance. No downloader belongs here."""
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Literal, Self
from pydantic import Field, ValidationError, model_validator
from app.domain.models import DomainModel
from app.domain.exceptions import ModelNotInstalledError, ModelIntegrityError

REQUIRED_FILES = ("model.bin", "config.json", "shared_vocabulary.json", "spiece.model")


def file_sha256(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class ModelFile(DomainModel):
    name: str = Field(min_length=1)
    size_bytes: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def basename_only(self) -> Self:
        if self.name in (".", "..") or any(c in self.name for c in "/\\:"):
            raise ValueError("Model artifacts must have plain relative filenames.")
        return self


class ModelManifest(DomainModel):
    schema_version: Literal[1] = 1
    model_family: Literal["MADLAD-400-3B-MT"] = "MADLAD-400-3B-MT"
    source_repository: Literal["google/madlad400-3b-mt"] = "google/madlad400-3b-mt"
    source_revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    license: Literal["Apache-2.0"] = "Apache-2.0"
    conversion_runtime: Literal["CTranslate2"] = "CTranslate2"
    conversion_runtime_version: str
    quantization: Literal["int8"] = "int8"
    compute_target: Literal["cpu"] = "cpu"
    prepared_at: datetime
    model_files: tuple[ModelFile, ...]
    model_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    tokenizer_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def required_artifacts(self) -> Self:
        records = {record.name: record for record in self.model_files}
        if len(records) != len(self.model_files) or not set(REQUIRED_FILES) <= set(records):
            raise ValueError("Required/unique model artifacts missing.")
        if records["model.bin"].sha256 != self.model_sha256 or records["spiece.model"].sha256 != self.tokenizer_sha256:
            raise ValueError("Manifest hash fields disagree.")
        return self


def verify_model(directory: Path, hashes: bool = True) -> ModelManifest:
    if str(directory).startswith(("\\\\", "//")):
        raise ModelIntegrityError("MADLAD requires a local path, not a network share.")
    if not directory.is_dir() or not (directory / "model_manifest.json").is_file():
        raise ModelNotInstalledError("Local MADLAD model is not installed; run explicit preparation.")
    try:
        manifest = ModelManifest.model_validate_json(
            (directory / "model_manifest.json").read_text(encoding="utf-8")
        )
        for record in manifest.model_files:
            path = directory / record.name
            if not path.is_file() or path.is_symlink() or path.stat().st_size != record.size_bytes:
                raise ModelIntegrityError("Local MADLAD model files are incomplete or changed.")
            if hashes and file_sha256(path) != record.sha256:
                raise ModelIntegrityError("Local MADLAD artifact SHA-256 mismatch.")
        return manifest
    except (OSError, ValidationError) as exc:
        raise ModelIntegrityError("Invalid or unreadable local MADLAD manifest/artifacts.") from exc
