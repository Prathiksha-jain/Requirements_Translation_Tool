from typing import Any

import pytest
from pydantic import ValidationError

from app.protection.exceptions import PlaceholderIntegrityError, ProtectionError
from app.protection.models import ProtectionCategory as Category, ProtectionResult
from app.protection.protector import EngineeringTokenProtector

PROTECTOR = EngineeringTokenProtector()

TOKENS = [
    *[(token, Category.REQUIREMENT_ID) for token in (
        "REQ_BMS_102", "REQ-ABS-042", "REQ_001", "SYS-REQ-1204",
        "SW_REQ_0098", "BMS_REQ_102", "ENG-SYS-001")],
    *[(token, Category.DTC) for token in ("P0A7F", "P0420", "B1234", "C0035", "U0100")],
    *[(token, Category.HEX_VALUE) for token in ("0x7E0", "0x7df", "0xFF", "0X01A4")],
    *[(token, Category.NUMBER_WITH_UNIT) for token in (
        "500 ms", "80 km/h", "12 V", "5 A", "2.5 A", "20 °C", "250 kPa",
        "100 Nm", "4 MB", "1.5 GB", "10 Hz", "2 kHz", "100 MHz", "5 mm",
        "20 cm", "3.5 m", "120 km", "-20 °C", "+2.5 A", "1e3 Hz", "500\tms",
        "20\u00a0°C", "12V")],
    *[(token, Category.PERCENTAGE) for token in ("10%", "99.5%", "0.5 %")],
    *[(token, Category.TECHNICAL_IDENTIFIER) for token in (
        "VehicleSpeed_kph", "battery_soc", "CAN_ID", "ECU_01", "BMS_2",
        "ADC_CH1", "SENSOR_TEMP_01")],
    *[(token, Category.VERSION) for token in ("v1.2", "V2.0.1", "1.4.7")],
    *[(token, Category.URL) for token in (
        "https://internal.example/path?id=100", "http://server.local/spec",
        "https://internal.example/spec(v1.2)")],
    ("engineer@example.com", Category.EMAIL),
]


@pytest.mark.parametrize(("token", "category"), TOKENS)
def test_recognizers_exact_round_trip(token: str, category: Category) -> None:
    source = f"Before {token} after."
    result = PROTECTOR.protect(source)
    assert len(result.protected_spans) == 1
    span = result.protected_spans[0]
    assert span.category == category
    assert span.original_text == token
    assert source[span.start_position:span.end_position] == token
    assert result.protected_text == "Before __IAST_P0001__ after."
    assert PROTECTOR.restore(result.protected_text, result) == source


@pytest.mark.parametrize("expression", [
    "< 10%", ">= 80 km/h", "<= 12 V", "> 100 °C", "≥ 250 kPa",
    "≤ 500 ms", "= 2.5 A", "== 10%", "<10%", ">= -20 °C", "= 42",
])
def test_comparison_is_one_complete_span(expression: str) -> None:
    result = PROTECTOR.protect(f"signal {expression}, respond.")
    assert [span.original_text for span in result.protected_spans] == [expression]
    assert result.protected_spans[0].category == Category.COMPARISON_VALUE
    assert PROTECTOR.restore(result.protected_text, result) == result.original_text


def test_identifiers_and_comparison_do_not_overlap() -> None:
    result = PROTECTOR.protect("VehicleSpeed_kph >= 80 km/h")
    assert [s.original_text for s in result.protected_spans] == [
        "VehicleSpeed_kph", ">= 80 km/h",
    ]


@pytest.mark.parametrize("source", [
    "REQ_BMS_102: If SOC < 10%, the BMS shall issue DTC P0A7F within 500 ms.",
    "SYS-REQ-1204: If VehicleSpeed_kph >= 80 km/h, the ECU shall not deactivate AEB.",
    "SW_REQ_0098: The ECU shall transmit CAN_ID 0x7E0 every 100 ms.",
    "If battery voltage <= 12 V, DTC U0100 shall be stored.",
])
def test_realistic_requirements(source: str) -> None:
    result = PROTECTOR.protect(source, {"SOC", "BMS", "ECU", "AEB"})
    assert PROTECTOR.restore(result.protected_text, result) == source
    assert PROTECTOR.restore(result.protected_text, result).encode() == source.encode()
    assert result == PROTECTOR.protect(source, ["AEB", "ECU", "BMS", "SOC"])


