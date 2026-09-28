"""Exclusive local artifacts; JSONL is authoritative, CSV is for inspection."""
import csv
import json
import math
import statistics
from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError

from app.benchmark.csv_io import csv_cell
from app.benchmark.exceptions import ArtifactError
from app.benchmark.models import BenchmarkDataset, BenchmarkResult, BenchmarkRun, LatencySummary

REVIEW_FIXED_COLUMNS = (
    "result_id", "case_id", "source_language", "target_language",
    "category", "source_text", "translation",
)
REVIEW_EDIT_COLUMNS = (
    "review_status", "issue_dimensions", "review_comment",
    "corrected_translation", "reviewer_reference",
)
REVIEW_COLUMNS = REVIEW_FIXED_COLUMNS + REVIEW_EDIT_COLUMNS


def latency_summary(results: Sequence[BenchmarkResult]) -> LatencySummary:
    values = sorted(result.duration_ms for result in results)
    if not values:
        return LatencySummary(count=0, minimum=None, median=None, mean=None, p95=None, maximum=None)
    return LatencySummary(
        count=len(values), minimum=values[0], median=statistics.median(values),
        mean=statistics.mean(values), p95=values[math.ceil(0.95 * len(values)) - 1],
        maximum=values[-1],
    )


def review_fixed_fields(result: BenchmarkResult) -> dict[str, str]:
    return {
        key: csv_cell(value) for key, value in {
            "result_id": result.result_id, "case_id": result.case_id,
            "source_language": result.source_language, "target_language": result.target_language,
            "category": result.category, "source_text": result.source_text,
            "translation": result.final_translation,
        }.items()
    }


def _write_csv(path: Path, columns: Sequence[str], rows: Sequence[dict[str, str]]) -> None:
    with path.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def write_artifacts(
    directory: Path, run: BenchmarkRun, dataset: BenchmarkDataset,
    results: Sequence[BenchmarkResult],
) -> None:
    """The runner owns a new directory; never overwrite prior run artifacts."""
    if len(results) != run.total_cases or any(
        result.run_id != run.run_id or result.engine_id != run.engine_id for result in results
    ):
        raise ArtifactError("Result set does not match manifest.")
    names = ("dataset.csv", "results.jsonl", "results.csv", "review.csv", "manifest.json")
    if any((directory / name).exists() for name in names):
        raise ArtifactError("Refusing to overwrite benchmark artifacts.")
    try:
        with (directory / "dataset.csv").open("xb") as handle:
            handle.write(dataset.source_bytes)
        with (directory / "results.jsonl").open("x", encoding="utf-8", newline="\n") as handle:
            for result in results:
                handle.write(result.model_dump_json() + "\n")
        rows = []
        for result in results:
            values = result.model_dump(mode="json")
            rows.append({
                key: csv_cell(json.dumps(value, ensure_ascii=False) if isinstance(value, list) else value)
                for key, value in values.items()
            })
        _write_csv(directory / "results.csv", tuple(type(results[0]).model_fields), rows)
        worksheet = [
            {**review_fixed_fields(result), **dict.fromkeys(REVIEW_EDIT_COLUMNS, "")}
            for result in results
        ]
        _write_csv(directory / "review.csv", REVIEW_COLUMNS, worksheet)
        # A valid completed manifest is written last. Interrupted runs are incomplete.
        with (directory / "manifest.json").open("x", encoding="utf-8") as handle:
            handle.write(run.model_dump_json(indent=2) + "\n")
    except OSError as exc:
        raise ArtifactError("Cannot persist local benchmark artifacts; run is incomplete.") from exc


def load_results(path: Path) -> tuple[BenchmarkResult, ...]:
    try:
        with path.open(encoding="utf-8") as handle:
            from app.benchmark.structured import StructuredBenchmarkResult
            results = tuple((StructuredBenchmarkResult if json.loads(line).get("result_schema_version") == 2 else BenchmarkResult).model_validate_json(line) for line in handle)
    except (OSError, UnicodeError, ValueError, AttributeError) as exc:
        raise ArtifactError("Cannot read canonical benchmark results.") from exc
    if not results or len({r.result_id for r in results}) != len(results):
        raise ArtifactError("Empty result set or duplicate result IDs.")
    if len({r.run_id for r in results}) != 1 or len({r.engine_id for r in results}) != 1:
        raise ArtifactError("Mixed run or engine identities in result artifact.")
    if len({r.case_id for r in results}) != len(results):
        raise ArtifactError("Duplicate case IDs in result artifact.")
    return results
