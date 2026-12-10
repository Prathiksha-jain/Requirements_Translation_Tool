"""Whole-sentence English translation using the already loaded local runtime."""
from collections import Counter
import json
import re
import unicodedata
from time import perf_counter

from app.domain.exceptions import EngineOutputError, InputTooLongError
from app.domain.enums import language_display_name
from app.domain.models import TranslationRequest, TranslationResult
from app.protection.patterns import CANONICAL_PLACEHOLDER
from app.protection.typed import literal_source, decode_literals, VISIBLE_TYPES
from app.protection.protector import EngineeringTokenProtector
from app.protection.exceptions import ProtectionError, PlaceholderIntegrityError
from app.translation.qwen import QwenTranslationEngine, validate_output
from app.translation.qwen import WRAPPER as OUTPUT_WRAPPER, REASONING as OUTPUT_REASONING
from app.translation.qwen_prompt import CHAT_TEMPLATE
from app.translation.guidance import current_guidance
from app.translation.english_quality import EnglishSurfaceQualityError, validate_english_surface
from app.translation.structured.ordered import validate_text
from app.translation.structured.slots import StructuredOutputError
from app.translation.structured.trace import StructuredTrace, observe

PROMPT_ID = "qwen_english_literals_v11"
SYSTEM = """Translate the complete user text from {source_language} faithfully into professional English; return only the translation. Copy technical identifiers, values and complete code expressions verbatim, including operators, internal spaces and occurrence counts. Preserve subject/actor, action, object and agency: who performs each action and what receives it. Keep who grants permission or control; do not change an entity permitting an action into one permitted to act. Preserve comparison direction, negation, state transitions and before/after/until relationships. Distinguish pending, ongoing and completed actions. Make AND/OR grouping, condition scope and timing scope explicit; attach each duration to its original condition or action. Use shall for source-mandated actions; keep descriptive text ordinary and preserve may, should and optional force. Preserve simultaneous, alternative, sequential and persistent relationships. State explicitly whether duration belongs to one condition, an individual alternative, the grouped condition, or action start/completion timing; give a timed AND/OR group its own grammatical subject. Use lifecycle-appropriate verbs: prevent/cancel initiation before start and stop/terminate active operation after start. Refer back without repeating technical literals beyond their source counts. Translate every modifier and qualifier of each noun (for example auxiliary, primary, both, each, consecutive, only); never shorten a compound technical term to its head noun."""
QUALITY_RETRY = """The previous candidate failed output-quality validation. Translate the complete original source again into clean professional English. Preserve every technical literal exactly, and preserve subject, action, object, agency, condition and timing scope, comparisons, AND/OR, negation, state transitions and modality. Return only the translation."""
SUSPICIOUS = re.compile(r"i\s*a\s*s\s*t[\s_-]*p", re.I)


def validate_english(text: str, request: TranslationRequest, finish_reason: str) -> None:
    validate_output(text, finish_reason)
    if 'required protected tokens' in text.casefold():
        raise EngineOutputError("OUTPUT_CONTRACT", text)
    expected = Counter(CANONICAL_PLACEHOLDER.findall(request.unit.source_text))
    actual = Counter(CANONICAL_PLACEHOLDER.findall(text))
    if actual != expected or any(count != 1 for count in expected.values()):
        raise EngineOutputError("OUTPUT_CONTRACT", text)
    if len(request.protected_values) != len(expected):
        raise EngineOutputError("OUTPUT_CONTRACT", text)
    prose = CANONICAL_PLACEHOLDER.sub(" ", text)
    normalized = unicodedata.normalize("NFKC", prose)
    if SUSPICIOUS.search(normalized):
        raise EngineOutputError("OUTPUT_CONTRACT", text)
    try:
        # Reuse strict raw-value and visible-wrapper detection; never repair output.
        validate_text(prose, request.protected_values)
    except StructuredOutputError as exc:
        raise EngineOutputError("OUTPUT_CONTRACT", text) from exc
    source_prose = CANONICAL_PLACEHOLDER.sub(" ", request.unit.source_text)
    if any(c.isalpha() for c in source_prose) and not re.search(r"[A-Za-z]", prose):
        raise EngineOutputError("OUTPUT_CONTRACT", text)


