from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.benchmark.enums import ReviewDimension, ReviewStatus
from app.benchmark.models import BenchmarkDataset, HumanReview


def test_case_is_frozen_and_strict(dataset: BenchmarkDataset) -> None:
    case = dataset.cases[0]
    with pytest.raises(ValidationError):
        case.source_text = "changed"
    with pytest.raises(ValidationError):
        type(case)(**case.model_dump(), extra="unrecognized")
    with pytest.raises(ValidationError):
        BenchmarkDataset.model_validate(dataset.model_copy(update={"schema_version": 2}))


@pytest.mark.parametrize("status", list(ReviewStatus))
def test_review_statuses(status: ReviewStatus) -> None:
    review = HumanReview(result_id=uuid4(), review_status=status)
    assert review.review_status == status


@pytest.mark.parametrize("dimension", list(ReviewDimension))
def test_review_dimensions(dimension: ReviewDimension) -> None:
    assert HumanReview(result_id=uuid4(), review_status="MAJOR_ERROR", issue_dimensions=[dimension])


@pytest.mark.parametrize("updates", [
    {"review_status": "PERFECT"}, {"issue_dimensions": ["ACCURACY"]},
    {"issue_dimensions": ["MEANING", "MEANING"]}, {"corrected_translation": " "},
    {"extra": "x"}, {"reviewer_reference": " "},
])
def test_invalid_reviews(updates: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        HumanReview(**{"result_id": uuid4(), "review_status": "PASS", **updates})
