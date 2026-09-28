"""Strict UTF-8 CSV parsing and safe inspection-cell serialization."""
import csv
import io
from collections.abc import Collection

from app.benchmark.exceptions import BenchmarkError


def read_csv(
    data: bytes, required: Collection[str], optional: Collection[str] = ()
) -> list[dict[str, str]]:
    try:
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        fields = reader.fieldnames
        if not fields or len(fields) != len(set(fields)):
            raise BenchmarkError("Missing or duplicate CSV header.")
        if not set(required) <= set(fields) or set(fields) - set(required) - set(optional):
            raise BenchmarkError("CSV columns do not match schema version 1.")
        rows: list[dict[str, str]] = []
        for number, row in enumerate(reader, 2):
            if None in row or any(value is None for value in row.values()):
                raise BenchmarkError(f"CSV record {number}: incorrect field count.")
            rows.append(row)
        return rows
    except (UnicodeError, csv.Error) as exc:
        raise BenchmarkError("Invalid UTF-8 or malformed CSV.") from exc


def csv_cell(value: object) -> str:
    """Prevent formula interpretation in spreadsheet-facing CSV artifacts."""
    if value is None:
        return ""
    text = str(value)
    if text.startswith(("'", "\t", "\r", "\n")) or text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text
    return text
