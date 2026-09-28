"""Read versioned manifests without reinterpreting historical version 1 runs."""
from typing import Annotated
from pydantic import Field, TypeAdapter
from app.benchmark.models import BenchmarkRun, BenchmarkRunV1, BenchmarkRunV2
from app.benchmark.structured import StructuredBenchmarkRun

RunManifest = Annotated[BenchmarkRunV1 | BenchmarkRunV2 | BenchmarkRun | StructuredBenchmarkRun, Field(discriminator="benchmark_schema_version")]

def parse_run_manifest(data: str | bytes) -> BenchmarkRunV1 | BenchmarkRunV2 | BenchmarkRun:
    return TypeAdapter(RunManifest).validate_json(data)
