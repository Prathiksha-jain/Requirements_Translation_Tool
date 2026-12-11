# Translation test report (11 December 2026)

Setup: Qwen3 14B, meaning check on, separate test server with an empty
translation memory. All test text is synthetic. Reviewed by Claude, not by a
native-speaking engineer.

## What was run
| Test | Documents | Result |
|---|---|---|
| 10 languages to English | 10 PDFs, 12 requirements each | all translated and exported |
| English to 10 languages | 10 PDFs, 12 requirements each | all translated and exported |
| Japanese specifications to English | 5 PDFs with tables and lists | all translated and exported |

After the last fixes, the 5 Japanese documents and English to Japanese,
Traditional Chinese, German, Spanish and Hindi were rerun. The other 15 runs
were not repeated. A final Japanese and Spanish wording fix was checked on one
sentence each, not with a full rerun.

## Quality
- **Into English:** no serious meaning error seen in the last runs.
- **Into Chinese, German, French, Italian, Portuguese, Spanish, Korean, Japanese:** mostly
  correct, some awkward wording; have a speaker review before use. Korean
  loses "inclusive" in the 9 V to 16 V requirement, without a warning.
- **Into Hindi:** not reliable. Meaning errors remain and some get no warning.

## Known limits
- Japanese safety goals ending in "〜すること" become "To prevent ..." instead of
  "shall prevent". The tool shows a warning.
- The meaning check raises some false alarms and misses some errors. Review
  every translation before approving it.
- A long requirement may have its condition scope changed ("A or B for 2 s").