@pytest.mark.parametrize("source", [
    "電圧が12 Vの場合、500 ms以内に応答する。",
    "电压12 V时，等待500 ms。",
    "電壓12 V時，等待500 ms。",
    "वोल्टेज 12 V होने पर 500 ms में जवाब दें।",
    "Si la tensión ≤ 12 V, responderá en 500 ms.",
])
def test_unicode_surroundings_preserved(source: str) -> None:
    result = PROTECTOR.protect(source)
    assert len(result.protected_spans) == 2
    assert PROTECTOR.restore(result.protected_text, result) == source


def test_explicit_terms_boundaries_and_case() -> None:
    source = "ECU CAN SOME/IP ASIL-D AEB CANCEL can"
    result = PROTECTOR.protect(source, {"ECU", "CAN", "SOME/IP", "ASIL-D", "AEB"})
    assert [s.original_text for s in result.protected_spans] == [
        "ECU", "CAN", "SOME/IP", "ASIL-D", "AEB",
    ]
    assert result.protected_text.endswith(" CANCEL can")
    assert PROTECTOR.restore(result.protected_text, result) == source


def test_longest_explicit_term_and_repeat_numbering() -> None:
    result = PROTECTOR.protect("CAN bus CAN 12 V 12 V", {"CAN", "CAN bus"})
    assert [s.original_text for s in result.protected_spans] == [
        "CAN bus", "CAN", "12 V", "12 V",
    ]
    assert [s.placeholder for s in result.protected_spans] == [
        "__IAST_P0001__", "__IAST_P0002__", "__IAST_P0003__", "__IAST_P0004__",
    ]


def test_url_priority_and_punctuation() -> None:
    source = "See (https://internal.example/REQ_BMS_102?id=100), engineer@example.com."
    result = PROTECTOR.protect(source, {"REQ_BMS_102", "internal", "engineer"})
    assert [s.category for s in result.protected_spans] == [Category.URL, Category.EMAIL]
    assert result.protected_text == "See (__IAST_P0001__), __IAST_P0002__."
    assert PROTECTOR.restore(result.protected_text, result) == source


@pytest.mark.parametrize("source", [
    "Normal WORDS ECU CAN AEB ABS AUTOSAR BMS SOC",
    "Three values 3.5 12 42 remain here.", "CANCEL", "xP0420 P0420x",
])
def test_conservative_nonmatches(source: str) -> None:
    result = PROTECTOR.protect(source)
    assert not result.protected_spans
    assert result.protected_text == source
    assert PROTECTOR.restore(source, result) == source


@pytest.mark.parametrize("source", ["", " ", "\t\r\n", "\u3000"])
def test_blank_source_rejected(source: str) -> None:
    with pytest.raises(ProtectionError, match="blank"):
        PROTECTOR.protect(source)


@pytest.mark.parametrize("terms", ["CAN", [""], [" "], [123]])
def test_invalid_explicit_terms(terms: Any) -> None:
    with pytest.raises(ProtectionError):
        PROTECTOR.protect("Text", terms)


@pytest.mark.parametrize("token", [
    "__IAST_P0001__", "__IAST_P001__", "IAST_P0001", "__IAST-P0001__",
    "__iast_p0001__", "__IAST_P99999__",
])
def test_reserved_source_rejected(token: str) -> None:
    with pytest.raises(ProtectionError, match="reserved"):
        PROTECTOR.protect(f"Text {token} text")


@pytest.mark.parametrize(("replacement", "field"), [
    ("", "missing"),
    ("__IAST_P0001__ __IAST_P0001__", "duplicated"),
    ("__IAST_P0001__ __IAST_P9999__", "unknown"),
    ("__IAST_P001__", "suspicious"),
    ("IAST_P0001", "suspicious"),
    ("__IAST-P0001__", "suspicious"),
    ("__iast_p0001__", "suspicious"),
])
def test_corruption_rejected_with_report(replacement: str, field: str) -> None:
    result = PROTECTOR.protect("Wait 500 ms.")
    corrupted = result.protected_text.replace("__IAST_P0001__", replacement)
    with pytest.raises(PlaceholderIntegrityError) as caught:
        PROTECTOR.restore(corrupted, result)
    assert not caught.value.report.is_valid
    assert getattr(caught.value.report, field)


