# Translation workflow adaptation

Implementation snapshot: 9 October 2026.

Reference inspected: https://github.com/davideuler/pdf-translator-for-human
and its master/translation_cache.py and master/pdf_translator/core.py.
No third-party code or new dependency was imported. The reference supplies
workflow ideas, not evidence of engineering translation accuracy.

## Changes

- English generation now reserves expansion for prose and one copy of each
  immutable protected token, plus the existing allowance. It retains the
  1024 output ceiling and 4096 default context guard. It never truncates input.
- PDF processing reuses successful exact-text translations only within the
  same worker job. Model, direction, prompt and protection settings are fixed
  for that job. Failed outputs and reviewer edits are not cached. No cache
  survives the worker invocation; no additional persistent source cache exists.
- Reused items retain distinct references, status and explicit approval.
  Reuse repeats the engineering review integrity gate, and is visible in UI.
- Completed results appear progressively, with source and editable translation
  side by side. Mobile layout stacks the columns. Original document order is
  preserved. Editing and approval become available after processing completes.

## Preserved contracts

Same local model and TranslationService; exact protected literal identity/counts; numeric/time
protection; strict rejection; one bounded contract retry; labels retained;
no source-language or sentence-specific rules; no output cleanup or repair;
no external translation service; no automatic approval.

## Verification status

The initial workflow adaptation was reviewed as source only, without tests or
model requests, at the user's explicit request. Translation
quality and runtime behavior remain unverified for this revision. This is not
an all-pass claim for the sample PDF or a guarantee of semantic correctness.

## Approved English contract follow-up

On 9 October 2026, targeted diagnostics showed that marker-emitting output
constraints could corrupt grammatical roles, while uninterrupted original input
and natural literal output produced the correct requirement. The user explicitly
approved replacing mandatory model-emitted anchors with strict literal validation.

English now uses qwen_english_literals_v1. Canonical protection is still created
first; the same metadata supplies the lexical source and exact output inventory.
Output recognition reuses EngineeringTokenProtector and exact original terms.
The complete literal multiset must match before output spans are assigned their
canonical identities and TranslationService performs final integrity/restoration.
No prose or literal is repaired. Model, decoding, context, bounded retry and review
approval gates are retained. Non-English target routing is unchanged.

The targeted real manual endpoint returned HTTP 200 and passed integrity for all
five protected spans. Records are in tmp/strict_literal_api_result.json and
related targeted diagnostic files. The source and resulting sentence are not in
production code or permanent tests. The normal suite was not executed; synthetic
regression expectations were updated. This is targeted evidence, not acceptance
of every PDF unit or unseen requirement.
