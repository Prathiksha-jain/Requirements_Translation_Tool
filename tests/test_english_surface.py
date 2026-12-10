"""Synthetic surface checks only: no model, network or semantic evaluator."""
import pytest

from app.domain.models import TranslationRequest, TranslationUnit
from app.protection.protector import EngineeringTokenProtector
from app.translation.english_quality import (
    EnglishSurfaceQualityError, validate_english_surface,
)


def request(source="A control requirement.", terms=()):
    protection = EngineeringTokenProtector().protect(source, terms)
    return TranslationRequest(
        unit=TranslationUnit(unit_id="surface-unit", source_text=protection.protected_text,
            source_language="es", target_language="en", source_reference={"source_type": "text"}),
        protected_values=tuple(span.original_text for span in protection.protected_spans),
        protected_semantics=tuple(span.semantic_type for span in protection.protected_spans),
    )


@pytest.mark.parametrize("text", [
    "The controller shall enable the feature when the condition is satisfied.",
    "When the condition is satisfied, the feature is enabled.",
    "The controller must not enable the feature until the condition is satisfied.",
    "The feature remains disabled while either condition is active.",
    "The controller may enable the feature.",
    "The controller should enable the feature.",
    "Control and Diagnostic Requirements",
    "PowerLimit is a title and MacDonald is a name.",
    "The ECU communicates over CAN.",
    "The café supports naïve façade descriptions.",
    "The cafe\u0301 label remains readable.",
    "Line one.\r\n\tLine two.",
    "- First requirement.\n- Second requirement.",
    "A condition (including a note) applies; [notes] may follow.",
    "A short eBPF or eBay token is outside the conservative compound pattern.",
])
def test_clean_english_surface_and_styles_pass(text):
    assert validate_english_surface(text, request()) is None


@pytest.mark.parametrize("char", ["\x00", "\x07", "\x0c", "\x7f", "\x85", "\u200b", "\u200d", "\u202e", "\ufeff", "\u00ad", "\ud800"])
def test_control_and_format_characters_fail(char):
    with pytest.raises(EnglishSurfaceQualityError) as error:
        validate_english_surface("The feature" + char + " shall continue.", request())
    assert error.value.code == "CONTROL_CHARACTER"


def test_replacement_character_fails_without_exposing_candidate():
    candidate = "Private candidate \ufffd remains."
    with pytest.raises(EnglishSurfaceQualityError) as error:
        validate_english_surface(candidate, request())
    assert error.value.code == "REPLACEMENT_CHARACTER"
    assert str(error.value) == error.value.code and candidate not in str(error.value)


@pytest.mark.parametrize("letter", ["Ω", "Ж", "漢", "م", "क"])
def test_unprotected_non_latin_letters_fail(letter):
    with pytest.raises(EnglishSurfaceQualityError) as error:
        validate_english_surface("The feature " + letter + " shall continue.", request())
    assert error.value.code == "NON_LATIN_PROSE"


@pytest.mark.parametrize("source,terms", [
    ("Use α_NODE at 7 µA.", ("α_NODE",)),
    ("Use δοκιμή as an immutable term.", ("δοκιμή",)),
    ("Use NODE_ALPHA >= 7 µA.", ()),
    ("Use DTC P0123 within 9 ms.", ()),
    ("Use https://example.invalid/controlLoop and NODE_ALPHA.", ()),
    ("Use ModuleDelta exactly.", ("ModuleDelta",)),
])
def test_protected_technical_metadata_is_not_surface_prose(source, terms):
    unit_request = request(source, terms)
    slots = " ".join(f"__IAST_P{index:04d}__" for index in range(1, len(unit_request.protected_values) + 1))
    assert validate_english_surface(slots + " shall remain exact.", unit_request) is None


@pytest.mark.parametrize("word", ["controlLoop", "torqueBudget", "enableFeature", "shallNotEnable"])
def test_new_lower_camel_artifacts_fail(word):
    with pytest.raises(EnglishSurfaceQualityError) as error:
        validate_english_surface("The " + word + " shall continue.", request())
    assert error.value.code == "GENERATED_COMPOUND_CASE"


def test_exact_source_camel_words_remain_allowed():
    unit_request = request("Use controlLoop and torqueBudget to proceed.")
    assert validate_english_surface("The controlLoop uses torqueBudget.", unit_request) is None


def test_exact_protected_metadata_camel_word_remains_allowed():
    unit_request = request("Use controlLoop to proceed.", ("controlLoop",))
    assert "controlLoop" not in unit_request.unit.source_text
    assert validate_english_surface("The controlLoop shall proceed.", unit_request) is None


@pytest.mark.parametrize("source,candidate", [
    ("Use ControlLoop.", "controlLoop shall proceed."),
    ("Use controlLoopExtra.", "controlLoop shall proceed."),
    ("Use controlLoop.", "controlLoopExtra shall proceed."),
])
def test_source_exception_requires_exact_whole_word(source, candidate):
    with pytest.raises(EnglishSurfaceQualityError) as error:
        validate_english_surface(candidate, request(source))
    assert error.value.code == "GENERATED_COMPOUND_CASE"


@pytest.mark.parametrize("candidate", [
    "<|im_start|>assistant", "<|im_end|>", "<|eot_id|>",
    "[INST] Proceed.", "[/INST]", "<<SYS>> Proceed.", "<</SYS>>", "<s> Proceed.", "</s>",
    "The feature __IAST_P001__ shall continue.",
])
def test_reserved_chat_and_malformed_internal_tokens_fail(candidate):
    with pytest.raises(EnglishSurfaceQualityError) as error:
        validate_english_surface(candidate, request())
    assert error.value.code == "RESERVED_TOKEN"


@pytest.mark.parametrize("candidate", [
    "Translation: The feature shall continue.",
    "Here is the translation: The feature shall continue.",
    "The feature shall continue.\nExplanation: More text.",
    "```The feature shall continue.```", "**The feature shall continue.**",
    "# The feature shall continue.", "<think>Internal text.</think>The feature shall continue.",
])
def test_model_wrapper_and_format_residue_fail(candidate):
    with pytest.raises(EnglishSurfaceQualityError) as error:
        validate_english_surface(candidate, request())
    assert error.value.code == "FORMAT_RESIDUE"
