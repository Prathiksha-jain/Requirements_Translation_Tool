"""Windows-friendly entry point; all imports and processing are local."""
import argparse
import sys
from pathlib import Path

# Support direct execution from any working directory without package installation.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.benchmark.dataset import load_dataset
from app.benchmark.exceptions import BenchmarkError
from app.benchmark.factory import get_engine
from app.benchmark.reporting import latency_summary, load_results
from app.benchmark.runner import BenchmarkRunner
from app.config import get_settings
from app.translation.service import TranslationService
from app.domain.exceptions import TranslationEngineError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local IAST application-pipeline benchmark.")
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--engine", choices=("mock", "madlad", "qwen"), default="mock")
    parser.add_argument("--output-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        output_dir = args.output_dir if args.output_dir is not None else get_settings().benchmark_output_dir
        dataset = load_dataset(args.dataset)
        engine = get_engine(args.engine)
        service = TranslationService(engine)
        run = BenchmarkRunner(service, output_dir, engine_metadata=getattr(engine, "metadata", None)).run(dataset)
        directory = output_dir / str(run.run_id)
        stats = latency_summary(load_results(directory / "results.jsonl"))
    except (BenchmarkError, TranslationEngineError) as exc:
        print(f"Benchmark not completed: {exc}", file=sys.stderr)
        return 2
    print("IAST Translation Benchmark\n")
    print(f"Run ID: {run.run_id}\nEngine: {run.engine_id}")
    print(f"Dataset: {run.dataset_filename}\nDataset SHA-256: {run.dataset_sha256}")
    print(f"Cases: {run.total_cases}\nSucceeded: {run.successful_cases}\nFailed: {run.failed_cases}")
    print("\nLatency (ms, all attempted cases; p95 nearest-rank):")
    for key, value in stats.model_dump().items():
        print(f"  {key}: {value:.3f}" if isinstance(value, float) else f"  {key}: {value}")
    try:
        display_path = directory.resolve().relative_to(PROJECT_ROOT)
    except ValueError:
        display_path = Path("<configured-output-dir>") / str(run.run_id)
    print(f"\nResults saved locally:\n{display_path}")
    if args.engine == "mock":
        print("Mock output is not translation.")
    print("Integrity success is not semantic accuracy; human review required.")
    return 1 if run.failed_cases else 0


if __name__ == "__main__":
    raise SystemExit(main())
