import csv
import json
from pathlib import Path

import pytest

from app.benchmark.csv_io import csv_cell
from app.benchmark.exceptions import ArtifactError
from app.benchmark.models import BenchmarkDataset, BenchmarkRun
from app.benchmark.reporting import latency_summary, load_results, write_artifacts


def test_all_artifacts_round_trip(run_directory: Path, dataset: BenchmarkDataset) -> None:
    assert {p.name for p in run_directory.iterdir()} == {
        "manifest.json", "results.jsonl", "results.csv", "review.csv", "dataset.csv",
    }
    run = BenchmarkRun.model_validate_json((run_directory / "manifest.json").read_text(encoding="utf-8"))
    assert run.dataset_sha256 == dataset.dataset_sha256
    assert (run_directory / "dataset.csv").read_bytes() == dataset.source_bytes
    results = load_results(run_directory / "results.jsonl")
    assert results[1].source_text == dataset.cases[1].source_text
    assert results[1].final_translation == "[MOCK ja] " + dataset.cases[1].source_text
    for filename in ("results.csv", "review.csv"):
        with (run_directory / filename).open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        assert rows[1]["source_text"] == dataset.cases[1].source_text
        assert "\n" in rows[1]["source_text"]
        assert '"' in rows[1]["source_text"] and "," in rows[1]["source_text"]
    with (run_directory / "review.csv").open(encoding="utf-8", newline="") as handle:
        fields = csv.DictReader(handle).fieldnames
    assert "engine_id" not in fields
    assert "duration_ms" not in fields


def test_artifacts_refuse_overwrite(run_directory: Path, dataset: BenchmarkDataset) -> None:
    manifest = BenchmarkRun.model_validate_json((run_directory / "manifest.json").read_text(encoding="utf-8"))
    before = (run_directory / "results.jsonl").read_bytes()
    with pytest.raises(ArtifactError, match="overwrite"):
        write_artifacts(run_directory, manifest, dataset, load_results(run_directory / "results.jsonl"))
    assert (run_directory / "results.jsonl").read_bytes() == before


@pytest.mark.parametrize("text", ["=1+1", "+SUM(A1)", "-1+2", "@test", "\ttext", "'literal"])
def test_csv_formula_safety(text: str) -> None:
    assert csv_cell(text) == "'" + text


def test_statistics(run_directory: Path) -> None:
    base = load_results(run_directory / "results.jsonl")[0]
    results = [base.model_copy(update={"duration_ms": i}) for i in range(1, 21)]
    stats = latency_summary(results)
    assert stats.model_dump() == {
        "count": 20, "minimum": 1, "median": 10.5, "mean": 10.5, "p95": 19, "maximum": 20,
    }
    assert latency_summary([]).count == 0
    assert latency_summary([base]).p95 == base.duration_ms


def test_corrupt_canonical_records_rejected(run_directory: Path, tmp_path: Path) -> None:
    data = (run_directory / "results.jsonl").read_text(encoding="utf-8")
    path = tmp_path / "invalid.jsonl"
    for text in ("", "{broken}\n", data + data):
        path.write_text(text, encoding="utf-8")
        with pytest.raises(ArtifactError):
            load_results(path)
