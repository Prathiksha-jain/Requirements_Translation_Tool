# Synthetic starter dataset (schema version 1)

These 50 cases are synthetic, non-confidential software-development fixtures.
They were not derived from IAST/customer documents. They are not approved
translations, final ground truth, or sufficient evidence to select a production
translation model.

45 English-source cases cover all five target variants. Five synthetic non-English
cases exercise reverse directions. Bilingual reviewers must approve representative
reverse-direction material before quality evaluation.

The CSV is UTF-8. protected_terms_json is a JSON array inside a CSV cell.
There are no reference translations. Unicode, commas, embedded quotes and a
multiline requirement exercise serialization. Never add confidential data here;
use ignored local_data/benchmark/ instead.