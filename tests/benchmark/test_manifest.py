import json
import subprocess
from pathlib import Path

import pytest

from app.benchmark.manifest import git_metadata, runtime_metadata


def test_safe_metadata(run_directory: Path) -> None:
    manifest = json.loads((run_directory / "manifest.json").read_text(encoding="utf-8"))
    assert set(runtime_metadata()) == {"python_version", "operating_system", "machine_architecture"}
    for prohibited in ("username", "hostname", "ip_address", "mac_address", "home", "remote_url"):
        assert prohibited not in manifest
    assert "/" not in manifest["dataset_filename"]
    assert "\\" not in manifest["dataset_filename"]
    assert manifest["dataset_schema_version"] == 1
    assert manifest["benchmark_schema_version"] == 3


@pytest.mark.parametrize("failure", [FileNotFoundError(), subprocess.TimeoutExpired("git", 3)])
def test_git_unavailable_is_optional(monkeypatch: pytest.MonkeyPatch, failure: Exception) -> None:
    def unavailable(*args: object, **kwargs: object) -> None:
        raise failure
    monkeypatch.setattr(subprocess, "run", unavailable)
    assert git_metadata(Path(".")) == (None, None)


@pytest.mark.parametrize("status", ["", " M app/main.py\n"])
def test_git_local_only(monkeypatch: pytest.MonkeyPatch, status: str) -> None:
    calls: list[list[str]] = []

    def local_git(args: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="a" * 40 if "rev-parse" in args else status)

    monkeypatch.setattr(subprocess, "run", local_git)
    assert git_metadata(Path(".")) == ("a" * 40, bool(status))
    assert len(calls) == 2
    assert all("remote" not in args and "fetch" not in args for args in calls)

def test_gitignore_protects_local_outputs(tmp_path: Path) -> None:
    import shutil
    git = shutil.which("git")
    if git is None:
        pytest.skip("Optional Git binary unavailable.")
    subprocess.run([git, "init", "--quiet", str(tmp_path)], check=True, capture_output=True)
    root = Path(__file__).resolve().parents[2]
    (tmp_path / ".gitignore").write_bytes((root / ".gitignore").read_bytes())
    for path, expected in [
        ("local_data/benchmark/run/results.jsonl", 0),
        ("local_data/benchmark/private.csv", 0),
        ("local_models/model/model.bin", 0),
        ("local_tools/tool.bin", 0),
        (".venv-qwen-build/pyvenv.cfg", 0),
        ("data/benchmark/synthetic/qwen_smoke.csv", 1),
        ("local_data/model_cache/weights", 0),
        (".venv-madlad-build/pyvenv.cfg", 0),
        ("data/benchmark/synthetic/madlad_smoke.csv", 1),
        ("data/benchmark/synthetic/starter_requirements.csv", 1),
        ("data/benchmark/synthetic/README.md", 1),
        ("data/benchmark/synthetic/private.csv", 0),
    ]:
        checked = subprocess.run(
            [git, "-C", str(tmp_path), "check-ignore", "--no-index", path],
            capture_output=True,
        )
        assert checked.returncode == expected


def test_old_and_new_manifest_readable(run_directory: Path) -> None:
    from app.benchmark.run_manifest import parse_run_manifest
    data = json.loads((run_directory / "manifest.json").read_text(encoding="utf-8"))
    assert parse_run_manifest(json.dumps(data)).benchmark_schema_version == 3
    data["benchmark_schema_version"] = 2
    assert parse_run_manifest(json.dumps(data)).benchmark_schema_version == 2
    data.pop("engine_metadata")
    data["benchmark_schema_version"] = 1
    assert parse_run_manifest(json.dumps(data)).benchmark_schema_version == 1
    data["benchmark_schema_version"] = 5
    with pytest.raises(ValueError): parse_run_manifest(json.dumps(data))


@pytest.mark.parametrize("version", [2, 3])
def test_engine_metadata_survives_manifest(run_directory: Path, version: int) -> None:
    from app.benchmark.run_manifest import parse_run_manifest
    from app.translation.metadata import EngineMetadata, DecodingConfiguration
    data = json.loads((run_directory / "manifest.json").read_text(encoding="utf-8"))
    data["benchmark_schema_version"] = version
    metadata = EngineMetadata(model_family="MADLAD-400-3B-MT",
        model_source="google/madlad400-3b-mt", model_revision="a"*40,
        model_local_manifest_sha256="b"*64, ctranslate2_version="4.8.2",
        sentencepiece_version="0.2.2", decoding_configuration=DecodingConfiguration(),
        model_load_duration_ms=1000)
    data["engine_metadata"] = metadata.model_dump()
    parsed = parse_run_manifest(json.dumps(data))
    assert parsed.engine_metadata == metadata
    assert parsed.engine_metadata.decoding_configuration.warmup_cases == 0

