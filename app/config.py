"""Environment-based application settings."""
from functools import lru_cache
from pathlib import Path
from typing import Literal
from pydantic import Field, field_validator

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    app_name: str = "IAST Requirements Translator"
    app_env: str = "development"
    debug: bool = False
    data_dir: Path = PROJECT_ROOT / "data"
    model_dir: Path = PROJECT_ROOT / "models"
    benchmark_output_dir: Path = PROJECT_ROOT / "local_data" / "benchmark"

    madlad_model_dir: Path = PROJECT_ROOT / "local_models" / "madlad400-3b-mt-ct2-int8"
    madlad_device: Literal["cpu"] = "cpu"
    madlad_compute_type: Literal["int8"] = "int8"
    madlad_max_input_tokens: int = Field(default=512, gt=0)
    madlad_max_output_tokens: int = Field(default=512, gt=0)
    madlad_intra_threads: int = Field(default=4, gt=0)

    qwen_model_dir: Path = PROJECT_ROOT / "local_models" / "qwen3-4b-instruct-2507-q5-k-m"
    qwen_prompt_id: Literal["qwen_translation_prompt_v1", "qwen_translation_prompt_v2"] = "qwen_translation_prompt_v1"
    qwen_context_size: int = Field(default=4096, ge=256)
    qwen_max_tokens: int = Field(default=512, ge=64)
    # This baseline machine has four physical cores, verified during preparation.
    qwen_threads: int = Field(default=4, gt=0)
    qwen_batch_size: int = Field(default=512, ge=32, le=4096)
    # Number of model layers on the GPU: 0 = CPU only, -1 = all, "auto" = as many
    # as fit while leaving gpu_reserve_mib free for other programs on the GPU.
    qwen_gpu_layers: int | Literal["auto"] = 0
    qwen14_model_dir: Path = PROJECT_ROOT / "local_models" / "qwen3-14b-q5-k-m"
    qwen14_gpu_layers: int | Literal["auto"] = "auto"
    gpu_reserve_mib: int = Field(default=1200, ge=0)
    # "auto" picks the best installed model (14B when present, else 4B).
    default_engine: Literal["auto", "qwen", "qwen14b"] = "auto"
    glossary_path: Path = PROJECT_ROOT / "data" / "glossary" / "user_glossary.json"
    translation_memory_path: Path = PROJECT_ROOT / "data" / "translation_memory" / "memory.sqlite3"
    use_translation_memory: bool = True
    pdf_work_dir: Path = PROJECT_ROOT / 'local_data' / 'pdf_jobs'
    pdf_max_upload_mb: int = Field(default=20, ge=1, le=100)
    pdf_max_pages: int = Field(default=100, ge=1)
    pdf_max_units: int = Field(default=1000, ge=1)
    pdf_max_characters: int = Field(default=500000, ge=1)
    pdf_max_jobs: int = Field(default=4, ge=1)
    pdf_retention_seconds: int = Field(default=86400, ge=60)

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


    @field_validator("qwen_gpu_layers", "qwen14_gpu_layers")
    @classmethod
    def valid_gpu_layers(cls, value: int | str) -> int | str:
        if isinstance(value, int) and value < -1:
            raise ValueError("GPU layers must be -1, 0, a positive number or 'auto'.")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
