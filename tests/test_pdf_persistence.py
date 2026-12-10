"""Product-level contracts: multipart -> persisted edits -> approved PDF bytes."""
from pathlib import Path
from threading import Event
import json
import pymupdf
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.config import Settings
from app.documents.jobs import PdfJobManager
from app.domain.exceptions import EngineOutputError, InputTooLongError
from tests.test_pdf_workflow import pdf_client, pdf_bytes, upload, wait_job, review, generate, LocalFakeTranslator


def test_four_unit_rescue_exact_saved_content_and_restart(pdf_client):
    client, manager, fake = pdf_client
    jid = upload(client,pdf_bytes(('First independent unit.', 'Second independent unit.',
                                 'Fail this unit', 'Fourth independent unit.'))).json()['job_id']
    initial = wait_job(client,jid)
    assert initial['status'] == 'review_required'
    assert initial['failed_units'] == 1 and initial['total_units'] == 4
    assert [u['page'] for u in initial['units']] == [1,2,3,4]
    assert len(fake.calls) == 4
    ids = [u['unit_id'] for u in initial['units']]
    machine_b = initial['units'][1]['machine_translation']
    manual = 'The reviewer has supplied a complete English translation.'
    assert review(client,jid,{ids[1]:'Reviewer exact correction B',ids[2]:manual}).status_code == 200
    # Fresh GET and fresh app/manager prove there is no authoritative RAM copy.
    other = create_app(manager.settings)
    with TestClient(other) as fresh:
        job = fresh.get(f'/api/v1/pdf/jobs/{jid}/review').json()
        assert job['units'][0] == initial['units'][0]
        assert job['units'][3] == initial['units'][3]
        assert job['units'][1]['current_translation'] == 'Reviewer exact correction B'
        assert job['units'][1]['machine_translation'] == machine_b
        assert job['units'][2]['current_translation'] == manual
        assert job['units'][2]['machine_translation'] is None
        assert generate(fresh,jid).status_code == 422
        approvals = {u['unit_id']:u['revision'] for u in job['units']}
        assert fresh.post(f'/api/v1/pdf/jobs/{jid}/approve',json={'revisions':approvals}).status_code == 200
        assert review(fresh,jid,{ids[1]:'Reviewer final correction B'}).status_code == 200
        saved = fresh.get(f'/api/v1/pdf/jobs/{jid}/review').json()
        assert saved['units'][1]['approved'] is False
        assert saved['units'][1]['status'] == 'edited'
        assert generate(fresh,jid).status_code == 422
        assert fresh.post(f'/api/v1/pdf/jobs/{jid}/approve',json={
            'revisions':{ids[1]:saved['units'][1]['revision']}}).status_code == 200
        exported = generate(fresh,jid)
        assert exported.status_code == 200
        result = fresh.get(exported.json()['download_url'])
        assert result.status_code == 200 and result.headers['content-type'] == 'application/pdf'
        assert len(result.content) > 100 and result.content.startswith(b'%PDF-')
        assert result.headers['content-disposition'].endswith('_translated_en.pdf')
        with pymupdf.open(stream=result.content,filetype='pdf') as doc:
            text = ' '.join(' '.join(page.get_text(flags=0).split()) for page in doc)
            assert 'Reviewer final correction B' in text and manual in text
            assert machine_b not in text and 'Reviewer exact correction B' not in text
            assert text.index('First independent') < text.index('Reviewer final') < text.index(manual) < text.index('Fourth independent')
    assert (manager.store.folder(jid)/'state.json').is_file()
    assert (manager.store.folder(jid)/'translated.pdf').is_file()


def test_failed_approval_keeps_exact_saved_draft(pdf_client):
    client, manager, _ = pdf_client
    jid = upload(client,pdf_bytes(('RACK_ANGLE reaches 62°.',))).json()['job_id']
    job = wait_job(client,jid)
    uid = job['units'][0]['unit_id']
    assert review(client,jid,{uid:'  A draft\nwith spacing.  '}).status_code == 200
    saved = client.get(f'/api/v1/pdf/jobs/{jid}/review').json()['units'][0]
    response = client.post(f'/api/v1/pdf/jobs/{jid}/approve',json={'revisions':{uid:saved['revision']}})
    assert response.status_code == 422
    actual = client.get(f'/api/v1/pdf/jobs/{jid}/review').json()['units'][0]
    assert actual['current_translation'] == '  A draft\nwith spacing.  '
    assert actual['approved'] is False and actual['edited'] is True


