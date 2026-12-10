"""End-to-end run of the multi-language test packs through the HTTP API.

Start a separate test server first, so test approvals never reach the real
translation memory:

    TRANSLATION_MEMORY_PATH=local_data/test_packs/memory.sqlite3 \
    PDF_WORK_DIR=local_data/test_packs/jobs PORT=8011 ./START_IAST.sh

Then: .venv/bin/python scripts/run_test_packs.py [--port 8011] [--only ja,de] [--direction to_en|from_en|both]
Results go to local_data/test_packs/results.json and translated PDFs to
local_data/test_packs/out/.
"""
import argparse
import json
from pathlib import Path
import time
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "local_data/test_packs"


def call(base: str, method: str, path: str, body=None, raw: bytes | None = None, headers=None, timeout=60):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    request = urllib.request.Request(base + path, data=data, method=method,
                                     headers=headers or ({"Content-Type": "application/json"} if body is not None else {}))
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = response.read()
        kind = response.headers.get("Content-Type", "")
        if not payload:
            return None
        return json.loads(payload) if "json" in kind else payload


def upload(base: str, pdf: Path, source: str, target: str, engine: str, meaning: bool) -> str:
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in (("source_language", source), ("target_language", target), ("engine", engine),
                        ("meaning_check", "true" if meaning else "false")):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{pdf.name}"\r\n'
                 f'Content-Type: application/pdf\r\n\r\n'.encode() + pdf.read_bytes() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return call(base, "POST", "/api/v1/pdf/jobs", raw=b"".join(parts),
                headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})["job_id"]


def run_pack(base: str, source: str, target: str, engine: str, meaning: bool, pdf: Path | None = None) -> dict:
    pdf = pdf or FOLDER / f"IAST_Test_Pack_{source}.pdf"
    started = time.time()
    job_id = upload(base, pdf, source, target, engine, meaning)
    while True:
        job = call(base, "GET", f"/api/v1/pdf/jobs/{job_id}")
        if job["status"] in ("review_required", "ready", "failed"):
            break
        time.sleep(5)
    seconds = time.time() - started
    units = [{key: unit.get(key) for key in ("unit_id", "page", "original_text", "current_translation",
              "translation_status", "translation_error", "quality_warnings", "meaning_verdict",
              "back_translation", "translation_origin")}
             for unit in job["units"] if unit["kind"] == "prose"]
    export_error = None
    try:
        revisions = {unit["unit_id"]: unit["revision"] for unit in job["units"]
                     if unit["kind"] == "prose" and unit["current_translation"].strip()}
        failed = [unit for unit in job["units"] if unit["kind"] == "prose" and not unit["current_translation"].strip()]
        if failed:
            raise RuntimeError(f"{len(failed)} units without translation")
        call(base, "POST", f"/api/v1/pdf/jobs/{job_id}/approve", {"revisions": revisions})
        call(base, "POST", f"/api/v1/pdf/jobs/{job_id}/export?layout=original", timeout=300)
        out = FOLDER / "out"
        out.mkdir(exist_ok=True)
        (out / f"{pdf.stem}_to_{target}.pdf").write_bytes(
            call(base, "GET", f"/api/v1/pdf/jobs/{job_id}/download"))
    except Exception as exc:
        export_error = str(exc)
    call(base, "DELETE", f"/api/v1/pdf/jobs/{job_id}")
    return {"source": source, "target": target, "document": pdf.stem, "engine": engine, "seconds": round(seconds, 1),
            "status": job["status"], "export_error": export_error, "units": units}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8011)
    parser.add_argument("--engine", default="qwen14b")
    parser.add_argument("--only", default="")
    parser.add_argument("--direction", default="both", choices=("to_en", "from_en", "both"))
    parser.add_argument("--no-meaning", action="store_true")
    parser.add_argument("--output", default=str(FOLDER / "results.json"))
    parser.add_argument("--japanese-docs", action="store_true",
                        help="Translate local_data/test_packs/japanese/*.pdf to English instead of the packs.")
    args = parser.parse_args()
    base = f"http://127.0.0.1:{args.port}"
    languages = json.loads((ROOT / "scripts/test_packs/requirements.json").read_text())["requirements"]
    others = [code for code in languages if code != "en"]
    if args.only:
        others = [code for code in others if code in args.only.split(",")]
    runs = []
    if args.direction in ("to_en", "both"):
        runs += [(code, "en") for code in others]
    if args.direction in ("from_en", "both"):
        runs += [("en", code) for code in others]
    output = Path(args.output)
    results = json.loads(output.read_text()) if output.exists() else []
    jobs = [(source, target, None) for source, target in runs]
    if args.japanese_docs:
        jobs = [("ja", "en", pdf) for pdf in sorted((FOLDER / "japanese").glob("*.pdf"))]
    for source, target, pdf in jobs:
        print(f"Running {pdf.name if pdf else source} -> {target}", flush=True)
        result = run_pack(base, source, target, args.engine, not args.no_meaning, pdf)
        results = [r for r in results if r.get("document") != result["document"]
                   or (r["source"], r["target"]) != (source, target)] + [result]
        output.write_text(json.dumps(results, ensure_ascii=False, indent=1))
        bad = sum(u["translation_status"] != "translated" for u in result["units"])
        print(f"  done in {result['seconds']} s, failed units: {bad}, export: {result['export_error'] or 'ok'}", flush=True)


if __name__ == "__main__":
    main()
