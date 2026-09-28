"""Ordered local Qwen gates. No downloads, repairs or automatic engine substitution."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from app.benchmark.dataset import load_dataset
from app.benchmark.factory import get_engine
from app.benchmark.runner import BenchmarkRunner
from app.benchmark.reporting import load_results, latency_summary
from app.domain.models import TranslationUnit, TranslationRequest
from app.protection.protector import EngineeringTokenProtector
from app.translation.qwen_prompt import render_prompt
from app.translation.service import TranslationService
from scripts.qwen_cases import matrix_dataset

class ProgressRunner(BenchmarkRunner):
    def _run_case(self, case, run_id):
        row=super()._run_case(case,run_id)
        # Preserve each completed attempt before starting the next model call.
        checkpoint_dir=self._output_dir/str(run_id)/"checkpoints"
        checkpoint_dir.mkdir(exist_ok=True)
        self._checkpoint_count = getattr(self, "_checkpoint_count", 0) + 1
        with (checkpoint_dir/f"{self._checkpoint_count:04d}.json").open("x",encoding="utf-8") as handle:
            handle.write(row.model_dump_json(indent=2))
        print(f"{row.case_id}: {'technical-success' if row.success else row.error_code} ({row.duration_ms/1000:.1f}s)",flush=True)
        return row

def write_json(path, value):
    with path.open("x",encoding="utf-8") as handle:
        json.dump(value,handle,ensure_ascii=False,indent=2)

def evaluate() -> int:
    # Reuse the existing test outbound guard for the entire load and inference run.
    import pytest
    from tests.conftest import prohibit_network
    with pytest.MonkeyPatch.context() as patch:
        prohibit_network.__wrapped__(patch)
        directory=ROOT/"local_data/qwen_evaluation"/str(uuid4())
        directory.mkdir(parents=True)
        engine=get_engine("qwen")
        service=TranslationService(engine)
        write_json(directory/"engine.json",engine.metadata.model_dump(mode="json"))
        unit=TranslationUnit(unit_id="Q-DIRECT",source_language="en",target_language="ja",
            source_text="The lamp shall illuminate.",source_reference={"source_type":"text"})
        direct=engine.translate(TranslationRequest(unit=unit))
        write_json(directory/"direct_smoke.json",direct.model_dump(mode="json"))
        print("Direct local smoke complete; starting canonical matrix.",flush=True)
        stages=[("matrix",matrix_dataset()),
                ("smoke",load_dataset(ROOT/"data/benchmark/synthetic/qwen_smoke.csv")),
                ("full",load_dataset(ROOT/"data/benchmark/synthetic/starter_requirements.csv"))]
        summary={"schema_version":1,"created_at":datetime.now(timezone.utc).isoformat(),"stages":[],
                 "outbound_python_socket_guard":True,"human_review":"not performed"}
        protector=EngineeringTokenProtector()
        for stage,dataset in stages:
            run=ProgressRunner(service,directory,engine_metadata=engine.metadata).run(dataset)
            run_dir=directory/str(run.run_id)
            results=load_results(run_dir/"results.jsonl")
            details=[]
            for case,result in zip(dataset.cases,results):
                protected=protector.protect(case.source_text,case.protected_terms)
                request=TranslationRequest(unit=TranslationUnit(unit_id=case.case_id,
                    source_text=protected.protected_text,source_language=case.source_language,
                    target_language=case.target_language,source_reference={"source_type":"text"}))
                details.append({"case_id":case.case_id,"protection":protected.model_dump(mode="json"),
                    "prompt_input":render_prompt(request, prompt_id=engine.metadata.prompt_id),"raw_output":result.raw_translation,
                    "restored_output":result.final_translation,"error_code":result.error_code,
                    "integrity":protector.check_integrity(result.raw_translation,protected).model_dump(mode="json")
                        if result.raw_translation is not None else None})
            write_json(run_dir/"diagnostics.json",details)
            summary["stages"].append({"stage":stage,"run":run.model_dump(mode="json"),
                "latency_ms":latency_summary(results).model_dump()})
            if run.failed_cases:
                summary["stopped_at"]=stage
                break
        write_json(directory/"summary.json",summary)
        print("Evidence:",directory.relative_to(ROOT),flush=True)
        return 1 if "stopped_at" in summary else 0

if __name__=="__main__":
    raise SystemExit(evaluate())
