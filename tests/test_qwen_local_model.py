"""Explicit installed-Qwen checks under the unchanged outbound socket guard."""
import pytest
from app.config import Settings
from app.translation.qwen import QwenTranslationEngine
from app.translation.service import TranslationService
from app.domain.models import TranslationUnit, TranslationRequest

pytestmark=pytest.mark.qwen_local_model
_cached_engine=None

@pytest.fixture
def engine(prohibit_network):
    global _cached_engine
    if _cached_engine is None:
        _cached_engine=QwenTranslationEngine(Settings().qwen_model_dir, prompt_id=Settings().qwen_prompt_id)
    return _cached_engine

def unit(target="ja",text="The lamp shall illuminate."):
    return TranslationUnit(unit_id="Q-REAL",source_language="en",target_language=target,
        source_text=text,source_reference={"source_type":"text"})

def test_real_direct_offline(engine):
    result=engine.translate(TranslationRequest(unit=unit()))
    assert result.translated_text.strip()
    assert engine.metadata.model.quantization=="Q5_K_M"

def test_former_madlad_failure(engine):
    text="The ECU shall not activate the warning lamp when vehicle speed is below 10 km/h."
    result=TranslationService(engine).translate(unit(text=text),{"ECU"})
    assert "ECU" in result.translated_text
    assert "10 km/h" in result.translated_text
    assert result.source_text==text

@pytest.mark.parametrize("target",["zh-Hans","zh-Hant"])
def test_chinese_script_attempt(engine,target):
    result=TranslationService(engine).translate(unit(target,text="The controller shall wait 500 ms."))
    assert "500 ms" in result.translated_text
    # Script/meaning approval is reserved for bilingual reviewers.

def test_repeated_values(engine):
    result=TranslationService(engine).translate(unit(text="Wait 500 ms and then wait 500 ms."))
    assert result.translated_text.count("500 ms")==2
