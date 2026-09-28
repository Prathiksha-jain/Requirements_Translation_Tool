"""Validate separate review worksheets without modifying canonical outputs."""
import json
from pathlib import Path
from uuid import uuid4

from pydantic import ValidationError

from app.benchmark.csv_io import read_csv
from app.benchmark.exceptions import BenchmarkError, ReviewError
from app.benchmark.models import HumanReview
from app.benchmark.reporting import (
    REVIEW_COLUMNS, REVIEW_EDIT_COLUMNS, load_results, review_fixed_fields,
)


def import_reviews(worksheet: Path, canonical_results: Path) -> tuple[HumanReview, ...]:
    results = load_results(canonical_results)
    index = {str(result.result_id): result for result in results}
    try:
        rows = read_csv(worksheet.read_bytes(), REVIEW_COLUMNS)
    except (OSError, BenchmarkError) as exc:
        raise ReviewError("Cannot read review CSV or its schema.") from exc
    seen: set[str] = set()
    reviews: list[HumanReview] = []
    for number, row in enumerate(rows, 2):
        result_id = row["result_id"]
        if result_id not in index or result_id in seen:
            raise ReviewError(f"Review record {number}: unknown or duplicate result ID.")
        seen.add(result_id)
        fixed = review_fixed_fields(index[result_id])
        if any(row[key] != value for key, value in fixed.items()):
            raise ReviewError(f"Review record {number}: canonical display fields were changed.")
        # Entirely blank review fields mean pending, never an implicit PASS.
        if not any(row[key] for key in REVIEW_EDIT_COLUMNS):
            continue
        try:
            dimensions = json.loads(row["issue_dimensions"]) if row["issue_dimensions"].strip() else []
            if not isinstance(dimensions, list):
                raise ValueError("Dimensions must be an array.")
            review = HumanReview(
                result_id=result_id, review_status=row["review_status"],
                issue_dimensions=dimensions, review_comment=row["review_comment"],
                corrected_translation=row["corrected_translation"] or None,
                reviewer_reference=row["reviewer_reference"] or None,
            )
        except (ValueError, TypeError, ValidationError) as exc:
            raise ReviewError(f"Review record {number}: invalid review fields.") from exc
        reviews.append(review)
    return tuple(reviews)


def save_reviews(reviews: tuple[HumanReview, ...], run_directory: Path) -> Path:
    """Write a new review artifact; no API exists to edit raw result records."""
    validated = tuple(HumanReview.model_validate(review) for review in reviews)
    if len({review.result_id for review in validated}) != len(validated):
        raise ReviewError("Duplicate reviews.")
    known = {result.result_id for result in load_results(run_directory / "results.jsonl")}
    if any(review.result_id not in known for review in validated):
        raise ReviewError("Review belongs to a different result set.")
    path = run_directory / f"reviews-{uuid4()}.jsonl"
    try:
        with path.open("x", encoding="utf-8", newline="\n") as handle:
            for review in validated:
                handle.write(review.model_dump_json() + "\n")
    except OSError as exc:
        raise ReviewError("Cannot save separate review artifact.") from exc
    return path
