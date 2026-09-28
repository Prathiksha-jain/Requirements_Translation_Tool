import csv
from pathlib import Path

import pytest

from app.benchmark.enums import ReviewStatus
from app.benchmark.exceptions import ReviewError
from app.benchmark.models import HumanReview
from app.benchmark.review import import_reviews, save_reviews


def edit_worksheet(directory: Path, updates: dict[str, str], duplicate: bool = False) -> Path:
    with (directory / "review.csv").open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames
        rows = list(reader)
    rows[0].update(updates)
    if duplicate:
        rows.append(rows[0])
    path = directory / "edited.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return path


@pytest.mark.parametrize("status", list(ReviewStatus))
def test_review_import_and_raw_immutability(run_directory: Path, status: ReviewStatus) -> None:
    before = {name: (run_directory / name).read_bytes() for name in ("results.jsonl", "results.csv")}
    worksheet = edit_worksheet(run_directory, {
        "review_status": status, "issue_dimensions": '["MEANING","OBLIGATION"]',
        "review_comment": 'Synthetic review, "test".\nSecond line.',
        "corrected_translation": "訂正された合成テスト文。", "reviewer_reference": "reviewer-test",
    })
    reviews = import_reviews(worksheet, run_directory / "results.jsonl")
    assert len(reviews) == 1
    assert reviews[0].review_status == status
    assert reviews[0].corrected_translation == "訂正された合成テスト文。"
    saved = save_reviews(reviews, run_directory)
    assert HumanReview.model_validate_json(saved.read_text(encoding="utf-8")) == reviews[0]
    assert save_reviews(reviews, run_directory) != saved
    for name, original in before.items():
        assert (run_directory / name).read_bytes() == original


@pytest.mark.parametrize("updates", [
    {"review_status": "GOOD"}, {"review_status": "PASS", "issue_dimensions": '["UNKNOWN"]'},
    {"review_status": "PASS", "issue_dimensions": "{}"},
    {"review_status": "PASS", "issue_dimensions": "["},
    {"review_status": "PASS", "issue_dimensions": '["MEANING","MEANING"]'},
    {"review_status": "", "review_comment": "Incomplete review"},
    {"result_id": "00000000-0000-0000-0000-000000000000"},
    {"source_text": "Changed source"}, {"translation": "Changed raw translation"},
    {"case_id": "CHANGED"}, {"category": "GENERAL"}, {"source_language": "es"},
])
def test_invalid_review_rejected(run_directory: Path, updates: dict[str, str]) -> None:
    before = (run_directory / "results.jsonl").read_bytes()
    worksheet = edit_worksheet(run_directory, updates)
    with pytest.raises(ReviewError):
        import_reviews(worksheet, run_directory / "results.jsonl")
    assert (run_directory / "results.jsonl").read_bytes() == before


def test_duplicate_and_pending_review_rows(run_directory: Path) -> None:
    assert import_reviews(run_directory / "review.csv", run_directory / "results.jsonl") == ()
    worksheet = edit_worksheet(run_directory, {}, duplicate=True)
    with pytest.raises(ReviewError, match="duplicate"):
        import_reviews(worksheet, run_directory / "results.jsonl")
