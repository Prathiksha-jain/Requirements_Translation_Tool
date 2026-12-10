"""Request-scoped observations; no global document state or automatic persistence."""
from contextlib import contextmanager
from contextvars import ContextVar
from collections.abc import Iterator
from app.domain.models import DomainModel
from app.translation.structured.ordered import OrderedTranslation

class StructuredTrace(DomainModel):
    raw_model_output: str
    structured_translation: dict[str, str] | OrderedTranslation | None = None
    canonical_translation: str | None = None
    inference_seconds: float = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    output_budget: int = 0

_observer: ContextVar[list[StructuredTrace] | None] = ContextVar("structured_trace", default=None)

@contextmanager
def capture_trace() -> Iterator[list[StructuredTrace]]:
    records: list[StructuredTrace] = []
    token = _observer.set(records)
    try:
        yield records
    finally:
        _observer.reset(token)

def observe(trace: StructuredTrace) -> None:
    records = _observer.get()
    if records is not None:
        records.append(trace)
