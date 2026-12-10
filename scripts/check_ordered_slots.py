"""Exactly five requested CPU checks; one model load, no benchmark loops."""
import json
import argparse
from pathlib import Path
import socket
import statistics
from time import perf_counter

from app.config import Settings
from app.domain.models import TranslationUnit
from app.protection.protector import EngineeringTokenProtector
from app.translation.service import TranslationService
from app.translation.structured.engine import StructuredDecoding, StructuredQwenEngine
from app.translation.structured.trace import capture_trace

CASES = (
    ('hi', 'en', 'यदि वाहन की गति 80 km/h से अधिक हो और SENSOR_TEMP 95 °C से ऊपर चला जाए, तो ECU को DTC P0217 सेट करना चाहिए और MOTOR_POWER को 50% तक सीमित करना चाहिए।'),
    ('en', 'ja', 'When IGN_STATUS == ON and ENGINE_TEMP exceeds 105 °C, ECU_MAIN shall store DTC P0117 and reduce TORQUE_REQUEST to 40% within 200 ms.'),
    ('ja', 'en', '車両速度が 120 km/h を超え、BRAKE_TEMP が 180 °C 以上になった場合、ECU_MAIN は DTC C1234 を保存し、BRAKE_ASSIST を無効にすること。'),
    ('en', 'zh-Hans', 'If SOC falls below 20% while CHARGE_MODE == ACTIVE, the BMS shall limit CHARGE_CURRENT to 15 A and send CAN_MSG_102 within 100 ms.'),
    ('es', 'en', 'Si BRAKE_PRESSURE supera 80 bar durante más de 3 segundos, ECU_BRAKE deberá establecer DTC C0040 y reducir MAX_TORQUE al 60%.'),
)
# Caller-supplied exact terms, not a glossary or protector change.
TERMS = ('ECU', 'BMS', 'SOC', 'ON', 'ACTIVE')


def main() -> None:
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=Path('local_data/ordered_slots_check.json'))
    destination=parser.parse_args().output
    if destination.exists():
        raise RuntimeError('Refusing to overwrite previous check evidence.')
    def blocked(*args, **kwargs):
        raise RuntimeError('Network disabled for this local check.')
    socket.create_connection = blocked
    socket.socket.connect = blocked
    socket.socket.connect_ex = blocked
    settings = Settings()
    start = perf_counter()
    engine = StructuredQwenEngine(settings.qwen_model_dir, decoding=StructuredDecoding(
        context_size=settings.qwen_context_size, threads=settings.qwen_threads,
        batch_size=settings.qwen_batch_size))
    model_load = perf_counter() - start
    service = TranslationService(engine)
    calls = 0
    completion = engine._runtime.create_chat_completion
    def counted_completion(*args, **kwargs):
        nonlocal calls
        calls += 1
        return completion(*args, **kwargs)
    engine._runtime.create_chat_completion = counted_completion
    results = []
    print(json.dumps({'model_load_seconds':model_load,'metadata':engine.metadata.model_dump(mode='json')},ensure_ascii=False),flush=True)
    try:
        for index,(source,target,text) in enumerate(CASES,1):
            unit=TranslationUnit(unit_id=f'ORDERED-{index}',source_text=text,
                source_language=source,target_language=target,source_reference={'source_type':'text'})
            protection=EngineeringTokenProtector().protect(text,TERMS)
            start=perf_counter()
            previous_calls=calls
            record={'case':index,'source_language':source,'target_language':target,'source':text,
                    'protected_values':[s.original_text for s in protection.protected_spans]}
            with capture_trace() as traces:
                try:
                    result=service.translate(unit,TERMS)
                    record.update(output=result.translated_text,accepted=True,integrity_passed=True)
                except Exception as exc:
                    record.update(output=None,accepted=False,error_type=type(exc).__name__,
                                  error_code=getattr(exc,'code',None))
            record['translation_seconds']=perf_counter()-start
            record['inference_calls']=calls-previous_calls
            record['trace']=traces[-1].model_dump(mode='json') if traces else None
            results.append(record)
            print(json.dumps(record,ensure_ascii=False),flush=True)
    finally:
        engine.close()
    report={'model_load_seconds':model_load,'first_request_seconds':results[0]['translation_seconds'],
            'first_request_including_load_seconds':model_load+results[0]['translation_seconds'],
            'warm_translation_seconds':[r['translation_seconds'] for r in results[1:]],
            'median_warm_translation_seconds':statistics.median(r['translation_seconds'] for r in results[1:]),
            'cases':results,'network_guard':'enabled','model_loads':1}
    with destination.open('x',encoding='utf-8') as handle:
        json.dump(report,handle,ensure_ascii=False,indent=2)
    print(json.dumps({k:v for k,v in report.items() if k!='cases'}),flush=True)


if __name__=='__main__':
    main()
