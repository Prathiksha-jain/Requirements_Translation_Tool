"""Optional reproducibility metadata, separate from the engine port."""
from typing import Literal
from pydantic import Field
from app.domain.models import DomainModel, NonBlankString


class DecodingConfiguration(DomainModel):
    beam_size: Literal[1] = 1
    sampling_topk: Literal[1] = 1
    max_input_tokens: int = Field(default=512, gt=0)
    max_output_tokens: int = Field(default=512, gt=0)
    intra_threads: int = Field(default=4, gt=0)
    inter_threads: Literal[1] = 1
    warmup_cases: Literal[0] = 0


class EngineMetadata(DomainModel):
    model_family: NonBlankString
    model_source: NonBlankString
    model_revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    model_local_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    quantization: Literal["int8"] = "int8"
    compute_type: Literal["int8", "int8_float32"] = "int8"
    device: Literal["cpu"] = "cpu"
    ctranslate2_version: NonBlankString
    sentencepiece_version: NonBlankString
    decoding_configuration: DecodingConfiguration
    model_load_duration_ms: float = Field(ge=0, allow_inf_nan=False)
