"""Glossary, translation memory, meaning check, model profiles and inline slots."""
import json

import pytest

from app.config import Settings
from app.domain.models import TranslationUnit
from app.memory.store import TranslationMemory, memory_instruction
from app.terminology.glossary import Glossary, RequiredTerm, term_present, terminology_instruction
from app.translation.guidance import Guidance, current_guidance, use_guidance
from app.translation.profiles import PROFILES, auto_gpu_layers, resolve_gpu_layers
from app.translation.structured.ordered import inline_to_parts, parse_ordered
from app.translation.structured.slots import StructuredOutputError, split_source
from app.validation.meaning import JUDGE_GRAMMAR, check_meaning, parse_verdict, summary
from app.web.prototype import PrototypeTranslator


@pytest.fixture
def glossary(tmp_path):
    return Glossary(tmp_path / "glossary.json")


@pytest.fixture
def memory(tmp_path):
    return TranslationMemory(tmp_path / "memory.sqlite3")


# Glossary ---------------------------------------------------------------

def test_seed_glossary_has_required_examples(glossary):
    entries = {entry["en"]: entry for entry in glossary.entries()}
    assert entries["fallback mode"]["de"] == "Rückfallmodus"
    assert entries["fallback mode"]["ja"] == "フォールバックモード"
    assert entries["brake pedal switch"]["de"] == "Bremspedalschalter"
    assert all(entry["origin"] == "seed" for entry in entries.values())


def test_longest_term_wins(glossary):
    terms = glossary.required_terms("The brake pedal switch and the brake pedal are checked.", "en", "de")
    assert [term.target for term in terms] == ["Bremspedalschalter", "Bremspedal"]
    only_switch = glossary.required_terms("Read the brake pedal switch.", "en", "de")
    assert [term.target for term in only_switch] == ["Bremspedalschalter"]


def test_terms_match_plural_and_case(glossary):
    assert glossary.required_terms("Both Warning Lamps shall flash.", "en", "fr")[0].target == "témoin d'alerte"


def test_terms_for_reverse_direction(glossary):
    terms = glossary.required_terms("ECUはフォールバックモードに移行しなければならない。", "ja", "en")
    assert terms == [RequiredTerm("フォールバックモード", "fallback mode")]
    german = glossary.required_terms("Das Steuergerät muss in den Rückfallmodus wechseln.", "de", "en")
    assert {term.target for term in german} == {"fallback mode", "control unit"}


def test_missing_terms_with_inflection(glossary):
    terms = [RequiredTerm("brake pedal switch", "Bremspedalschalter"), RequiredTerm("fallback mode", "Rückfallmodus")]
    text = "Wenn das Signal des Bremspedalschalters ungültig ist, muss die ECU in den Notlauf wechseln."
    assert Glossary.missing_terms(terms, text, "de") == [terms[1]]
    assert term_present("フォールバックモード", "ECUはフォールバックモードに移行する。", "ja")
    assert not term_present("Bremspedal", "Pedal", "de")


def test_local_edits_override_and_delete(glossary):
    glossary.save_entry({"en": "Fallback Mode", "de": "Ersatzbetrieb"})
    entry = next(e for e in glossary.entries() if e["en"].lower() == "fallback mode")
    assert entry["de"] == "Ersatzbetrieb" and entry["ja"] == "フォールバックモード" and entry["origin"] == "local"
    glossary.delete_entry("fallback mode")
    assert all(e["en"].lower() != "fallback mode" for e in glossary.entries())
    with pytest.raises(ValueError):
        glossary.save_entry({"en": " "})


def test_terminology_instruction():
    assert terminology_instruction([]) == ""
    text = terminology_instruction([RequiredTerm("fallback mode", "Rückfallmodus")])
    assert '"fallback mode" → "Rückfallmodus"' in text


# Translation memory -----------------------------------------------------

