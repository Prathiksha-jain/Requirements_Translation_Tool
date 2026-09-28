"""Explicit offline synthetic transport experiment. Never selects/installs a codec."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter
from uuid import uuid4

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import get_settings
from app.domain.models import TranslationRequest, TranslationUnit
from app.translation.madlad import MadladTranslationEngine
from app.translation.metadata import DecodingConfiguration
from scripts.madlad_placeholder_experiment import (
    CANDIDATES, cases, inspect_output, markers, transport_input,
)

def write_json(path: Path, data: object) -> None:
    with path.open("x", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)

def run(output_root: Path) -> Path:
    settings = get_settings()
    engine = MadladTranslationEngine(settings.madlad_model_dir, decoding=DecodingConfiguration())
    # A separate local tokenizer inspects assets without changing the adapter.
    import sentencepiece
    tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(settings.madlad_model_dir / "spiece.model"))
    configuration = json.loads((settings.madlad_model_dir / "tokenizer_config.json").read_text(encoding="utf-8"))
    matrix = cases()
    directory = output_root / str(uuid4())
    directory.mkdir(parents=True, exist_ok=False)
    started = datetime.now(timezone.utc)
    write_json(directory / "cases.json", [case.__dict__ for case in matrix])
    summaries = []
    tokenization = []
    results_path = directory / "results.jsonl"
    with results_path.open("x", encoding="utf-8") as handle:
        for name, syntax in CANDIDATES:
            checks = []
            for number in range(1, 11):
                marker = syntax.format(number=number)
                pieces = tokenizer.encode(marker, out_type=str)
                decoded = tokenizer.decode(pieces)
                checks.append({"marker": marker, "pieces": pieces, "decoded": decoded,
                               "exact": marker == decoded,
                               "canonical_pieces": tokenizer.encode(markers(number)[-1], out_type=str)})
            # Context tests ensure the marker identity survives next to tested scripts.
            contexts = []
            for case in matrix:
                encoded, mapping = transport_input(case.canonical_text, syntax)
                decoded = tokenizer.decode(tokenizer.encode(encoded, out_type=str))
                contexts.append({"case_id": case.case_id,
                                 "markers_exact": all(decoded.count(m) == 1 for m in mapping)})
            round_trip = all(c["exact"] for c in checks) and all(c["markers_exact"] for c in contexts)
            tokenization.append({"candidate": name, "syntax": syntax, "checks": checks,
                                 "contexts": contexts, "passed": round_trip})
            summary = {"candidate": name, "syntax": syntax, "tokenizer_passed": round_trip,
                       "cases_executed": 0, "transport_failures": 0, "engine_failures": 0,
                       "direction_failures": {}, "selected": False}
            if round_trip:
                for case in matrix:
                    encoded, mapping = transport_input(case.canonical_text, syntax)
                    unit = TranslationUnit(unit_id=case.case_id, source_text=encoded,
                        source_language=case.source_language, target_language=case.target_language,
                        source_reference={"source_type": "text"})
                    start = perf_counter()
                    record = {"candidate": name, **case.__dict__, "transport_input": encoded,
                              "mapping": mapping, "model_output": None, "canonical_output": None,
                              "passed": False, "engine_error": None}
                    try:
                        raw = engine.translate(TranslationRequest(unit=unit)).translated_text
                        record.update(model_output=raw, **inspect_output(raw, mapping, syntax))
                        summary["transport_failures"] += not record["passed"]
                    except Exception as error:
                        # Synthetic-only tool: retain error type, never a traceback or private path.
                        record["engine_error"] = type(error).__name__
                        summary["engine_failures"] += 1
                    record["duration_ms"] = (perf_counter() - start) * 1000
                    summary["cases_executed"] += 1
                    if not record["passed"]:
                        direction = case.source_language + " -> " + case.target_language
                        summary["direction_failures"][direction] = summary["direction_failures"].get(direction, 0) + 1
                    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                    handle.flush()
                    if summary["cases_executed"] % 5 == 0:
                        print(f"{name}: {summary['cases_executed']}/{len(matrix)}; transport failures={summary['transport_failures']}; engine errors={summary['engine_failures']}", flush=True)
            summary["eligible"] = (round_trip and summary["cases_executed"] == len(matrix)
                                   and not summary["transport_failures"] and not summary["engine_failures"])
            summaries.append(summary)
    write_json(directory / "tokenizer.json", {
        "extra_ids": configuration.get("extra_ids"),
        "additional_special_tokens": configuration.get("additional_special_tokens"),
        "extra_id_0_piece_id": tokenizer.piece_to_id("<extra_id_0>"),
        "unknown_piece_id": tokenizer.unk_id(), "candidates": tokenization})
    manifest = {"experiment_schema_version": 1, "started_at": started.isoformat(),
                "completed_at": datetime.now(timezone.utc).isoformat(),
                "engine_metadata": engine.metadata.model_dump(),
                "cases_sha256": sha256((directory/"cases.json").read_bytes()).hexdigest(),
                "results_sha256": sha256(results_path.read_bytes()).hexdigest(),
                "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
                "definitions_sha256": sha256((PROJECT_ROOT/"scripts/madlad_placeholder_experiment.py").read_bytes()).hexdigest(),
                "summary": summaries,
                "raw_output_level": "actual SentencePiece-decoded model output; no production codec installed"}
    write_json(directory / "manifest.json", manifest)
    print(json.dumps(summaries, indent=2), flush=True)
    print("Experiment artifacts: " + directory.name, flush=True)
    return directory

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path,
                        default=PROJECT_ROOT/"local_data/placeholder_transport")
    args = parser.parse_args()
    run(args.output_dir)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
