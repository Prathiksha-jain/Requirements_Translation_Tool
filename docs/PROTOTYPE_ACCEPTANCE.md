# Prompt 8B acceptance — 2026-09-28

Actual local FastAPI server: GET /health and GET / returned HTTP 200.
The real browser form submitted POST /api/v1/translate to the installed
Qwen3-4B-Instruct-2507 Q5_K_M through in-process llama-cpp-python.
No hosted inference, runtime download or model HTTP server was used.

## Plain English → Spanish

Source: The vehicle shall display a warning when the door is open.

Actual output: El vehículo deberá mostrar una advertencia cuando la puerta esté abierta.

Engine: qwen3-4b-instruct-2507-q5km-structured

Prompt: qwen_structured_slots_v1

Initial API timing: 4.41 s model load + 23.16 s translation.
The first browser repeat used the same loaded instance and took 4.30 s.
These are individual observations, not performance guarantees.
The actual browser result panel displayed the Spanish output.

## Engineering English → Japanese

Source: REQ_BMS_102: If SOC < 10%, the BMS shall issue DTC P0A7F within 500 ms.

Explicit terms: SOC, BMS

Six original protected values: REQ_BMS_102; SOC; < 10%; BMS; P0A7F; 500 ms.

The first observed output copied all linguistic English segments unchanged.
An exact-source echo rejection was added; the final real browser retest returned
HTTP 422 with structured_output_error and displayed:
"The local model did not return a valid translation structure."
The result panel remained hidden. No partial translation was displayed.
This case is a safe rejection, not a successful Japanese translation.

## Hindi → English

Source: REQ_BMS_102: यदि SOC < 10%, तो BMS को 500 ms के भीतर DTC P0A7F जारी करना चाहिए।

Explicit terms: SOC, BMS

Actual browser outcome: structured_output_error, with the same sanitized error
message and no usable partial output. No fallback was invoked. This case remains
a translation-quality/structured-output limitation, not a successful translation.

## Automated verification

Additional protected English → Spanish browser check succeeded:

Source: The ECU shall respond within 500 ms.

Output: El ECU deberá responder dentro de 500 ms.

Explicit term: ECU. Both protected spans (ECU and 500 ms) survived exactly;
canonical integrity passed. Translation took 50.10 s with the model already loaded.
This illustrates CPU latency variation and is not a benchmark.

Responsive check at 390 px width showed no horizontal overflow. Language swap
changed en/es to es/en without translating. Clear emptied the source and hid the
result. Desktop and mobile screenshots were visually inspected.
Copy Translation changed to Copied, and browser clipboard contents matched the
actual generated translation exactly.

- Initial focused API/structured tests: 36 passed.
- After regression fixes and echo safeguard: 51 affected tests passed.
- Final normal regression: 541 passed, 13 real-model tests deselected.
- Existing Starlette/httpx test-client deprecation warning remains (one warning).
- Browser invalid-pair message was displayed correctly; no JavaScript errors in
  the initial three-case browser check.
- Browser requests were restricted to the local origin during the automated check.
- New application-code scan found only same-origin /api/v1/engines and
  /api/v1/translate fetch calls, no external endpoint or network client.
- No 52-case matrix, 50-case benchmark or MADLAD experiment was run.

Synthetic browser screenshots under local_data/prototype-*.png are deliberately
captured acceptance evidence. The application does not save user-entered text.
