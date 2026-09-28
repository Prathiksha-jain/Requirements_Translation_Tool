from pathlib import Path

import pytest

from app.benchmark.dataset import parse_dataset
from app.benchmark.exceptions import DatasetError
from app.benchmark.factory import get_engine
from app.benchmark.models import BenchmarkDataset
from app.benchmark.reporting import load_results
from app.benchmark.runner import BenchmarkRunner
from app.domain.exceptions import TranslationEngineError
from app.domain.models import TranslationRequest, TranslationResult
from app.translation.mock import MockTranslationEngine
from app.translation.service import TranslationService
from tests.benchmark.conftest import csv_bytes


class RecordingEngine:
    engine_id = "test-local"

    def __init__(self, failure: str | None = None) -> None:
        self.requests: list[TranslationRequest] = []
        self.failure = failure

    def translate(self, request: TranslationRequest) -> TranslationResult:
        self.requests.append(request)
        raw = MockTranslationEngine().translate(request)
        result = raw.model_copy(update={"engine_id": self.engine_id})
        if len(self.requests) == 2:
            if self.failure == "raise":
                raise TranslationEngineError("SECRET SOURCE in internal exception")
            if self.failure == "corrupt":
                return result.model_copy(update={
                    "translated_text": result.translated_text.replace("__IAST_P0001__", ""),
                })
            if self.failure == "empty":
                return result.model_copy(update={"translated_text": ""})
        return result


def test_runner_uses_service_and_protects_terms(
    dataset: BenchmarkDataset, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = RecordingEngine()
    service = TranslationService(engine)
    original = service.translate
    observed = []

    def tracked(*args: object, **kwargs: object) -> TranslationResult:
        observed.append(kwargs["explicit_terms"])
        return original(*args, **kwargs)

    monkeypatch.setattr(service, "translate", tracked)
    times = iter([0, 3_000_000, 10_000_000, 15_000_000])
    monkeypatch.setattr("app.benchmark.runner.perf_counter_ns", lambda: next(times))
    run = BenchmarkRunner(service, tmp_path).run(dataset)
    results = load_results(tmp_path / str(run.run_id) / "results.jsonl")
    assert observed == [case.protected_terms for case in dataset.cases]
    assert [r.case_id for r in results] == [case.case_id for case in dataset.cases]
    assert [r.duration_ms for r in results] == [3.0, 5.0]
    assert [r.unit.unit_id for r in engine.requests] == [case.case_id for case in dataset.cases]
    assert "SOC" not in engine.requests[0].unit.source_text
    assert "BMS" not in engine.requests[0].unit.source_text
    assert "__IAST_P" in results[0].raw_translation
    assert results[0].final_translation == "[MOCK ja] " + dataset.cases[0].source_text
    assert run.successful_cases == 2 and run.failed_cases == 0


@pytest.mark.parametrize(("failure", "code", "integrity"), [
    ("raise", "ENGINE_ERROR", None), ("corrupt", "PLACEHOLDER_INTEGRITY", False),
    ("empty", "ENGINE_ERROR", None),
])
def test_failures_are_isolated(
    case_row: dict[str, str], tmp_path: Path, failure: str, code: str, integrity: bool | None,
) -> None:
    rows = [{**case_row, "case_id": f"CASE-{i}"} for i in range(3)]
    dataset = parse_dataset(csv_bytes(rows), "failure-test.csv")
    engine = RecordingEngine(failure)
    run = BenchmarkRunner(TranslationService(engine), tmp_path).run(dataset)
    results = load_results(tmp_path / str(run.run_id) / "results.jsonl")
    assert [r.success for r in results] == [True, False, True]
    assert results[1].error_code == code
    assert results[1].placeholder_integrity_passed is integrity
    assert results[1].final_translation is None
    assert "SECRET" not in results[1].error_message
    assert results[1].raw_translation is None if failure == "raise" else results[1].raw_translation is not None
    assert run.successful_cases == 2 and run.failed_cases == 1
    assert len(engine.requests) == 3


def test_invalid_dataset_never_starts(dataset: BenchmarkDataset, tmp_path: Path) -> None:
    engine = RecordingEngine()
    bad = dataset.model_copy(update={"cases": ()})
    with pytest.raises(DatasetError):
        BenchmarkRunner(TranslationService(engine), tmp_path / "output").run(bad)
    assert not engine.requests
    assert not (tmp_path / "output").exists()


def test_repeat_runs_deterministic_outputs_unique_ids(dataset: BenchmarkDataset, tmp_path: Path) -> None:
    runner = BenchmarkRunner(TranslationService(get_engine("mock")), tmp_path)
    a, b = runner.run(dataset), runner.run(dataset)
    first = load_results(tmp_path / str(a.run_id) / "results.jsonl")
    second = load_results(tmp_path / str(b.run_id) / "results.jsonl")
    assert a.run_id != b.run_id
    assert a.dataset_sha256 == b.dataset_sha256
    assert [r.raw_translation for r in first] == [r.raw_translation for r in second]
    assert [r.final_translation for r in first] == [r.final_translation for r in second]


def test_unknown_engine_rejected() -> None:
    from app.benchmark.exceptions import BenchmarkError
    with pytest.raises(BenchmarkError):
        get_engine("remote")

def test_non_text_output_is_an_isolated_failure(
    case_row: dict[str, str], tmp_path: Path,
) -> None:
    class NonTextEngine(RecordingEngine):
        def translate(self, request: TranslationRequest) -> TranslationResult:
            result = super().translate(request)
            if len(self.requests) == 2:
                return result.model_copy(update={"translated_text": 123})
            return result

    dataset = parse_dataset(csv_bytes([
        {**case_row, "case_id": f"CASE-{i}"} for i in range(3)
    ]), "malformed-output.csv")
    run = BenchmarkRunner(TranslationService(NonTextEngine()), tmp_path).run(dataset)
    results = load_results(tmp_path / str(run.run_id) / "results.jsonl")
    assert [r.success for r in results] == [True, False, True]
    assert results[1].raw_translation is None


def test_protection_error_is_isolated(case_row: dict[str, str], tmp_path: Path) -> None:
    rows = [
        case_row,
        {**case_row, "case_id": "BAD", "source_text": "__IAST_P0001__ reserved"},
        {**case_row, "case_id": "LAST"},
    ]
    dataset = parse_dataset(csv_bytes(rows), "reserved.csv")
    run = BenchmarkRunner(TranslationService(MockTranslationEngine()), tmp_path).run(dataset)
    results = load_results(tmp_path / str(run.run_id) / "results.jsonl")
    assert [r.success for r in results] == [True, False, True]
    assert results[1].error_code == "PROTECTION_ERROR"
