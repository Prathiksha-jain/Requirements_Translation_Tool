"""Deterministic protection and all-or-nothing exact restoration."""
import re
from collections.abc import Collection
from dataclasses import dataclass

from pydantic import ValidationError

from app.protection.exceptions import PlaceholderIntegrityError, ProtectionError
from app.protection.integrity import inspect_placeholders
from app.protection.models import (
    PlaceholderIntegrityReport, ProtectedSpan, ProtectionCategory,
    ProtectionResult, placeholder_for,
)
from app.protection.patterns import (
    CANONICAL_PLACEHOLDER, PLACEHOLDER_LIKE, RECOGNIZERS,
)


@dataclass(frozen=True)
class Candidate:
    start: int
    end: int
    category: ProtectionCategory
    priority: int


def _url_end(text: str, start: int, end: int) -> int:
    """Exclude sentence punctuation and unmatched closing delimiters."""
    while end > start:
        value = text[start:end]
        if value[-1] in ".,;:!?，。；！？」』":
            end -= 1
        elif value[-1] in ")]}" and value.count(value[-1]) > value.count(
            {")": "(", "]": "[", "}": "{"}[value[-1]]
        ):
            end -= 1
        else:
            break
    return end


def _candidates(text: str, explicit_terms: Collection[str] | None) -> list[Candidate]:
    matches: list[Candidate] = []
    for recognizer in RECOGNIZERS:
        for match in recognizer.pattern.finditer(text):
            end = _url_end(text, match.start(), match.end()) if (
                recognizer.category == ProtectionCategory.URL
            ) else match.end()
            matches.append(Candidate(match.start(), end, recognizer.category, recognizer.priority))

    if explicit_terms is not None:
        if isinstance(explicit_terms, str) or any(
            not isinstance(term, str) or not term.strip() for term in explicit_terms
        ):
            raise ProtectionError("Explicit terms must be a collection of nonblank strings.")
        for term in sorted(set(explicit_terms), key=lambda term: (-len(term), term)):
            # Exact, case-sensitive matches with ASCII identifier boundaries.
            pattern = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(term) + r"(?![A-Za-z0-9_])")
            for match in pattern.finditer(text):
                matches.append(Candidate(match.start(), match.end(), ProtectionCategory.EXPLICIT_TERM, 10))
    return matches


def _resolve(candidates: list[Candidate]) -> list[Candidate]:
    """Priority first, then longest span, then leftmost; independent of regex order."""
    selected: list[Candidate] = []
    for candidate in sorted(
        candidates, key=lambda c: (c.priority, -(c.end - c.start), c.start, c.category.value)
    ):
        if not any(candidate.start < old.end and old.start < candidate.end for old in selected):
            selected.append(candidate)
    return sorted(selected, key=lambda c: c.start)


class EngineeringTokenProtector:
    def protect(
        self, text: str, explicit_terms: Collection[str] | None = None
    ) -> ProtectionResult:
        if not isinstance(text, str) or not text.strip():
            raise ProtectionError("Source text must not be blank.")
        if PLACEHOLDER_LIKE.search(text):
            raise ProtectionError("Source text contains the reserved IAST placeholder namespace.")
        matches = _resolve(_candidates(text, explicit_terms))
        if len(matches) > 9999:
            raise ProtectionError("A unit may contain at most 9999 protected spans.")
        spans: list[ProtectedSpan] = []
        pieces: list[str] = []
        cursor = 0
        for index, match in enumerate(matches, 1):
            placeholder = placeholder_for(index)
            pieces.extend((text[cursor:match.start], placeholder))
            spans.append(ProtectedSpan(
                placeholder=placeholder, original_text=text[match.start:match.end],
                category=match.category, start_position=match.start, end_position=match.end,
            ))
            cursor = match.end
        pieces.append(text[cursor:])
        return ProtectionResult(
            original_text=text, protected_text="".join(pieces), protected_spans=tuple(spans)
        )

    def _validate_mapping(self, result: ProtectionResult) -> ProtectionResult:
        try:
            result = ProtectionResult.model_validate(result)
        except ValidationError as exc:
            raise ProtectionError("Invalid protection mapping.") from exc
        if PLACEHOLDER_LIKE.search(result.original_text):
            raise ProtectionError("Original text contains the reserved placeholder namespace.")
        return result

    def check_integrity(
        self, translated_text: str, protection_result: ProtectionResult
    ) -> PlaceholderIntegrityReport:
        result = self._validate_mapping(protection_result)
        if not isinstance(translated_text, str):
            raise ProtectionError("Translated text must be a string.")
        return inspect_placeholders(translated_text, result)

    def restore(self, translated_text: str, protection_result: ProtectionResult) -> str:
        result = self._validate_mapping(protection_result)
        report = self.check_integrity(translated_text, result)
        if not report.is_valid:
            raise PlaceholderIntegrityError(report)
        if not translated_text.strip():
            raise ProtectionError("Translated text must not be blank.")
        mapping = {span.placeholder: span.original_text for span in result.protected_spans}
        # One substitution pass prevents cascading replacements or guessed repairs.
        return CANONICAL_PLACEHOLDER.sub(lambda match: mapping[match.group()], translated_text)
