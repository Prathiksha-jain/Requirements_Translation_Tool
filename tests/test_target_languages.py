"""Any-target PDF jobs, framing, review warnings and checked ordered retries."""
import json

import pymupdf
import pytest

from app.domain.models import TranslationRequest
from app.translation.service import TranslationService
from app.translation.structured.slots import StructuredOutputError
from tests.test_structured import engine, artifacts, boundary  # noqa: F401 (fixtures)
from tests.test_qwen import unit
from tests.test_pdf_workflow import pdf_bytes, pdf_client, review, wait_job, generate  # noqa: F401


def scripted(boundary, monkeypatch, outputs):
    """Fake constrained completions returning the given parts lists in order."""
    queue = list(outputs)

    def completion(runtime, **kwargs):
        runtime.calls.append(kwargs)
        parts = queue.pop(0) if len(queue) > 1 else queue[0]
        return {"choices": [{"message": {"content": json.dumps({"parts": parts}, ensure_ascii=False)},
                             "finish_reason": "stop"}]}
    monkeypatch.setattr(boundary, "create_chat_completion", completion, raising=False)


DOUBLED = [{"t": ""}, {"s": "S1"}, {"t": "秒以内にランプを点灯しなければならない。"}]
GOOD = [{"t": ""}, {"s": "S1"}, {"t": "以内にランプを点灯しなければならない。"}]
WEAK = [{"t": ""}, {"s": "S1"}, {"t": "以内にランプを点灯する。"}]
ENGLISH = [{"t": "Light the lamp within "}, {"s": "S1"}, {"t": " as required by the system."}]


def test_unit_duplication_is_retried_with_reason(engine, boundary, monkeypatch):
    scripted(boundary, monkeypatch, [DOUBLED, GOOD])
    result = TranslationService(engine).translate(unit("The lamp shall light within 200 ms."))
    assert result.translated_text == "200 ms以内にランプを点灯しなければならない。"
    calls = boundary.instances[-1].calls
    assert len(calls) == 2
    assert "rejected" not in calls[0]["messages"][1]["content"]
    assert "unit word" in calls[1]["messages"][1]["content"]


def test_wrong_script_rejected_after_retry(engine, boundary, monkeypatch):
    scripted(boundary, monkeypatch, [ENGLISH])
    with pytest.raises(StructuredOutputError, match="WRONG_SCRIPT"):
        TranslationService(engine).translate(unit("The lamp shall light within 200 ms."))
    assert len(boundary.instances[-1].calls) == 2


def test_lost_obligation_retried_then_left_for_review(engine, boundary, monkeypatch):
    scripted(boundary, monkeypatch, [WEAK])
    result = TranslationService(engine).translate(unit("The lamp shall light within 200 ms."))
    assert result.translated_text == "200 ms以内にランプを点灯する。"
    calls = boundary.instances[-1].calls
    assert len(calls) == 2 and "obligation" in calls[1]["messages"][1]["content"]


def test_modality_instruction_matches_target(engine, boundary, monkeypatch):
    scripted(boundary, monkeypatch, [[{"t": "Das Steuergerät muss anhalten."}]])
    TranslationService(engine).translate(unit("The ECU shall stop.", "en", "de"))
    system = boundary.instances[-1].calls[0]["messages"][0]["content"]
    assert "German" in system and "muss" in system and "sollte" in system


def spec(texts):
    with pymupdf.open() as doc:
        page = doc.new_page()
        y = 70
        for text in texts:
            page.insert_text((60, y), text, fontsize=11)
            y += 40
        return doc.tobytes()


def test_pdf_job_into_japanese_keeps_prefix_and_names_output(pdf_client):
    client, manager, fake = pdf_client
    response = client.post('/api/v1/pdf/jobs', data={'source_language': 'en', 'target_language': 'ja'},
                           files={'file': ('spec.pdf', spec(['REQ-001: The lamp shall light.']), 'application/pdf')})
    assert response.status_code == 202
    job = wait_job(client, response.json()['job_id'])
    assert job['target_language'] == 'ja'
    # The requirement ID never reaches the model and is restored verbatim.
    assert fake.calls[0].source_text == 'The lamp shall light.'
    assert fake.calls[0].target_language == 'ja'
    assert job['units'][0]['current_translation'].startswith('REQ-001: ')
    review(client, job['job_id'], {job['units'][0]['unit_id']: 'REQ-001: ランプは点灯しなければならない。'}, approve=True)
    assert generate(client, job['job_id']).status_code == 200
    result = client.get(f"/api/v1/pdf/jobs/{job['job_id']}/download")
    assert result.headers['content-disposition'].endswith('_translated_ja.pdf')
    with pymupdf.open(stream=result.content, filetype='pdf') as document:
        assert 'ランプは点灯しなければならない' in document[0].get_text()


def test_review_warnings_follow_edits(pdf_client):
    client, _, _ = pdf_client
    response = client.post('/api/v1/pdf/jobs', data={'source_language': 'en', 'target_language': 'ja'},
                           files={'file': ('spec.pdf', spec(['The lamp shall light within 200 ms.']), 'application/pdf')})
    job = wait_job(client, response.json()['job_id'])
    key = job['units'][0]['unit_id']
    edited = review(client, job['job_id'], {key: 'ランプは200 ms秒以内に点灯する。'}).json()
    warnings = edited['units'][0]['quality_warnings']
    assert edited['warning_units'] == 1 and len(warnings) == 2
    fixed = review(client, job['job_id'], {key: 'ランプは200 ms以内に点灯しなければならない。'}).json()
    assert fixed['units'][0]['quality_warnings'] == [] and fixed['warning_units'] == 0


@pytest.mark.parametrize(('source', 'target', 'status'), [
    ('ja', 'es', 422),   # Neither side is English.
    ('en', 'en', 422),
    ('en', 'xx', 422),
    ('de', 'en', 202),
    ('en', 'ko', 202),
])
def test_upload_language_pairs(pdf_client, source, target, status):
    client, _, _ = pdf_client
    response = client.post('/api/v1/pdf/jobs', data={'source_language': source, 'target_language': target},
                           files={'file': ('a.pdf', pdf_bytes(), 'application/pdf')})
    assert response.status_code == status
    if status == 202:
        wait_job(client, response.json()['job_id'])


def test_reflow_is_still_available(pdf_client):
    client, _, _ = pdf_client
    response = client.post('/api/v1/pdf/jobs', data={'source_language': 'es'},
                           files={'file': ('a.pdf', pdf_bytes(), 'application/pdf')})
    job = wait_job(client, response.json()['job_id'])
    review(client, job['job_id'], {u['unit_id']: u['current_translation'] for u in job['units']}, approve=True)
    assert generate(client, job['job_id'], 'reflow').json()['job']['output_layout'] == 'reflow'
    assert client.post(f"/api/v1/pdf/jobs/{job['job_id']}/export?layout=sideways").status_code == 422
