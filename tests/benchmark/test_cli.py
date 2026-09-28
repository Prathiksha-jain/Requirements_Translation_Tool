from pathlib import Path

import pytest

from scripts.run_benchmark import main


def test_cli_summary_no_source(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = Path(__file__).resolve().parents[2] / "data/benchmark/synthetic/starter_requirements.csv"
    assert main(["--dataset", str(source), "--engine", "mock", "--output-dir", str(tmp_path)]) == 0
    output = capsys.readouterr().out
    assert "Cases: 50" in output and "Succeeded: 50" in output
    assert "REQ_BMS_102" not in output
    assert "accuracy:" not in output
    assert len(list(tmp_path.glob("*/manifest.json"))) == 1


def test_cli_invalid_dataset(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    dataset = tmp_path / "bad.csv"
    dataset.write_text("SECRET INPUT", encoding="utf-8")
    assert main(["--dataset", str(dataset), "--output-dir", str(tmp_path / "output")]) == 2
    assert "SECRET INPUT" not in capsys.readouterr().err
    assert not (tmp_path / "output").exists()
