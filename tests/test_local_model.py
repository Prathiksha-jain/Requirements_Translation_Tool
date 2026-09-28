"""Explicit real-model checks. No download, no skip once explicitly selected."""
import pytest
from app.config import Settings
from app.domain.models import TranslationRequest, TranslationUnit
from app.domain.exceptions import EngineCapabilityError
from app.protection.exceptions import PlaceholderIntegrityError
from app.translation.madlad import MadladTranslationEngine
from app.translation.service import TranslationService

pytestmark = pytest.mark.local_model
_cached_engine = None

@pytest.fixture
def engine(prohibit_network):
    # Construct under the existing outbound-network guard, once per explicit run.
    global _cached_engine
    if _cached_engine is None:
        _cached_engine = MadladTranslationEngine(Settings().madlad_model_dir)
    return _cached_engine

def unit(source="en", target="es", text="The lamp shall illuminate."):
    return TranslationUnit(unit_id="LOCAL-TEST", source_text=text, source_language=source,
        target_language=target, source_reference={"source_type":"text"})

def test_real_adapter_offline_and_deterministic(engine):
    request = TranslationRequest(unit=unit())
    first = engine.translate(request)
    assert first.translated_text.strip()
    assert first == engine.translate(request)
    assert first.engine_id == "madlad400-3b-mt-ct2-int8"

def test_real_service_offline(engine):
    result = TranslationService(engine).translate(unit())
    assert result.source_text == unit().source_text
    assert result.translated_text.strip()

def test_real_protection_preserves_or_fails_closed(engine):
    original = unit(target="ja", text="REQ_BMS_102: If SOC < 10%, the BMS shall issue DTC P0A7F within 500 ms.")
    raw = []
    try:
        result = TranslationService(engine).translate(original, {"SOC","BMS"}, observe_engine_output=raw.append)
    except PlaceholderIntegrityError as error:
        assert raw
        assert error.report is not None
    else:
        for token in ("REQ_BMS_102","SOC","< 10%","BMS","P0A7F","500 ms"):
            assert token in result.translated_text

def test_real_hant_explicitly_unsupported(engine):
    with pytest.raises(EngineCapabilityError):
        TranslationService(engine).translate(unit(target="zh-Hant"))
