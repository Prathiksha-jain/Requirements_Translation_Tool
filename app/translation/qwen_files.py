"""Pinned Qwen artifact contracts and offline verification."""
from datetime import datetime
from pathlib import Path
from typing import Literal
from pydantic import Field, ValidationError
from app.domain.models import DomainModel
from app.domain.exceptions import ModelIntegrityError, ModelNotInstalledError
from app.translation.model_files import ModelFile, file_sha256

MODEL_REVISION = "cdbee75f17c01a7cc42f958dc650907174af0554"
LLAMA_REVISION = "c0159f9c1f874da15e94f371d136f5920b4b5335"

class QwenManifest(DomainModel):
    schema_version: Literal[1] = 1
    model_family: Literal["Qwen3-4B-Instruct-2507"] = "Qwen3-4B-Instruct-2507"
    source_repository: Literal["Qwen/Qwen3-4B-Instruct-2507"] = "Qwen/Qwen3-4B-Instruct-2507"
    source_revision: Literal["cdbee75f17c01a7cc42f958dc650907174af0554"] = MODEL_REVISION
    source_license: Literal["Apache-2.0"] = "Apache-2.0"
    architecture: Literal["Qwen3ForCausalLM"] = "Qwen3ForCausalLM"
    quantization: Literal["Q5_K_M"] = "Q5_K_M"
    llama_cpp_revision: Literal["c0159f9c1f874da15e94f371d136f5920b4b5335"] = LLAMA_REVISION
    llama_cpp_python_version: Literal["0.3.19"] = "0.3.19"
    prepared_at: datetime
    model_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    model_size_bytes: int = Field(gt=0)
    source_files: tuple[ModelFile, ...] = Field(min_length=1)
    converter_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    tool_archive_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

def verify_qwen_model(directory: Path) -> QwenManifest:
    if str(directory).startswith(("\\\\", "//")):
        raise ModelIntegrityError("Qwen requires local files, not a network share.")
    manifest_path = directory / "model_manifest.json"
    model = directory / "model.gguf"
    if not manifest_path.is_file() or not model.is_file():
        raise ModelNotInstalledError("Local Qwen artifacts missing; explicit preparation is required.")
    try:
        manifest = QwenManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
        if model.is_symlink() or model.stat().st_size != manifest.model_size_bytes:
            raise ModelIntegrityError("Qwen artifact size or path is invalid.")
        with model.open("rb") as handle:
            if handle.read(4) != b"GGUF":
                raise ModelIntegrityError("Qwen artifact is not GGUF.")
        if file_sha256(model) != manifest.model_sha256:
            raise ModelIntegrityError("Qwen artifact SHA-256 mismatch.")
        return manifest
    except (OSError, ValidationError) as exc:
        raise ModelIntegrityError("Invalid local Qwen manifest/artifacts.") from exc
