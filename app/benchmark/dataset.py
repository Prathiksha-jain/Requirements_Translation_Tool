"""Load and validate all CSV records before any engine execution."""
import json
from hashlib import sha256
from pathlib import Path

from pydantic import ValidationError

from app.benchmark.csv_io import read_csv
from app.benchmark.exceptions import BenchmarkError, DatasetError
from app.benchmark.models import BenchmarkCase, BenchmarkDataset, SCHEMA_VERSION

REQUIRED_COLUMNS = (
    "case_id", "source_language", "target_language", "category", "source_text", "notes",
)
OPTIONAL_COLUMNS = ("protected_terms_json",)


def parse_dataset(data: bytes, filename: str, schema_version: int = SCHEMA_VERSION) -> BenchmarkDataset:
    if type(schema_version) is not int or schema_version != SCHEMA_VERSION:
        raise DatasetError("Unsupported dataset schema version.")
    try:
        rows = read_csv(data, REQUIRED_COLUMNS, OPTIONAL_COLUMNS)
    except BenchmarkError as exc:
        raise DatasetError(str(exc)) from exc
    cases: list[BenchmarkCase] = []
    seen: set[str] = set()
    for row_number, row in enumerate(rows, 2):
        try:
            encoded = row.pop("protected_terms_json", "")
            terms = json.loads(encoded) if encoded.strip() else []
            if not isinstance(terms, list) or any(
                not isinstance(term, str) or not term.strip() for term in terms
            ):
                raise ValueError("Terms must be nonblank strings.")
            case = BenchmarkCase(**row, protected_terms=tuple(terms))
        except (ValueError, TypeError, ValidationError) as exc:
            raise DatasetError(f"Dataset record {row_number}: invalid fields or protected terms.") from exc
        if case.case_id in seen:
            raise DatasetError(f"Dataset record {row_number}: duplicate case ID.")
        seen.add(case.case_id)
        cases.append(case)
    try:
        return BenchmarkDataset(
            dataset_name=filename, source_bytes=data, cases=tuple(cases),
            dataset_sha256=sha256(data).hexdigest(),
        )
    except ValidationError as exc:
        raise DatasetError("Dataset is empty or has invalid metadata.") from exc


def load_dataset(path: Path, schema_version: int = SCHEMA_VERSION) -> BenchmarkDataset:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise DatasetError("Cannot read local dataset file.") from exc
    return parse_dataset(data, path.name, schema_version)


def validate_dataset(dataset: BenchmarkDataset) -> BenchmarkDataset:
    """Reparse the same hashed bytes, preventing tampered in-memory cases."""
    try:
        validated = BenchmarkDataset.model_validate(dataset)
        parsed = parse_dataset(
            validated.source_bytes, validated.dataset_name, validated.schema_version
        )
        if parsed != validated:
            raise DatasetError("Dataset content does not match its original bytes.")
        return parsed
    except ValidationError as exc:
        raise DatasetError("Invalid dataset object.") from exc
