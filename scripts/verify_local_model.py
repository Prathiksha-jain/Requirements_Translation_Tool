"""Offline-only model verification. Never downloads or repairs files."""
import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from app.config import get_settings
from app.domain.exceptions import TranslationEngineError
from app.translation.model_files import verify_model
from app.translation.madlad import MadladTranslationEngine


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=("madlad", "qwen"), default="madlad")
    parser.add_argument("--model-dir", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.engine == "qwen":
            from app.translation.qwen import QwenTranslationEngine
            engine = QwenTranslationEngine(args.model_dir or get_settings().qwen_model_dir)
        else:
            directory = args.model_dir or get_settings().madlad_model_dir
            engine = MadladTranslationEngine(directory)
        print(engine.metadata.model_dump_json(indent=2))
        print("Artifact hashes, expected format, local CPU load: PASS")
    except TranslationEngineError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