def english_instructions(request: TranslationRequest, protected_source: str) -> str:
    system = SYSTEM.format(source_language=language_display_name(request.unit.source_language))
    guidance = current_guidance().instruction()
    return system + "\n" + guidance if guidance else system


def reference_id(token: str) -> str:
    """Display the existing slot ordinal without introducing output markers."""
    if not CANONICAL_PLACEHOLDER.fullmatch(token):
        raise ProtectionError("Invalid diagnostic token identity.")
    return str(int(token.removeprefix("__IAST_P").removesuffix("__")))


def retry_feedback(error: PlaceholderIntegrityError, *, fresh: bool = False) -> str:
    """Only validator-produced identities; no previous prose or grammar advice."""
    report = error.report
    lines = ["Previous output violated the protected-literal contract."]
    for label, tokens in (("Missing", report.missing), ("Duplicated", report.duplicated),
                          ("Unknown", report.unknown), ("Changed", report.changed)):
        if tokens:
            lines.append(label + " protected item IDs: " + " ".join(reference_id(token) for token in tokens))
    for count in report.literal_multiplicity:
        lines.append("Protected item IDs " + " ".join(reference_id(token) for token in count.token_ids)
                     + f": required total occurrences {count.expected_count}; previous total occurrences {count.actual_count}.")
    if fresh:
        lines.append("Translate the original source afresh with the exact literal counts above. Preserve explicitly named technical mentions; use an unambiguous English pronoun for an implicit source reference instead of expanding it into another technical name. Do not expand or restate the same source condition. Preserve every original condition, action, comparison and timing relationship. Match the source paragraph structure. Return only its translation; do not append literal lists, copied terms, explanations or validation data.")
    else:
        lines.append("Revise the previous translation to satisfy this contract while retaining the complete meaning of the original source. Copy every engineering literal character for character, including internal whitespace, case, symbols and operators, and preserve its source occurrence count. Do not add technical values or output internal token IDs.")
    return "\n".join(lines)


def retry_instructions(request: TranslationRequest, error: PlaceholderIntegrityError,
                       instructions: str) -> str:
    """Make internal diagnostic IDs interpretable only on a contract retry.

    The source remains uninterrupted natural text. Reference data comes from
    its existing protected spans, never from rejected model prose. Feedback
    still contains only diagnostic token IDs; the separate reference gives
    those IDs their exact original identity and required multiplicity.
    """
    affected = set(error.report.missing + error.report.duplicated + error.report.changed)
    identities: dict[str, list[str]] = {}
    for token, literal in zip(CANONICAL_PLACEHOLDER.findall(request.unit.source_text),
                              request.protected_values):
        identities.setdefault(literal, []).append(token)
    reference = []
    observed = {token: count.actual_count for count in error.report.literal_multiplicity
                for token in count.token_ids}
    for literal, tokens in identities.items():
        if affected.intersection(tokens):
            previous_count = observed.get(tokens[0])
            previous = f' The previous candidate used it {previous_count} time(s).' if previous_count is not None else ''
            reference.append(f'For protected item {", ".join(reference_id(token) for token in tokens)}, the original literal is {json.dumps(literal, ensure_ascii=False)}. Copy this exact literal {len(tokens)} time(s) in the complete English output.{previous}')
    context = ""
    if reference:
        context = "Literal count instructions (not document text):\n" + "\n".join(reference) + "\n"
    # Keep the small, actionable literal contract beside the source and avoid
    # duplicating the complete feedback in SYSTEM and the follow-up USER turn.
    return (instructions + "\n" + context
            + " These are total output counts. Use unambiguous references or combine redundant candidate wording without changing original conditions, actions, comparisons or timing. Output the source literals, never diagnostic IDs or contract data.")


