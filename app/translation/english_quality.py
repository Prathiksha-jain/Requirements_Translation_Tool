"""Conservative English surface checks, separate from literal integrity.

These checks identify observable output artifacts. They neither evaluate the
meaning of a translation nor edit model text. Immutable technical slots are
excluded before examining prose.
"""
import re
import unicodedata

from app.domain.models import TranslationRequest
from app.protection.patterns import CANONICAL_PLACEHOLDER, PLACEHOLDER_LIKE
from app.translation.qwen import WRAPPER as OUTPUT_WRAPPER
from app.translation.structured.ordered import WRAPPER as PROSE_WRAPPER


ASCII_WORD = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z]+(?![A-Za-z0-9_])")
LOWER_CAMEL = re.compile(r"[a-z]{2,}(?:[A-Z][a-z]{2,})+")
TEMPLATE_CONTROL = re.compile(
    r"<\||\|>|\[\s*/?\s*INST\s*\]|<<\s*/?\s*SYS\s*>>|<\s*/?\s*s\s*>",
    re.IGNORECASE,
)


class EnglishSurfaceQualityError(ValueError):
    """A public-safe reason code, without the candidate or protected values."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def validate_english_surface(text: str, request: TranslationRequest) -> None:
    """Check canonical English prose without changing it or its technical slots."""
    prose = CANONICAL_PLACEHOLDER.sub(" ", text)
    if "\ufffd" in prose:
        raise EnglishSurfaceQualityError("REPLACEMENT_CHARACTER")
    for char in prose:
        category = unicodedata.category(char)
        if category in ("Cf", "Cs") or (category == "Cc" and char not in "\n\r\t"):
            raise EnglishSurfaceQualityError("CONTROL_CHARACTER")

    # Compatibility normalization is detection-only. The output remains exact.
    normalized = unicodedata.normalize("NFKC", prose)
    if TEMPLATE_CONTROL.search(normalized) or PLACEHOLDER_LIKE.search(normalized):
        raise EnglishSurfaceQualityError("RESERVED_TOKEN")
    if OUTPUT_WRAPPER.search(normalized) or PROSE_WRAPPER.search(normalized):
        raise EnglishSurfaceQualityError("FORMAT_RESIDUE")
    for char in prose:
        if unicodedata.category(char).startswith("L") and "LATIN" not in unicodedata.name(char, ""):
            raise EnglishSurfaceQualityError("NON_LATIN_PROSE")

    # Allow technical words actually present in the source or its immutable
    # metadata. Matching stays exact, with no name dictionary or fuzzy matching.
    source_words = set(ASCII_WORD.findall(request.unit.source_text))
    for value in request.protected_values:
        source_words.update(ASCII_WORD.findall(value))
    if any(LOWER_CAMEL.fullmatch(word) and word not in source_words
           for word in ASCII_WORD.findall(prose)):
        raise EnglishSurfaceQualityError("GENERATED_COMPOUND_CASE")

    # Copied source (e.g. Spanish returned unchanged) or source-language output.
    from app.translation.language_quality import language_problem
    problem = language_problem(CANONICAL_PLACEHOLDER.sub(" ", request.unit.source_text), prose,
                               str(request.unit.source_language), "en")
    if problem:
        raise EnglishSurfaceQualityError(problem)