def test_memory_exact_and_similar(memory):
    assert memory.exact("en", "de", "anything") is None and memory.count() == 0
    memory.add("en", "de", "The ECU shall  set DTC U0129.", "Die ECU muss DTC U0129 setzen.", "test")
    hit = memory.exact("en", "de", "The ECU shall set DTC U0129.")
    assert hit["target_text"] == "Die ECU muss DTC U0129 setzen." and hit["score"] == 1.0
    assert memory.exact("en", "fr", "The ECU shall set DTC U0129.") is None
    similar = memory.similar("en", "de", "The ECU shall set DTC U0130.")
    assert similar and similar[0]["score"] > 0.9
    assert memory.similar("en", "de", "Completely different text about seats.") == []
    memory.add("en", "de", "The ECU shall set DTC U0129.", "Das Steuergerät muss DTC U0129 setzen.", "test")
    assert memory.count() == 1 and memory.exact("en", "de", "The ECU shall set DTC U0129.")["target_text"].startswith("Das")
    memory.delete(memory.entries()[0]["id"])
    assert memory.count() == 0
    with pytest.raises(ValueError):
        memory.add("en", "de", " ", "x", "test")


def test_memory_instruction():
    assert memory_instruction([]) == ""
    assert "Approved translation: B" in memory_instruction([{"source_text": "A", "target_text": "B"}])


def test_guidance_is_scoped():
    assert current_guidance() == Guidance()
    guidance = Guidance(terms=(RequiredTerm("a", "b"),), feedback=("Lost 'more than'.",))
    with use_guidance(guidance):
        assert current_guidance() is guidance
        assert "Lost 'more than'." in guidance.instruction()
    assert current_guidance() == Guidance()


# Model profiles and GPU placement --------------------------------------

def test_profiles():
    assert PROFILES["qwen"].slot_mode == "json" and PROFILES["qwen"].assistant_prefix == ""
    assert PROFILES["qwen14b"].slot_mode == "inline"
    assert PROFILES["qwen14b"].assistant_prefix == "<think>\n\n</think>\n\n"


def test_auto_gpu_layers_leaves_reserve():
    small, large = 2_889_512_000, 10_514_569_568
    assert auto_gpu_layers(small, 36, 4096, reserve_mib=1200, free_mib=5500) == -1
    partial = auto_gpu_layers(large, 40, 4096, reserve_mib=1200, free_mib=5500)
    assert 0 < partial < 40
    assert auto_gpu_layers(large, 40, 4096, reserve_mib=1200, free_mib=24000) == -1
    assert auto_gpu_layers(large, 40, 4096, reserve_mib=1200, free_mib=1500) == 0
    assert auto_gpu_layers(large, 40, 4096, reserve_mib=1200, free_mib=None) == 0


def test_resolve_gpu_layers(tmp_path):
    model = tmp_path / "model.gguf"
    model.write_bytes(b"GGUF")
    assert resolve_gpu_layers(-1, model, PROFILES["qwen"], 4096, 1200) == -1
    assert resolve_gpu_layers("auto", model, PROFILES["qwen"], 4096, 1200, free_mib=5000) == -1
    assert resolve_gpu_layers("auto", model, PROFILES["qwen"], 4096, 1200, free_mib=100) == 0


def test_gpu_layer_settings_validation():
    assert Settings(_env_file=None, qwen_gpu_layers="auto").qwen_gpu_layers == "auto"
    assert Settings(_env_file=None, qwen14_gpu_layers=12).qwen14_gpu_layers == 12
    with pytest.raises(ValueError):
        Settings(_env_file=None, qwen_gpu_layers=-2)


def test_default_engine_prefers_installed_14b(tmp_path):
    settings = Settings(_env_file=None, qwen14_model_dir=tmp_path)
    translator = PrototypeTranslator(settings)
    assert translator.default_engine() == "qwen"
    for name in ("model.gguf", "model_manifest.json"):
        (tmp_path / name).write_text("x")
    assert translator.default_engine() == "qwen14b"
    state = translator.availability()
    assert state["engine"] == "qwen14b" and {e["engine"] for e in state["engines"]} == {"qwen", "qwen14b"}
    assert PrototypeTranslator(Settings(_env_file=None, qwen14_model_dir=tmp_path, default_engine="qwen")).default_engine() == "qwen"


# Inline slots -----------------------------------------------------------

def test_inline_to_parts_round_trip():
    plan = split_source("Within __IAST_P0001__, send __IAST_P0002__.")
    raw = inline_to_parts("在[S1]内发送[S2]。\n")
    assert json.loads(raw)["parts"] == [{"t": "在"}, {"s": "S1"}, {"t": "内发送"}, {"s": "S2"}, {"t": "。"}]
    result = parse_ordered(raw, plan, ("10 ms", "0x01"))
    assert result.parts == ("在", 1, "内发送", 2, "。")