def retry_prompt(source: str, system: str, feedback: str, previous: str | None) -> str:
    """Keep original source and retry instructions in separate chat turns."""
    if previous is None:
        return CHAT_TEMPLATE.format(system=system + "\n" + feedback, user=source)
    if "<|" in previous or "|>" in previous:
        raise EngineOutputError("OUTPUT_CONTRACT", previous)
    return (CHAT_TEMPLATE.format(system=system, user=source)
            + previous + "<|im_end|>\n<|im_start|>user\n"
            + feedback + "<|im_end|>\n<|im_start|>assistant\n")


def duplicated_literals_only(error: PlaceholderIntegrityError) -> bool:
    """Regenerate pure repetition failures without replaying invalid wording."""
    report = error.report
    if not report.duplicated or report.missing or report.unknown or report.changed or report.suspicious:
        return False
    return True


def highlight_repeated_literals(candidate: str, request: TranslationRequest,
                                error: PlaceholderIntegrityError) -> str:
    """Locate over-represented mentions in rejected assistant data, not source.

    Every occurrence of an affected literal is highlighted: counts alone do not
    establish which grammatical reference needs to change. No prose is edited.
    Existing plain-output validation rejects any copied diagnostic formatting.
    """
    if not duplicated_literals_only(error) or "**" in candidate:
        raise EngineOutputError("OUTPUT_CONTRACT", candidate)
    affected = set(error.report.duplicated)
    values = {value for token, value in zip(CANONICAL_PLACEHOLDER.findall(request.unit.source_text),
                                           request.protected_values) if token in affected}
    spans = EngineeringTokenProtector().protect(candidate, request.protected_values).protected_spans
    parts: list[str] = []
    cursor = 0
    for span in spans:
        if span.original_text in values:
            parts.extend((candidate[cursor:span.start_position], "**", span.original_text, "**"))
            cursor = span.end_position
    parts.append(candidate[cursor:])
    return "".join(parts)


