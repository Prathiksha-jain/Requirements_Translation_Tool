from hashlib import sha256
from pathlib import Path

import pytest

from app.benchmark.dataset import load_dataset, parse_dataset, validate_dataset
from app.benchmark.exceptions import DatasetError
from app.benchmark.models import BenchmarkDataset
from tests.benchmark.conftest import COLUMNS, csv_bytes


@pytest.mark.parametrize("text", [
    "English requirement.", "日本語の要件。", "简体中文要求。", "繁體中文要求。",
    "हिंदी आवश्यकता।", 'Señal, condición\n"Advertencia".',
])
def test_utf8_dataset(case_row: dict[str, str], text: str) -> None:
    case_row["source_text"] = text
    data = csv_bytes([case_row])
    dataset = parse_dataset(data, "sample.csv")
    assert dataset.cases[0].source_text == text
    assert dataset.dataset_sha256 == sha256(data).hexdigest()


@pytest.mark.parametrize(("source", "target"), [
    ("en", "ja"), ("ja", "en"), ("en", "zh-Hans"), ("zh-Hans", "en"),
    ("en", "zh-Hant"), ("zh-Hant", "en"), ("en", "hi"), ("hi", "en"),
    ("en", "es"), ("es", "en"),
])
def test_all_supported_directions(case_row: dict[str, str], source: str, target: str) -> None:
    case_row.update(source_language=source, target_language=target)
    assert len(parse_dataset(csv_bytes([case_row]), "sample.csv").cases) == 1


@pytest.mark.parametrize("updates", [
    {"case_id": ""}, {"case_id": " "}, {"case_id": " CASE-1"},
    {"source_text": ""}, {"source_text": "\t"}, {"source_language": "xx"},
    {"target_language": "zh"}, {"source_language": "ja", "target_language": "es"},
    {"target_language": "en"}, {"category": "unknown"},
    {"protected_terms_json": "["}, {"protected_terms_json": "{}"},
    {"protected_terms_json": '"ECU"'}, {"protected_terms_json": "[1]"},
    {"protected_terms_json": '[" "]'}, {"protected_terms_json": '["ECU","ECU"]'},
    {"protected_terms_json": "[null]"},
])
def test_invalid_rows_rejected(case_row: dict[str, str], updates: dict[str, str]) -> None:
    case_row.update(updates)
    with pytest.raises(DatasetError, match="record 2") as error:
        parse_dataset(csv_bytes([case_row]), "sample.csv")
    assert "REQ_BMS_102" not in str(error.value)


def test_duplicate_case_ids(case_row: dict[str, str]) -> None:
    with pytest.raises(DatasetError, match="record 3"):
        parse_dataset(csv_bytes([case_row, case_row]), "sample.csv")


@pytest.mark.parametrize("column", ["case_id", "source_language", "target_language", "category", "source_text", "notes"])
def test_missing_columns(case_row: dict[str, str], column: str) -> None:
    case_row.pop(column)
    with pytest.raises(DatasetError):
        parse_dataset(csv_bytes([case_row], tuple(c for c in COLUMNS if c != column)), "sample.csv")


def test_optional_terms_column(case_row: dict[str, str]) -> None:
    case_row.pop("protected_terms_json")
    result = parse_dataset(csv_bytes([case_row], tuple(case_row)), "sample.csv")
    assert result.cases[0].protected_terms == ()


@pytest.mark.parametrize("data", [b"", b"case_id,case_id\nA,B", b"\xff", b"case_id\n"])
def test_invalid_headers_or_encoding(data: bytes) -> None:
    with pytest.raises(DatasetError):
        parse_dataset(data, "sample.csv")


def test_empty_dataset_and_unknown_columns(case_row: dict[str, str]) -> None:
    with pytest.raises(DatasetError):
        parse_dataset(csv_bytes([]), "sample.csv")
    with pytest.raises(DatasetError):
        parse_dataset(csv_bytes([{**case_row, "extra": "x"}], (*COLUMNS, "extra")), "sample.csv")


def test_hash_and_original_bytes(case_row: dict[str, str]) -> None:
    data = csv_bytes([case_row])
    first = parse_dataset(data, "sample.csv")
    assert first.dataset_sha256 == parse_dataset(data, "sample.csv").dataset_sha256
    changed = parse_dataset(csv_bytes([{**case_row, "notes": "changed"}]), "sample.csv")
    assert changed.dataset_sha256 != first.dataset_sha256
    assert first.source_bytes == data


def test_bom_and_version(case_row: dict[str, str]) -> None:
    data = b"\xef\xbb\xbf" + csv_bytes([case_row])
    assert parse_dataset(data, "sample.csv").dataset_sha256 == sha256(data).hexdigest()
    with pytest.raises(DatasetError):
        parse_dataset(data, "sample.csv", schema_version=2)


def test_revalidation_detects_tampering(dataset: BenchmarkDataset) -> None:
    altered = dataset.model_copy(update={"cases": (dataset.cases[0],)})
    with pytest.raises(DatasetError):
        validate_dataset(altered)


def test_load_missing_file(tmp_path: Path) -> None:
    with pytest.raises(DatasetError):
        load_dataset(tmp_path / "missing.csv")


def test_starter_dataset_coverage() -> None:
    root = Path(__file__).resolve().parents[2]
    dataset = load_dataset(root / "data/benchmark/synthetic/starter_requirements.csv")
    assert len(dataset.cases) == 50
    assert len({(c.source_language, c.target_language) for c in dataset.cases}) == 10
    assert len({c.category for c in dataset.cases}) == 14
    assert any("\n" in c.source_text for c in dataset.cases)
    assert all("Synthetic" in c.notes for c in dataset.cases)
