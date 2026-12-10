"""Deterministic review checks, never grammar correction or meaning inference."""
from collections import Counter
import unicodedata

from app.documents.pdf import DocumentError
from app.protection.protector import EngineeringTokenProtector
from app.protection.exceptions import ProtectionError
from app.protection.typed import NAMESPACE


def validate_review(source: str, text: str, *, approve: bool) -> None:
    if not text.strip():
        raise DocumentError('Enter non-empty translated text before saving or approving.')
    normalized = unicodedata.normalize('NFKC', text)
    normalized = ''.join(c for c in normalized if unicodedata.category(c) != 'Cf')
    if NAMESPACE.search(normalized) or '__IAST' in normalized.upper() or '```' in text:
        raise DocumentError('Remove internal placeholders or code fences before approval.')
    if not approve:
        return  # Incomplete human drafts can be saved, never exported.
    protector = EngineeringTokenProtector()
    try:
        expected = Counter(s.original_text for s in protector.protect(source).protected_spans)
        actual = Counter(s.original_text for s in protector.protect(text).protected_spans)
    except ProtectionError as exc:
        raise DocumentError('Review contains invalid protected engineering information.') from exc
    if any(actual[value] != count for value, count in expected.items()):
        raise DocumentError('Approval blocked: preserve every source engineering identifier/value exactly, including its occurrence count. A note cannot replace the translation.')
