"""Experiment safety checks; no real model or optional dependency required."""
import pytest
from scripts.madlad_placeholder_experiment import (
    CANDIDATES, COUNTS, DIRECTIONS, cases, inspect_output, transport_input,
)

@pytest.mark.parametrize("name,syntax", CANDIDATES)
def test_exact_identity_reordering_and_unicode(name, syntax):
    original = "__IAST_P0001__ 日本語 中文 हिन्दी español __IAST_P0002__."
    encoded, mapping = transport_input(original, syntax)
    assert inspect_output(encoded, mapping, syntax)["canonical_output"] == original
    reversed_output = " ".join(reversed(list(mapping)))
    result = inspect_output(reversed_output, mapping, syntax)
    assert result["passed"]
    assert result["canonical_output"] == "__IAST_P0002__ __IAST_P0001__"

@pytest.mark.parametrize("name,syntax", CANDIDATES)
@pytest.mark.parametrize("corruption", ["missing","duplicate","unknown","malformed","fullwidth","canonical_invention","extended"])
def test_corruption_fails_without_partial_decoding(name, syntax, corruption):
    encoded, mapping = transport_input("Use __IAST_P0001__.", syntax)
    marker = next(iter(mapping))
    if corruption == "missing": output = "Use nothing."
    elif corruption == "duplicate": output = encoded + " " + marker
    elif corruption == "unknown": output = encoded + " " + syntax.format(number=9999)
    elif corruption == "malformed": output = encoded.replace("0001", "001")
    elif corruption == "fullwidth": output = encoded.replace("IAST", "ＩＡＳＴ")
    elif corruption == "canonical_invention": output = encoded + " __IAST_P9999__"
    else: output = encoded.replace(marker, marker + "X")
    result = inspect_output(output, mapping, syntax)
    assert not result["passed"]
    assert result["canonical_output"] is None

@pytest.mark.parametrize("name,syntax", CANDIDATES)
def test_collision_rejected(name, syntax):
    with pytest.raises(ValueError, match="collision"):
        transport_input("Source " + syntax.format(number=1) + " __IAST_P0001__", syntax)

@pytest.mark.parametrize("name,syntax", CANDIDATES)
def test_unknown_plus_expected_is_not_accepted(name, syntax):
    encoded, mapping = transport_input("__IAST_P0001__", syntax)
    output = encoded + " I A S T P9999"
    assert not inspect_output(output, mapping, syntax)["passed"]

def test_matrix_coverage():
    matrix = cases()
    assert len(matrix) == 47
    for source, target in DIRECTIONS:
        assert set(COUNTS) <= {c.count for c in matrix if (c.source_language,c.target_language)==(source,target)}
    assert all(c.target_language != "zh-Hant" for c in matrix)
    for c in matrix:
        for _, syntax in CANDIDATES:
            encoded, mapping = transport_input(c.canonical_text, syntax)
            assert len(mapping) == c.count
            assert inspect_output(encoded,mapping,syntax)["canonical_output"] == c.canonical_text


@pytest.mark.parametrize("name,syntax", CANDIDATES)
def test_non_placeholder_text_unchanged(name, syntax):
    original = "  日本語 中文 हिन्दी español: ordinary prose.\n"
    encoded, mapping = transport_input(original, syntax)
    assert encoded == original and mapping == {}
    assert inspect_output(encoded, mapping, syntax)["canonical_output"] == original

@pytest.mark.parametrize("round_trip_ok", [True, False])
def test_experiment_gates_inference_and_writes_evidence(tmp_path, monkeypatch, round_trip_ok):
    import json
    import sys
    from types import SimpleNamespace
    from scripts import evaluate_madlad_placeholders as experiment
    from scripts.madlad_placeholder_experiment import ExperimentCase
    (tmp_path / "tokenizer_config.json").write_text(
        '{"extra_ids":0,"additional_special_tokens":[]}', encoding="utf-8")
    calls = []
    class Tokenizer:
        def __init__(self, **kwargs): pass
        def encode(self, text, **kwargs): return list(text)
        def decode(self, pieces): return "".join(pieces) + ("" if round_trip_ok else " altered")
        def piece_to_id(self, text): return 0
        def unk_id(self): return 0
    class Engine:
        metadata = SimpleNamespace(model_dump=lambda: {"test_runtime": True})
        def __init__(self, *args, **kwargs): pass
        def translate(self, request):
            calls.append(request)
            return SimpleNamespace(translated_text=request.unit.source_text)
    monkeypatch.setattr(experiment, "MadladTranslationEngine", Engine)
    monkeypatch.setattr(experiment, "get_settings", lambda: SimpleNamespace(madlad_model_dir=tmp_path))
    monkeypatch.setitem(sys.modules, "sentencepiece", SimpleNamespace(SentencePieceProcessor=Tokenizer))
    monkeypatch.setattr(experiment, "CANDIDATES", (CANDIDATES[0],))
    monkeypatch.setattr(experiment, "cases", lambda: (
        ExperimentCase("fake-only", "en", "ja", "Use __IAST_P0001__.", 1),))
    directory = experiment.run(tmp_path / "results")
    manifest = json.loads((directory / "manifest.json").read_text())
    summary = manifest["summary"][0]
    assert summary["tokenizer_passed"] is round_trip_ok
    assert len(calls) == (1 if round_trip_ok else 0)
    assert summary["eligible"] is round_trip_ok
    assert summary["selected"] is False
    assert all((directory / name).is_file() for name in ("cases.json","results.jsonl","tokenizer.json","manifest.json"))