def test_inline_adjacent_and_missing_slots():
    plan = split_source("Set __IAST_P0001__ __IAST_P0002__ now.")
    assert parse_ordered(inline_to_parts("Setze [S2][S1] jetzt."), plan, ("A_SIG", "B_SIG")).parts == ("Setze ", 2, "", 1, " jetzt.")
    with pytest.raises(StructuredOutputError):
        parse_ordered(inline_to_parts("Setze [S1] jetzt."), plan, ("A_SIG", "B_SIG"))
    with pytest.raises(StructuredOutputError):
        parse_ordered(inline_to_parts("Setze [S1] [S1] [S2]."), plan, ("A_SIG", "B_SIG"))


# Meaning check ----------------------------------------------------------

def test_parse_verdict():
    assert parse_verdict('{"verdict":"same","issues":["x"]}') == {"verdict": "same", "issues": []}
    assert parse_verdict('{"verdict":"different","issues":["Lost negation."]}')["issues"] == ["Lost negation."]
    with pytest.raises(ValueError):
        parse_verdict('{"verdict":"maybe","issues":[]}')


def test_summary_text():
    assert summary({"verdict": "same", "issues": []}).startswith("Meaning check passed")
    assert summary({"verdict": "different", "issues": ["Lost 'not'."]}) == "Possible meaning difference: Lost 'not'."


def test_judge_grammar_compiles():
    llama_cpp = pytest.importorskip("llama_cpp")
    assert llama_cpp.LlamaGrammar.from_string(JUDGE_GRAMMAR, verbose=False)


class FakeRuntime:
    def __init__(self, content):
        self.content = content
        self.calls = []

    def create_chat_completion(self, **kwargs):
        self.calls.append(kwargs)
        return {"choices": [{"finish_reason": "stop", "message": {"content": self.content}}]}


class FakeEngine:
    def __init__(self, content):
        from threading import Lock
        from types import SimpleNamespace
        self._lock = Lock()
        self._runtime = FakeRuntime(content)
        self.decoding = SimpleNamespace(seed=42)


def test_check_meaning(monkeypatch):
    import app.validation.meaning as meaning
    monkeypatch.setattr(meaning, "judge", lambda engine, original, back, language, translation="": parse_verdict(engine._runtime.content))
    engine = FakeEngine('{"verdict":"different","issues":["The limit changed from more than to at least."]}')
    result = check_meaning(lambda: "back text", engine, "original", "en")
    assert result["verdict"] == "different" and result["back_translation"] == "back text"
    assert "at least" in result["summary"]
    failed = check_meaning(lambda: (_ for _ in ()).throw(RuntimeError("x")), engine, "original", "en")
    assert failed["verdict"] == "unavailable" and failed["back_translation"] is None


# Prototype translator integration --------------------------------------

def test_translation_memory_short_circuits_model(tmp_path):
    settings = Settings(_env_file=None, translation_memory_path=tmp_path / "m.sqlite3",
                        glossary_path=tmp_path / "g.json")
    translator = PrototypeTranslator(settings)
    translator.memory.add("en", "de", "The ECU shall set DTC U0129.", "Die ECU muss DTC U0129 setzen.", "test")

    def never(*args):
        raise AssertionError("model must not load for an exact memory match")
    translator._get_engine = never
    unit = TranslationUnit(unit_id="u", source_text="The ECU shall set DTC U0129.", source_language="en",
                           target_language="de", source_reference={"source_type": "text"})
    result = translator.translate(unit, ())
    assert result["origin"] == "translation_memory" and result["translated_text"] == "Die ECU muss DTC U0129 setzen."
    with pytest.raises(AssertionError):
        translator.translate(unit, (), use_memory=False)


def test_glossary_and_memory_api(api_client):
    response = api_client.get("/api/v1/glossary")
    assert response.status_code == 200 and len(response.json()["terms"]) >= 40
    saved = api_client.put("/api/v1/glossary", json={"en": "wake-up line", "de": "Weckleitung", "zh-Hans": "唤醒线"})
    assert saved.status_code == 200 and saved.json()["zh-Hans"] == "唤醒线"
    assert any(t["en"] == "wake-up line" for t in api_client.get("/api/v1/glossary").json()["terms"])
    assert api_client.delete("/api/v1/glossary", params={"en": "wake-up line"}).status_code == 204
    added = api_client.post("/api/v1/memory", json={"source_language": "en", "target_language": "de",
                                                    "source_text": "A.", "target_text": "B."})
    assert added.status_code == 201 and added.json()["count"] >= 1
    assert api_client.post("/api/v1/memory", json={"source_language": "de", "target_language": "ja",
                                                   "source_text": "A.", "target_text": "B."}).status_code == 422
    entries = api_client.get("/api/v1/memory").json()["entries"]
    assert api_client.delete(f"/api/v1/memory/{entries[0]['id']}").status_code == 204