def translate_english(engine: QwenTranslationEngine, request: TranslationRequest) -> TranslationResult:
    """One completion normally; one shared contract/surface-quality retry."""
    unit = request.unit
    if "<|" in unit.source_text or "|>" in unit.source_text:
        raise EngineOutputError("OUTPUT_CONTRACT", "")
    protected_source = literal_source(unit.source_text, request.protected_semantics, request.protected_values)
    if "<|" in protected_source or "|>" in protected_source:
        raise EngineOutputError("OUTPUT_CONTRACT", "")
    instructions = english_instructions(request, protected_source)
    prompt = CHAT_TEMPLATE.format(system=instructions, user=protected_source)
    with engine._lock:
        # Expand only prose; immutable literals need one exact copy. Full
        # source/prompt/output context checks still apply before each call.
        prose_source = CANONICAL_PLACEHOLDER.sub(" ", unit.source_text)
        prose_count = len(engine._runtime.tokenize(prose_source.encode(), add_bos=False, special=False))
        copy_count = sum(len(engine._runtime.tokenize(value.encode(), add_bos=False, special=False))
                         for value in request.protected_values)
        budget = max(96, 3 * prose_count + copy_count + 32)
        for attempt in range(2):
            tokens = engine._runtime.tokenize((prompt + getattr(engine, "assistant_prefix", "")).encode(),
                                              add_bos=False, special=True)
            if budget > min(1024, engine.decoding.max_tokens) or len(tokens) + budget > engine.decoding.context_size:
                raise InputTooLongError("Complete English requirement exceeds local output/context budget.")
            started = perf_counter()
            response = engine._runtime.create_completion(
                prompt=tokens, max_tokens=budget, temperature=0.0, top_p=1.0,
                top_k=1, min_p=0.0, repeat_penalty=1.0, seed=engine.decoding.seed,
                stop=["<|im_end|>"], echo=False, stream=False,
            )
            elapsed = perf_counter() - started
            choices = response["choices"]
            if len(choices) != 1 or not isinstance(choices[0].get("text"), str):
                raise EngineOutputError("OUTPUT_CONTRACT", "")
            text = choices[0]["text"]
            canonical = None
            try:
                try:
                    validate_output(text, choices[0]["finish_reason"])
                except EngineOutputError:
                    # Known plain-output wrappers may be regenerated. Output
                    # limits, reasoning and chat controls remain hard rejects.
                    if (choices[0]["finish_reason"] == "stop" and not OUTPUT_REASONING.search(text)
                            and (OUTPUT_WRAPPER.search(text) or "```" in text)):
                        raise EnglishSurfaceQualityError("FORMAT_RESIDUE")
                    raise
                canonical = decode_literals(text, unit.source_text, request.protected_semantics, request.protected_values)
                validate_english_surface(canonical, request)
                validate_english(canonical, request, choices[0]["finish_reason"])
            except PlaceholderIntegrityError as exc:
                if attempt == 0:
                    # Localize textual repetition in rejected assistant data;
                    # quantity-only repetition regenerates without that draft.
                    # Rejected prose is never source or instructions.
                    if "<|" in text or "|>" in text:
                        raise EngineOutputError("OUTPUT_CONTRACT", text) from exc
                    system = retry_instructions(request, exc, instructions)
                    fresh = duplicated_literals_only(exc)
                    feedback = ("VALIDATION FEEDBACK (instructions, not document text):\n"
                                + retry_feedback(exc, fresh=fresh))
                    textual_repeat = fresh and any(
                        token in exc.report.duplicated and kind in VISIBLE_TYPES
                        for token, kind in zip(CANONICAL_PLACEHOLDER.findall(unit.source_text),
                                               request.protected_semantics))
                    if textual_repeat:
                        feedback += "\nBold text in the previous assistant draft locates every mention of over-repeated technical literals; it does not identify which grammatical reference is redundant. Generate a faithful translation of the original source with the required counts, using pronouns for implicit references. Return plain text only, without diagnostic highlights or appended notes."
                        prompt = retry_prompt(protected_source, system, feedback,
                                              highlight_repeated_literals(text, request, exc))
                    elif fresh:
                        # Repeated technical content in assistant history can
                        # prime the same invalid wording again. Regenerate from
                        # the unchanged original source with the exact contract.
                        prompt = retry_prompt(protected_source, system, feedback, None)
                    else:
                        feedback += "\nWhere the previous count is too high, use an unambiguous reference or combine redundant candidate clauses instead of repeating a technical literal. Preserve every original condition, action and timing relationship, every required occurrence, and the original meaning. Do not translate this validation feedback. Return only the complete corrected translation of the earlier original source."
                        prompt = retry_prompt(protected_source, system, feedback, text)
                    continue
                raise EngineOutputError("OUTPUT_CONTRACT", text) from exc
            except EnglishSurfaceQualityError as exc:
                if attempt == 0:
                    # Corrupt/control characters are never replayed as model
                    # context. Other rejected prose remains assistant data only.
                    previous = None if exc.code in {"CONTROL_CHARACTER", "REPLACEMENT_CHARACTER", "RESERVED_TOKEN", "COPIED_SOURCE", "WRONG_LANGUAGE", "WRONG_SCRIPT"} else text
                    prompt = retry_prompt(protected_source, instructions, QUALITY_RETRY, previous)
                    continue
                raise EngineOutputError("OUTPUT_CONTRACT", text) from exc
            except (ProtectionError, StructuredOutputError) as exc:
                raise EngineOutputError("OUTPUT_CONTRACT", text) from exc
            finally:
                observe(StructuredTrace(raw_model_output=text, canonical_translation=canonical,
                    inference_seconds=elapsed, prompt_tokens=len(tokens),
                    completion_tokens=response.get("usage", {}).get("completion_tokens", 0), output_budget=budget))
            break
    return TranslationResult(unit_id=unit.unit_id, source_text=unit.source_text,
        translated_text=canonical, source_language=unit.source_language,
        target_language=unit.target_language, engine_id=engine.engine_id)
