# Security and privacy direction

This is a development prototype, **not a production-secure application**.

- Confidential files, source text, and translations must remain local or within
  explicitly approved internal infrastructure.
- No telemetry, analytics, cloud translation endpoints, external model APIs,
  remote content processing, remote Ollama, or remote inference fallback.
- Local open-source Python dependencies are permitted. Initial package acquisition
  is separate from runtime document processing.
- Approved model artifacts are acquired deliberately during explicit preparation,
  stored locally, and loaded only from local files at runtime.
- No runtime CDN JavaScript, CSS, fonts, or other external assets. FastAPI's
  interactive documentation is disabled because its defaults use a CDN.
- Localhost is the default development deployment. LAN/internal-server exposure
  must be deliberately configured later.
- Authentication and authorization must be added before multi-user deployment.
- There is no document ingestion or application database. Benchmark files persist
  locally as described below. The endpoint
  returns supplied text and local model output to the requesting client. Manual
  prototype input, translations and raw model responses are not automatically
  saved or logged. The historical mock route remains for development tests.
- Do not log request bodies, translated content, validation input, or raw engine
  exceptions. Standard input-validation responses may echo submitted fields to
  that same client; callers must not forward these responses to telemetry.
- Engine failures have sanitized HTTP responses. Local exception causes can still
  contain sensitive details and must not be exported or logged indiscriminately.
- Production debug mode must remain disabled.

No OS-level network blocking is implemented. A typed engine interface is not a
security sandbox: future adapters and dependencies must be reviewed for outbound
communication and tested offline. Existing HTTPX is used only by tests, without
outbound transport. Package version ranges and the existing test-client
deprecation warning remain unchanged; dependency hardening and deployment
controls require later review.

## Engineering token protection

Protection is an integrity measure, not encryption, redaction, anonymization or a
reason to allow external processing. Unprotected prose remains confidential.
Span mappings retain exact source values in local memory and must not be sent to
external services or logged. No persistence was added. Integrity failures return
placeholder identifiers/suspicious fragments to the requesting client, not original
span values or stack traces. Treat those reports as internal data.

## Local benchmark artifacts

Datasets, snapshots, raw outputs and reviews persist under ignored local_data/benchmark.
Only synthetic non-confidential fixtures may be committed. Ignore rules are not
encryption, access control or protection from force-add. Use approved local/internal
storage; avoid public/synced output directories. Overrides are the caller's duty.
Canonical JSONL retains exact text; inspection CSV prefixes formula-leading cells.
No source, translation, exception text or reviewer comments are logged by default.
Exclusive application writes do not prevent other processes from editing files.
This remains a development prototype, without production access controls.

## Explicit model preparation versus offline runtime

Only scripts/prepare_madlad_model.py deliberately contacts the official
google/madlad400-3b-mt repository for model artifacts. It sends no requirements,
translations or benchmark data; telemetry and implicit credentials are disabled.
Preparation dependencies are isolated from the runtime environment.

The runtime adapter has no downloader, cloud SDK, HTTP model endpoint or fallback.
It verifies local file hashes once on load and reuses a CPU translator. Hashes
detect accidental replacement, not malicious replacement of both data and manifest.
IT may transfer the verified directory to air-gapped runtime machines.
Protect local artifacts and do not mutate them while a model is loaded.
The outbound test guard verifies Python socket use; it is not an OS firewall
or proof about every native-library syscall. Deployment network/access controls
remain future work; this prototype is not production secure.


## Qwen challenger preparation and runtime

scripts/prepare_qwen_model.py deliberately downloads only the pinned official Qwen
checkpoint and pinned llama.cpp source during explicit preparation. Acquisition
uses no implicit credentials and disables hub telemetry. It sends no document text.
Optional build dependencies remain separate; local_tools and model caches are ignored.
Quantization and translation operate locally. The Qwen adapter has no network
client, hub import, model server, API key, update check, downloader or fallback.
The exact official model is loaded in-process from the verified Q5_K_M GGUF.

Rejected raw output, including any unexpected reasoning tags, is confidential local
benchmark evidence only. It is not accepted as translated document content. Keep
these artifacts in approved internal storage. Existing socket guards remain active;
they do not constitute OS-level network isolation or production security approval.
# PDF job privacy and limits

PDF processing remains local. Uploads have bounded byte/page/block/text counts and
a bounded in-process queue. User filenames are display metadata only: generated
UUID directories contain a fixed source.pdf filename. No external links, embedded
actions or remote assets are followed. Output HTML is escaped text and is rendered
locally; it cannot import document-provided assets or scripts.

Valid source PDFs and review state are stored locally in generated job directories.
Invalid uploads are removed before a translation job is accepted. Atomic state.json
writes preserve saved edits across refresh/restart. These files contain confidential
text in plaintext: restrict filesystem access. Retention starts at the last state
update; active processing is exempt. Cleanup runs every 30 seconds and at startup.
Shutdown retains saved jobs. A hard crash requires a later application run to clean
expired artifacts; this is not secure erasure. Backups/downloads remain outside
application retention. An in-flight inference is not forcibly interrupted.

Use localhost and one server worker. The document endpoints are not authenticated;
do not expose this prototype to untrusted LAN users. Existing authentication and
authorization requirements before multi-user deployment still apply. Protected
token checks do not prove English accuracy. Human approval is mandatory for export.
## PDF review/export update

Explicit approval is required for every unit before export. Failed translations
remain visible for manual resolution. Review text is escaped during rendering;
internal placeholder syntax and code fences cannot be approved. Approval/export
require recognized source engineering values to retain exact occurrence counts.
Human edits are not automatically verified as English or semantically correct. Session storage
holds only the opaque job ID. Generated PDFs use fixed filenames within UUID
directories and are invalidated on edit and removed on deletion/expiry. Diagnostic logs contain exception types and generated
job/unit IDs, not requirement text, model output or personal filesystem paths.
