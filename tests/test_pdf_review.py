from app.documents.review import validate_review
from app.documents.pdf import DocumentError
from app.protection.protector import EngineeringTokenProtector
import pytest


@pytest.mark.parametrize('value', ['62°', '0.7 rad', '-12 °', '82 °C', '73 °F'])
def test_angle_and_temperature_exact(value):
    protector = EngineeringTokenProtector()
    result = protector.protect(value)
    assert len(result.protected_spans) == 1
    assert result.protected_spans[0].original_text == value
    assert protector.restore(result.protected_text, result) == value


@pytest.mark.parametrize('text', [
    'An incomplete draft.',
    'RACK_ANGLE shall stay below 63°.',
    'RACK_ANGLE and RACK_ANGLE shall stay below 62°.',
    'rack_angle shall stay below 62°.',
])
def test_generic_incomplete_edits_cannot_be_approved(text):
    source = 'RACK_ANGLE 62°'
    validate_review(source,text,approve=False)
    with pytest.raises(DocumentError,match='Approval blocked'):
        validate_review(source,text,approve=True)


def test_reordered_complete_review_allowed():
    validate_review('RACK_ANGLE 62°', 'Below 62°, RACK_ANGLE shall remain stable.', approve=True)


def test_repeated_values_preserve_occurrence_count():
    source = 'Wait 17 ms and then wait 17 ms.'
    with pytest.raises(DocumentError):
        validate_review(source, 'Wait 17 ms.', approve=True)


def test_approval_api_rejects_lost_engineering_tokens(pdf_client):
    from tests.test_pdf_workflow import pdf_bytes, upload, wait_job, review
    client, manager, _ = pdf_client
    job_id = upload(client,pdf_bytes(('RACK_ANGLE below 62°',))).json()['job_id']
    job = wait_job(client,job_id)
    uid = job['units'][0]['unit_id']
    route = f'/api/v1/pdf/jobs/{job_id}/review'
    assert review(client,job_id,{uid:'Incomplete draft.'}).status_code == 200
    assert review(client,job_id,{uid:'Incomplete draft.'},approve=True).status_code == 422
    assert client.get(f'/api/v1/pdf/jobs/{job_id}/download').status_code == 422
    # Export independently rechecks integrity rather than trusting a stale status.
    state = manager.store.load(job_id)
    state.status = 'ready'
    state.units[0].approved = True
    manager.store.save(state)
    assert client.get(f'/api/v1/pdf/jobs/{job_id}/download').status_code == 422


from tests.test_pdf_workflow import pdf_client
