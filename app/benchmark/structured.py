"""Version-4 runs preserve all structured output layers without redefining old fields."""
from typing import Literal
from app.benchmark.models import BenchmarkResult, BenchmarkRun
from app.benchmark.runner import BenchmarkRunner
from app.translation.structured.engine import StructuredMetadata
from app.translation.structured.trace import capture_trace
from app.translation.structured.ordered import OrderedTranslation

class StructuredBenchmarkResult(BenchmarkResult):
    result_schema_version: Literal[2] = 2
    raw_model_output: str | None = None
    structured_translation: dict[str,str] | OrderedTranslation | None = None
    canonical_translation: str | None = None

class StructuredBenchmarkRun(BenchmarkRun):
    benchmark_schema_version: Literal[4] = 4
    engine_metadata: StructuredMetadata

class StructuredBenchmarkRunner(BenchmarkRunner):
    run_model = StructuredBenchmarkRun

    def _run_case(self, case, run_id) -> StructuredBenchmarkResult:
        with capture_trace() as records:
            result = super()._run_case(case,run_id)
        trace = records[-1] if records else None
        output = StructuredBenchmarkResult(**result.model_dump(),
            raw_model_output=trace.raw_model_output if trace else None,
            structured_translation=trace.structured_translation if trace else None,
            canonical_translation=trace.canonical_translation if trace else None)
        directory = self._output_dir / str(run_id) / "checkpoints"
        directory.mkdir(exist_ok=True)
        index = getattr(self,"_checkpoint_count",0)+1
        self._checkpoint_count=index
        with (directory/f"{index:04d}.json").open("x",encoding="utf-8") as handle:
            handle.write(output.model_dump_json(indent=2))
        print(f"{case.case_id}: {'technical-success' if output.success else output.error_code} ({output.duration_ms/1000:.1f}s)",flush=True)
        return output
