"""Explicit online acquisition, then pinned local conversion. Never called by runtime."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MODEL_REVISION = 'cdbee75f17c01a7cc42f958dc650907174af0554'
LLAMA_REVISION = 'c0159f9c1f874da15e94f371d136f5920b4b5335'
REPOSITORY = 'Qwen/Qwen3-4B-Instruct-2507'


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--download-and-convert', action='store_true', required=True)
    parser.parse_args()
    f16 = ROOT / 'local_tools/qwen3-4b-instruct-2507-f16.gguf'
    provenance_path = ROOT / 'local_tools/qwen_source_provenance.json'
    if f16.exists() or provenance_path.exists():
        raise SystemExit('Existing conversion/provenance found; refusing to overwrite or reuse an unverified partial conversion.')
    free = shutil.disk_usage(ROOT).free
    if free < 30 * 1024**3:
        raise SystemExit('Preparation requires at least 30 GiB free; nothing deleted.')
    print(f'Preflight free GiB: {free / 1024**3:.2f}', flush=True)
    os.environ.update(HF_HUB_DISABLE_TELEMETRY='1', HF_HUB_DISABLE_IMPLICIT_TOKEN='1', HF_HUB_DISABLE_XET='1')
    from huggingface_hub import snapshot_download
    tools = ROOT / 'local_tools'
    tools.mkdir(exist_ok=True)
    checkout = tools / f'llama.cpp-{LLAMA_REVISION}'
    archive = tools / f'llama.cpp-{LLAMA_REVISION}.zip'
    if not checkout.exists():
        urllib.request.urlretrieve(f'https://codeload.github.com/ggml-org/llama.cpp/zip/{LLAMA_REVISION}', archive)
        with zipfile.ZipFile(archive) as z:
            for entry in z.infolist():
                destination = (tools / entry.filename).resolve()
                if not destination.is_relative_to(tools.resolve()) or (entry.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError('Unsafe source archive member.')
            z.extractall(tools)
    source = Path(snapshot_download(REPOSITORY, revision=MODEL_REVISION, token=False,
        cache_dir=str(ROOT / 'local_data/model_cache/qwen'),
        allow_patterns=['*.safetensors', '*.json', '*.txt', 'LICENSE', 'README.md', '*.jinja'], max_workers=2))
    config = json.loads((source / 'config.json').read_text())
    if config['architectures'] != ['Qwen3ForCausalLM']:
        raise ValueError('Unexpected official model architecture.')
    records = [{'name': p.name, 'size_bytes': p.stat().st_size, 'sha256': digest(p)}
               for p in sorted(source.iterdir()) if p.is_file()]
    preparation = {'source_repository': REPOSITORY, 'source_revision': MODEL_REVISION,
        'source_license': 'Apache-2.0', 'architecture': 'Qwen3ForCausalLM',
        'llama_cpp_revision': LLAMA_REVISION, 'source_files': records,
        'converter_sha256': digest(checkout / 'convert_hf_to_gguf.py'),
        'tool_archive_sha256': digest(archive)}
    env = dict(os.environ, HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    subprocess.run([sys.executable, str(checkout / 'convert_hf_to_gguf.py'), str(source),
        '--outfile', str(f16), '--outtype', 'f16'], env=env, check=True)
    with provenance_path.open('x', encoding='utf-8') as handle:
        json.dump(preparation, handle, indent=2)
    print('Official source acquired and pinned local F16 conversion complete.', flush=True)


if __name__ == '__main__':
    main()
