import pytest
from app.api.prototype import get_prototype
from app.web.prototype import PrototypeTranslator
from app.config import Settings
from app.translation.structured.slots import StructuredOutputError
from app.domain.exceptions import TranslationEngineError
from app.domain.models import TranslationResult
from app.protection.exceptions import PlaceholderIntegrityError
from app.protection.protector import EngineeringTokenProtector
from tests.test_structured import engine, artifacts, boundary

def body(**changes):
    return {"engine":"qwen", "source_language":"en", "target_language":"ja",
            "source_text":"ECU shall respond within 500 ms.", "protected_terms":["ECU"], **changes}

def install(client, engine):
    translator = PrototypeTranslator(Settings(_env_file=None))
    translator._engine = engine
    client.app.dependency_overrides[get_prototype] = lambda: translator
    return translator

def test_real_pipeline_fake_boundary(api_client, engine, boundary):
    install(api_client, engine)
    response = api_client.post('/api/v1/translate',json=body())
    assert response.status_code == 200
    data = response.json()
    assert data['protected_count'] == 2
    assert 'ECU' in data['translated_text'] and '500 ms' in data['translated_text']
    assert data['canonical_integrity_passed']
    assert data['engine_id'].endswith('-structured')
    assert 'grammar' in boundary.instances[-1].calls[-1]

@pytest.mark.parametrize('changes',[{'source_text':' '},{'source_language':'hi','target_language':'ja'},{'extra':True},{'engine':'mock'}])
def test_invalid(api_client, changes):
    assert api_client.post('/api/v1/translate',json=body(**changes)).status_code == 422

@pytest.mark.parametrize('failure',[StructuredOutputError('SEGMENT_SCHEMA_ERROR'),TranslationEngineError('secret path')])
def test_engine_failure_no_fallback(api_client, engine, monkeypatch, failure):
    install(api_client, engine)
    calls=[]
    def fail(request):
        calls.append(request)
        raise failure
    monkeypatch.setattr(engine,'translate',fail)
    response=api_client.post('/api/v1/translate',json=body())
    assert response.status_code in (422,503)
    assert len(calls)==1
    assert 'translated_text' not in response.json()
    assert 'secret path' not in response.text

def test_integrity_rejection(api_client, engine, monkeypatch):
    install(api_client, engine)
    def corrupt(request):
        return TranslationResult(**request.unit.model_dump(exclude={'source_reference'}),translated_text='broken',engine_id=engine.engine_id)
    monkeypatch.setattr(engine,'translate',corrupt)
    response=api_client.post('/api/v1/translate',json=body())
    assert response.status_code==422
    assert response.json()['detail']['code']=='integrity_error'
    assert 'broken' not in response.text

def test_page(api_client):
    response=api_client.get('/')
    assert response.status_code==200
    for text in ('translation-form','Translate Locally','Protected Terms','English','Japanese','Simplified Chinese','Traditional Chinese','Hindi','Spanish'):
        assert text in response.text
    assert 'https://' not in response.text and 'http://' not in response.text
    assert api_client.get('/static/prototype.js').status_code==200
