"""The single source of truth for supported V1 translation directions."""
from app.domain.enums import Language
from app.domain.exceptions import UnsupportedLanguagePairError


def is_supported_pair(
    source_language: Language | str, target_language: Language | str
) -> bool:
    try:
        source = Language(source_language)
        target = Language(target_language)
    except (TypeError, ValueError):
        return False
    return source != target and Language.ENGLISH in (source, target)


def require_supported_pair(
    source_language: Language | str, target_language: Language | str
) -> None:
    if not is_supported_pair(source_language, target_language):
        raise UnsupportedLanguagePairError(
            "Unsupported language pair. V1 requires English paired with a "
            "different supported language ("
            + ", ".join(language.value for language in Language if language != Language.ENGLISH) + ")."
        )