def test_engines_endpoint_lists_models(api_client):
    data = api_client.get("/api/v1/engines").json()
    assert {e["engine"] for e in data["engines"]} == {"qwen", "qwen14b"}


def test_prohibitions_count_as_obligations():
    from app.translation.language_quality import modality_problem
    source = "The parking brake shall not be released."
    assert modality_problem(source, "Die Feststellbremse darf nicht gelöst werden.", "en", "de") is None
    assert modality_problem(source, "パーキングブレーキを解除してはならない。", "en", "ja") is None
    assert modality_problem(source, "驻车制动不得释放。", "en", "zh-Hans") is None
    assert modality_problem(source, "주차 브레이크를 해제해서는 안 된다.", "en", "ko") is None
    assert modality_problem(source, "Die Feststellbremse wird gelöst.", "en", "de") == "MODALITY_WEAKENED"


def test_recommendation_and_permission_strength():
    from app.translation.language_quality import strength_problem, review_warnings
    source = "CTRL_PSI は、DIAG_OMEGA の履歴を 7 h 保持することが望ましい。"
    assert strength_problem(source, "CTRL_PSI shall retain the history.", "ja", "en") == "RECOMMENDATION_CHANGED"
    assert strength_problem(source, "CTRL_PSI should retain the history.", "ja", "en") is None
    assert strength_problem("The ECU may log data.", "Das Steuergerät muss Daten speichern.", "en", "de") == "PERMISSION_CHANGED"
    assert strength_problem("The ECU may log data.", "Das Steuergerät darf Daten speichern.", "en", "de") is None
    assert any("recommendation" in w for w in review_warnings(source, "CTRL_PSI shall retain the history of DIAG_OMEGA for 7 h.", "ja", "en"))


class StubResult:
    def __init__(self, text):
        self.translated_text = text

    def model_dump(self, mode="json"):
        return {"translated_text": self.translated_text}


