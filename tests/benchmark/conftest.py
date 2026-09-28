import csv
import io
from pathlib import Path
from typing import Any

import pytest

from app.benchmark.dataset import parse_dataset
from app.benchmark.models import BenchmarkDataset
from app.benchmark.runner import BenchmarkRunner
from app.translation.mock import MockTranslationEngine
from app.translation.service import TranslationService

COLUMNS = ("case_id", "source_language", "target_language", "category",
           "source_text", "protected_terms_json", "notes")


def csv_bytes(rows: list[dict[str, Any]], columns: tuple[str, ...] = COLUMNS) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8")


@pytest.fixture
def case_row() -> dict[str, str]:
    return {
        "case_id": "CASE-001", "source_language": "en", "target_language": "ja",
        "category": "COMPARISON",
        "source_text": "REQ_BMS_102: If SOC < 10%, the BMS shall issue DTC P0A7F within 500 ms.",
        "protected_terms_json": '["SOC","BMS"]', "notes": "Synthetic software test only.",
    }


@pytest.fixture
def dataset(case_row: dict[str, str]) -> BenchmarkDataset:
    second = {**case_row, "case_id": "CASE-002",
              "source_text": 'Día, 温度 20 °C; हिंदी\n"Warning, active".'}
    return parse_dataset(csv_bytes([case_row, second]), "synthetic.csv")


@pytest.fixture
def run_directory(tmp_path: Path, dataset: BenchmarkDataset) -> Path:
    run = BenchmarkRunner(TranslationService(MockTranslationEngine()), tmp_path).run(dataset)
    return tmp_path / str(run.run_id)
