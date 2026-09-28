import pytest
from app.config import Settings
from app.translation.structured.engine import StructuredQwenEngine
from app.translation.service import TranslationService
from app.protection.protector import EngineeringTokenProtector
from app.domain.models import TranslationUnit
from scripts.qwen_cases import matrix_dataset
pytestmark=pytest.mark.structured_local_model
_cached=None
@pytest.fixture
def engine(prohibit_network):
    global _cached
    if _cached is None:_cached=StructuredQwenEngine(Settings().qwen_model_dir)
    return _cached
@pytest.mark.parametrize("case_id",["Q-MATRIX-hi-en-6","Q-former-japanese-failure","Q-repeated-values"])
def test_prior_failure(engine,case_id):
    case=next(c for c in matrix_dataset().cases if c.case_id==case_id)
    unit=TranslationUnit(unit_id=case.case_id,source_text=case.source_text,source_language=case.source_language,target_language=case.target_language,source_reference={"source_type":"text"})
    result=TranslationService(engine).translate(unit,case.protected_terms)
    for span in EngineeringTokenProtector().protect(case.source_text,case.protected_terms).protected_spans:
        assert span.original_text in result.translated_text
def test_plain(engine):
    unit=TranslationUnit(unit_id="PLAIN",source_text="Hello, how are you today?",source_language="en",target_language="zh-Hans",source_reference={"source_type":"text"})
    assert TranslationService(engine).translate(unit).translated_text.strip()
