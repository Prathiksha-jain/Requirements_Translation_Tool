from itertools import product

import pytest

from app.domain.enums import Language, language_display_name
from app.domain.exceptions import UnsupportedLanguagePairError
from app.domain.languages import is_supported_pair, require_supported_pair

EXPECTED_NAMES = {
    "en": "English", "ja": "Japanese", "zh-Hans": "Simplified Chinese",
    "zh-Hant": "Traditional Chinese", "hi": "Hindi", "es": "Spanish",
    "de": "German", "fr": "French", "it": "Italian", "pt": "Portuguese", "ko": "Korean",
}
ALLOWED = {pair for code in EXPECTED_NAMES if code != "en"
           for pair in (("en", code), (code, "en"))}


def test_exact_codes_and_names() -> None:
    assert {language.value for language in Language} == set(EXPECTED_NAMES)
    for code, name in EXPECTED_NAMES.items():
        assert language_display_name(code) == name
        assert language_display_name(Language(code)) == name


@pytest.mark.parametrize(("source", "target"), list(product(EXPECTED_NAMES, repeat=2)))
def test_all_language_directions(source: str, target: str) -> None:
    if (source, target) in ALLOWED:
        assert is_supported_pair(source, target)
        require_supported_pair(source, target)
    else:
        assert not is_supported_pair(source, target)
        with pytest.raises(UnsupportedLanguagePairError, match="English"):
            require_supported_pair(source, target)


@pytest.mark.parametrize("code", ["zh", "auto", "xx", "EN", ""])
def test_unknown_codes_rejected(code: str) -> None:
    assert not is_supported_pair(code, "en")
    assert not is_supported_pair("en", code)
    with pytest.raises(ValueError):
        language_display_name(code)