def test_strength_retry_and_fallback(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.domain.exceptions import EngineOutputError
    settings = Settings(_env_file=None, qwen14_model_dir=tmp_path, translation_memory_path=tmp_path / "m.db",
                        glossary_path=tmp_path / "g.json")
    for name in ("model.gguf", "model_manifest.json"):
        (tmp_path / name).write_text("x")
    translator = PrototypeTranslator(settings)
    big = SimpleNamespace(name="big", metadata=SimpleNamespace(model_load_duration_ms=0))
    small = SimpleNamespace(name="small", metadata=SimpleNamespace(model_load_duration_ms=0))
    monkeypatch.setattr(translator, "_get_engine", lambda key: big if key == "qwen14b" else small)
    feedback_seen = []

    def attempt(model, unit, terms, guidance):
        feedback_seen.append((model.name, guidance.feedback))
        if model.name == "big":
            raise EngineOutputError("OUTPUT_CONTRACT", "")
        text = "CTRL_PSI should keep it." if guidance.feedback else "CTRL_PSI shall keep it."
        return StubResult(text), [text], []
    monkeypatch.setattr(translator, "_attempt", attempt)
    unit = TranslationUnit(unit_id="u", source_text="CTRL_PSI は履歴を保持することが望ましい。", source_language="ja",
                           target_language="en", source_reference={"source_type": "text"})
    result = translator.translate(unit, ())
    assert result["fallback_from"] == "qwen14b" and result["engine"] == "qwen"
    assert result["translated_text"] == "CTRL_PSI should keep it." and result["strength_corrected"]
    assert result["strength_problem"] is None
    assert [name for name, _ in feedback_seen] == ["big", "small", "small"]


def test_boundary_hints_spell_out_inclusive_japanese_and_korean():
    from app.translation.language_quality import boundary_hints
    hints = boundary_hints("バッテリー電圧が9 V以上16 V以下、200 msを超えて", "ja")
    assert any("at least 9 V" in hint for hint in hints)
    assert any("at most 16 V" in hint for hint in hints)
    assert any("200 ms" in hint and "strict" in hint for hint in hints)
    assert any("at least 9 V" in hint for hint in boundary_hints("배터리 전압이 9 V 이상", "ko"))
    assert boundary_hints("The ECU shall start.", "en") == ()


def test_guidance_hints_are_not_presented_as_earlier_errors():
    from app.translation.guidance import Guidance
    text = Guidance(hints=("Comparison boundary: x",)).instruction()
    assert "Read these source phrases exactly" in text and "earlier translation" not in text


def test_pdf_wrap_keeps_space_between_number_and_unit():
    from app.documents.pdf import _join_visual_wrap
    assert _join_visual_wrap("信号が200", "msを超えて") == "信号が200 msを超えて"
    assert _join_visual_wrap("FUNC_", "CHARGE") == "FUNC_CHARGE"


def test_uppercase_document_code_is_protected():
    from app.protection.patterns import RECOGNIZERS
    from app.protection.models import ProtectionCategory
    pattern = next(r.pattern for r in RECOGNIZERS if r.category == ProtectionCategory.REQUIREMENT_ID)
    assert pattern.search("IAST-TP-JA 1 / 2").group() == "IAST-TP-JA"
    assert pattern.search("a well-known fact") is None


def test_pdf_wrap_keeps_word_before_identifier_separate():
    from app.documents.pdf import _join_visual_wrap
    assert _join_visual_wrap("muss die ECU", "FUNC_BOOST deaktivieren.") == "muss die ECU FUNC_BOOST deaktivieren."
    assert _join_visual_wrap("BRK_PDL_", "SW") == "BRK_PDL_SW"


def test_negated_permission_is_a_prohibition_not_a_permission():
    from app.translation.language_quality import strength_problem
    assert strength_problem("Die Bremse darf nicht gelöst werden.", "The brake shall not be released.", "de", "en") is None
    assert strength_problem("Das Display darf den Wert anzeigen.", "The display shall show the value.", "de", "en") == "PERMISSION_CHANGED"


def test_judge_that_calls_every_point_equivalent_is_only_minor():
    import json
    from app.validation.meaning import parse_verdict
    raw = json.dumps({"verdict": "different", "issues": ["'prüfen' vs 'überprüfen' is equivalent.",
                                                          "'losfährt' is slightly different in nuance but does not change the implementation."]})
    assert parse_verdict(raw)["verdict"] == "minor"
    raw = json.dumps({"verdict": "different", "issues": ["'at least' became 'more than'."]})
    assert parse_verdict(raw)["verdict"] == "different"


def test_inline_prompt_without_slots_forbids_markers():
    from app.domain.models import TranslationRequest, TranslationUnit
    from app.translation.structured.ordered_prompt import inline_messages
    unit = TranslationUnit(unit_id="u", source_text="Store entries for 30 days.", source_language="en",
                           target_language="ko", source_reference={"source_type": "text"})
    conversation = inline_messages(TranslationRequest(unit=unit), unit.source_text)
    assert "never write [S1]" in conversation[1]["content"]


def test_while_must_not_become_until():
    from app.translation.language_quality import timing_problem, while_hints
    fr = "Le frein ne doit pas être desserré tant que la vitesse est inférieure à 3 km/h."
    assert timing_problem(fr, "The brake shall not be released until the speed is less than 3 km/h.", "fr", "en") == "WHILE_BECAME_UNTIL"
    assert timing_problem(fr, "The brake shall not be released while the speed is less than 3 km/h.", "fr", "en") is None
    assert timing_problem("finché non arriva", "until it arrives", "it", "en") is None
    assert "never 'until'" in while_hints(fr, "fr")[0]


def test_english_shared_modal_is_not_weakened_obligation():
    from app.translation.language_quality import modality_problem
    hi = "ECU को फॉलबैक मोड में जाना होगा और DTC सेट करना होगा।"
    assert modality_problem(hi, "The ECU shall enter fallback mode and set the DTC.", "hi", "en") is None
    assert modality_problem(hi, "The ECU enters fallback mode and sets the DTC.", "hi", "en") == "MODALITY_WEAKENED"


def test_dropped_comparison_is_caught_but_time_limits_are_not_forced():
    from app.translation.language_quality import boundary_problem
    assert boundary_problem("If the signal is invalid for more than 200 ms", "信号が200 ms間無効な場合", "en", "ja") == "COMPARISON_MISSING"
    assert boundary_problem("Wenn das Signal länger als 200 ms ungültig ist", "If the signal is invalid for longer than 200 ms", "de", "en") is None
    assert boundary_problem("send within 50 ms", "50 msで送信する", "en", "ja") is None
    assert boundary_problem("50 ms以内に送信", "send within 50 ms", "ja", "en") is None


def test_broken_japanese_modal_ending_is_caught():
    from app.translation.language_quality import grammar_problem
    assert grammar_problem("", "ECUはFUNC_BOOSTを無効にするしなければならない。", "en", "ja") == "BROKEN_GRAMMAR"
    assert grammar_problem("", "ECUはFUNC_BOOSTを無効にしなければならない。", "en", "ja") is None


def test_japanese_wraps_join_without_a_space():
    from app.documents.pdf import _join_visual_wrap as join
    assert join("フェールセー", "フ") == "フェールセーフ"
    assert join("判定し、E", "NG_SPEED_SIGを") == "判定し、ENG_SPEED_SIGを"
    assert join("muss die ECU", "FUNC_BOOST") == "muss die ECU FUNC_BOOST"
    assert join("차량이", "움직이기") == "차량이 움직이기"


def test_japanese_ika_without_a_value_is_not_a_comparison():
    from app.translation.language_quality import boundary_problem as check
    assert check("ECU（以下「本ECU」という。）の要求を定める。", "It defines the ECU (hereinafter this ECU).", "ja", "en") is None
    assert check("2 MPa以上であり、かつ5 km/h以下の場合", "2 MPa or more and 5 km/h or less", "ja", "en") is None
    assert check("9 V以上16 V以下", "more than 9 V", "ja", "en") is not None


def test_english_phrase_hints_and_known_mistranslations():
    from app.translation.language_quality import english_phrase_hints, phrase_problem
    source = "If either A exceeds 110 °C or B is below 8 V for 2 s without interruption"
    assert any("Si se cumple" in hint for hint in english_phrase_hints(source, "en", "es"))
    assert english_phrase_hints(source, "ja", "en") == ()
    assert phrase_problem(source, "Si bien A supera 110 °C o B es inferior a 8 V", "en", "es") == "PHRASE_WRONG"
    assert phrase_problem(source, "Wenn A 110 °C überschreitet oder B 8 V unterliegt", "en", "de") == "PHRASE_WRONG"
    good = "Wenn entweder A 110 °C überschreitet oder B unter 8 V liegt"
    assert phrase_problem(source, good, "en", "de") is None
    missing = phrase_problem("X exceeds 4 m/s² and Y is greater than 90°", "X 4 m/s² überschreitet und Y 90° beträgt", "en", "de")
    assert missing == "COMPARISON_MISSING"


def test_recommendation_must_not_gain_a_shall():
    from app.translation.language_quality import boundary_problem, japanese_modal_hints, strength_problem
    ja = "BMSは両者を比較し、異常と判定することが望ましい。"
    assert strength_problem(ja, "The BMS shall compare both, and it is desirable to determine an error.", "ja", "en") == "RECOMMENDATION_CHANGED"
    assert strength_problem(ja, "The BMS should compare both and determine an error.", "ja", "en") is None
    assert len(japanese_modal_hints(ja, "ja", "en")) == 1
    assert "shall" in japanese_modal_hints("発火を防止すること。", "ja", "en")[0]
    assert boundary_problem("状態からの復帰は、次回ONまで行わない", "Recovery shall not occur until next ON", "ja", "en") is None


def test_japanese_document_wording_and_descriptive_endings():
    from app.translation.language_quality import japanese_modal_hints, modality_problem
    assert any("this document" in h for h in japanese_modal_hints("本書は要求を定めるものとする。", "ja", "en"))
    assert any("Extended" in h for h in japanese_modal_hints("拡張", "ja", "en"))
    assert not japanese_modal_hints("機能を拡張する。", "ja", "en")
    assert modality_problem("本書は要求を定めるものとする。", "This document defines the requirements.", "ja", "en") is None
    assert modality_problem("停止中に限り許可するものとする。", "It is permitted only when stopped.", "ja", "en") is None
    assert modality_problem("停止中に限り許可するものとする。", "It is permitted when stopped.", "ja", "en") == "MODALITY_WEAKENED"
    assert modality_problem("発火を防止すること。", "To prevent ignition.", "ja", "en") == "MODALITY_WEAKENED"