def test_unknown_placeholder_without_expected_tokens() -> None:
    result = PROTECTOR.protect("Normal sentence.")
    with pytest.raises(PlaceholderIntegrityError) as caught:
        PROTECTOR.restore("Normal __IAST_P9999__ sentence.", result)
    assert caught.value.report.unknown == ("__IAST_P9999__",)


def test_restore_with_reordered_language_and_repeated_values() -> None:
    result = PROTECTOR.protect("Wait 500 ms at 12 V.")
    assert PROTECTOR.restore(
        "電圧__IAST_P0002__、遅延__IAST_P0001__。", result
    ) == "電圧12 V、遅延500 ms。"


@pytest.mark.parametrize("field", ["original_text", "protected_text", "protected_spans"])
def test_tampered_mapping_rejected(field: str) -> None:
    result = PROTECTOR.protect("Wait 500 ms.")
    updates = {
        "original_text": "Wait 600 ms.",
        "protected_text": "Wait __IAST_P0002__.",
        "protected_spans": (
            result.protected_spans[0].model_copy(update={"original_text": "600 ms"}),
        ),
    }
    tampered = result.model_copy(update={field: updates[field]})
    with pytest.raises(ProtectionError, match="mapping"):
        PROTECTOR.restore(result.protected_text, tampered)


def test_mapping_forbids_extras_and_mutation() -> None:
    result = PROTECTOR.protect("Wait 500 ms.")
    with pytest.raises(ValidationError):
        ProtectionResult(**result.model_dump(), unknown=True)
    with pytest.raises(ValidationError):
        result.protected_text = "changed"


def test_precedence_does_not_depend_on_recognizer_order(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.protection import protector
    source = "SYS-REQ-1204: VehicleSpeed_kph >= 80 km/h, U0100, 0x7E0."
    expected = PROTECTOR.protect(source)
    monkeypatch.setattr(protector, "RECOGNIZERS", tuple(reversed(protector.RECOGNIZERS)))
    assert PROTECTOR.protect(source) == expected


@pytest.mark.parametrize("corrupted", [
    "___IAST_P0001__", "__IAST_P0001___", "__IAST_P00010__",
    "__IAST_POOO1__", "__IAST_P0001__ __IAST_PXXXX__",
])
def test_additional_modified_placeholders_rejected(corrupted: str) -> None:
    result = PROTECTOR.protect("500 ms")
    with pytest.raises(PlaceholderIntegrityError):
        PROTECTOR.restore(corrupted, result)


def test_adjacent_and_reversed_placeholders_restore_without_guessing() -> None:
    result = PROTECTOR.protect("500 ms 12 V")
    assert PROTECTOR.restore("__IAST_P0001____IAST_P0002__", result) == "500 ms12 V"
    assert PROTECTOR.restore("__IAST_P0002____IAST_P0001__", result) == "12 V500 ms"


@pytest.mark.parametrize("source", ["1,500 ms", "2,5 A", ">= 1,500 ms"])
def test_unsupported_comma_numbers_are_not_partially_protected(source: str) -> None:
    result = PROTECTOR.protect(source)
    assert not result.protected_spans


def test_mapping_rejects_swapped_original_values() -> None:
    result = PROTECTOR.protect("500 ms 600 ms")
    first, second = result.protected_spans
    tampered = result.model_copy(update={"protected_spans": (
        first.model_copy(update={"original_text": second.original_text}),
        second.model_copy(update={"original_text": first.original_text}),
    )})
    with pytest.raises(ProtectionError, match="mapping"):
        PROTECTOR.restore(result.protected_text, tampered)


@pytest.mark.parametrize("source", [
    "__https://internal.example/path__",
    "_http://server.local/spec",
    "https://internal.example/path__ and 12 V",
])
def test_source_underscores_near_url_do_not_break_round_trip(source: str) -> None:
    result = PROTECTOR.protect(source)
    assert PROTECTOR.restore(result.protected_text, result) == source


@pytest.mark.parametrize("punctuation", [".", ",", ";", ":", "!", "。"])
def test_complete_comparison_before_sentence_punctuation(punctuation: str) -> None:
    source = "Respond if voltage <= 12 V" + punctuation
    result = PROTECTOR.protect(source)
    assert [s.original_text for s in result.protected_spans] == ["<= 12 V"]
    assert PROTECTOR.restore(result.protected_text, result) == source