def test_stale_tab_cannot_overwrite_or_approve_new_edit(pdf_client):
    client, _, _ = pdf_client
    jid = upload(client).json()['job_id']
    unit = wait_job(client,jid)['units'][0]
    uid, revision = unit['unit_id'], unit['revision']
    assert review(client,jid,{uid:'Newer saved text.'}).status_code == 200
    assert client.patch(f'/api/v1/pdf/jobs/{jid}/units/{uid}',json={
        'current_translation':'Stale text.','revision':revision}).status_code == 409
    assert client.post(f'/api/v1/pdf/jobs/{jid}/approve',json={'revisions':{uid:revision}}).status_code == 409
    assert client.get(f'/api/v1/pdf/jobs/{jid}/review').json()['units'][0]['current_translation'] == 'Newer saved text.'


@pytest.mark.parametrize('error,retries',[(EngineOutputError('OUTPUT_CONTRACT','private'),1),(InputTooLongError('private'),1)])
def test_pdf_does_not_retry_adapter_failures(pdf_client, monkeypatch, error, retries):
    client, manager, _ = pdf_client
    calls=[]
    def fail(unit, terms):
        calls.append(unit.unit_id)
        raise error
    monkeypatch.setattr(manager.translator,'translate',fail)
    jid=upload(client,pdf_bytes(('One independent unit.',))).json()['job_id']
    job=wait_job(client,jid)
    assert len(calls)==retries and job['units'][0]['attempts']==retries
    assert job['status']=='review_required' and job['units'][0]['machine_translation'] is None
    assert 'private' not in str(job)


def test_adapter_failure_does_not_lose_other_units(pdf_client,monkeypatch):
    client,manager,fake=pdf_client
    original=fake.translate
    calls=[]
    def transient(unit,terms):
        calls.append(unit.unit_id)
        if len(calls)==1: raise EngineOutputError('OUTPUT_CONTRACT','private')
        return original(unit,terms)
    monkeypatch.setattr(fake,'translate',transient)
    jid=upload(client).json()['job_id']
    job=wait_job(client,jid)
    assert job['translated_units']==1 and len(calls)==2
    assert job['units'][0]['translation_status']=='failed'
    assert [u['attempts'] for u in job['units']]==[1,1]


def test_interrupted_job_recovers_for_manual_review(tmp_path):
    from app.documents.state import PdfJob,PdfUnit
    from app.documents.store import PdfJobStore
    root=tmp_path/'jobs'; root.mkdir()
    jid='b'*32
    store=PdfJobStore(root); store.folder(jid).mkdir()
    job=PdfJob(job_id=jid,filename='interrupted.pdf',source_language='es',status='translating',
        units=[PdfUnit(unit_id='stable-unit',page=1,order=1,original_text='Ordinary text',translation_status='pending')])
    store.save(job)
    manager=PdfJobManager(Settings(_env_file=None,pdf_work_dir=root),LocalFakeTranslator())
    manager.start()
    try:
        recovered=manager.snapshot(jid)
        assert recovered['status']=='review_required'
        assert recovered['units'][0]['translation_status']=='failed'
    finally: manager.close()
    assert store.load(jid).units[0].unit_id=='stable-unit'


def test_atomic_write_failure_leaves_previous_state(pdf_client,monkeypatch):
    client,manager,_=pdf_client
    jid=upload(client).json()['job_id']; wait_job(client,jid)
    before=manager.store.path(jid,'state.json').read_bytes()
    original=Path.replace
    def fail(path,target):
        if path.name=='state.tmp': raise OSError('synthetic disk failure')
        return original(path,target)
    monkeypatch.setattr(Path,'replace',fail)
    uid=manager.snapshot(jid)['units'][0]['unit_id']
    assert review(client,jid,{uid:'New text.'}).status_code==503
    assert manager.store.path(jid,'state.json').read_bytes()==before


def test_multipart_contract_rejects_missing_extra_and_binary(pdf_client):
    client,_,_=pdf_client
    assert client.post('/api/v1/pdf/jobs',content=pdf_bytes(),headers={'Content-Type':'application/pdf'}).status_code==415
    assert client.post('/api/v1/pdf/jobs',files={'wrong':('a.pdf',pdf_bytes())},data={'source_language':'es'}).status_code==422
    assert client.get('/api/v1/pdf/jobs/not-a-generated-id').status_code==404


def test_wrapped_lines_count_as_one_unit_at_limit(tmp_path):
    from app.documents.pdf import PdfTextExtractor
    path=tmp_path/'wrapped.pdf'
    with pymupdf.open() as doc:
        page=doc.new_page()
        page.insert_text((60,70),'The controller shall maintain the requested operating condition',fontsize=11)
        page.insert_text((60,87),'until the condition changes.',fontsize=11)
        doc.save(path)
    units=PdfTextExtractor().extract(path,max_pages=1,max_units=1,max_characters=1000)
    assert len(units)==1 and 'until the condition changes.' in units[0].text
