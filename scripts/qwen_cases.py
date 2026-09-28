"""Fixed synthetic canonical-placeholder matrix; no transport encoding."""
import csv
import io
import json
from app.benchmark.dataset import parse_dataset
from app.benchmark.models import BenchmarkCase, BenchmarkDataset
from app.protection.protector import EngineeringTokenProtector
from scripts.madlad_placeholder_experiment import template

COUNTS = (1, 2, 3, 6, 10)
DIRECTIONS = tuple(pair for language in ("ja", "hi", "es", "zh-Hans", "zh-Hant")
                   for pair in (("en", language), (language, "en")))

def matrix_dataset() -> BenchmarkDataset:
    rows = []
    protector = EngineeringTokenProtector()
    for source, target in DIRECTIONS:
        for count in COUNTS:
            terms = tuple("ENGINEERINGTOKEN" + chr(65+i) for i in range(count))
            text = template(source, count)
            for i, term in enumerate(terms, 1):
                text = text.replace(f"__IAST_P{i:04d}__", term)
            case = BenchmarkCase(case_id=f"Q-MATRIX-{source}-{target}-{count}",
                source_language=source, target_language=target, category="MULTI_CLAUSE",
                source_text=text, protected_terms=terms, notes=f"Synthetic; expected {count} placeholders.")
            assert len(protector.protect(text, terms).protected_spans) == count
            rows.append(case)
    rows.extend((
        BenchmarkCase(case_id="Q-former-japanese-failure", source_language="en", target_language="ja",
            category="NEGATION", source_text="The ECU shall not activate the warning lamp when vehicle speed is below 10 km/h.",
            protected_terms=("ECU",), notes="Exact former MADLAD failure."),
        BenchmarkCase(case_id="Q-repeated-values", source_language="en", target_language="ja",
            category="NUMBER_UNIT", source_text="The controller shall wait 500 ms and then wait 500 ms.",
            notes="Equal values must use distinct canonical placeholders."),
    ))
    stream=io.StringIO(newline="")
    writer=csv.writer(stream)
    writer.writerow(("case_id","source_language","target_language","category","source_text","protected_terms_json","notes"))
    for row in rows:
        writer.writerow((row.case_id,row.source_language,row.target_language,row.category,
                         row.source_text,json.dumps(row.protected_terms),row.notes))
    return parse_dataset(stream.getvalue().encode("utf-8"),"qwen_canonical_matrix.csv")
