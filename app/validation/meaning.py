"""Back-translation meaning check.

The translation is translated back into the source language with the same
local model, then the model compares the original with the back-translation
(both in one language, which is easier and more reliable than judging two
languages at once). The verdict is advisory: it points the reviewer at
possible meaning changes, it never edits or approves a translation.
"""
import json
import re
from time import perf_counter

from app.domain.enums import language_display_name

VERDICTS = ("same", "minor", "different")
JUDGE_SYSTEM = """You check translations of automotive engineering requirements.
You get the ORIGINAL requirement in {language}, its TRANSLATION, and a BACK-TRANSLATION of that translation into {language}.
Compare the meaning of the ORIGINAL with the TRANSLATION, using the BACK-TRANSLATION to help you read it. Ignore wording, word order, synonyms and style.
Go through the ORIGINAL phrase by phrase and report only differences that would change how an engineer implements or tests the requirement:
- a missing or added condition, action, object or qualifier (for example auxiliary, both, each, all, consecutive, only, again);
- negation; obligation strength (shall / should / may / shall not);
- numbers, units, limits, signal, state or component names;
- comparison direction and whether a boundary is included (more than vs at least);
- timing (within / after / until / while / for / starting from); who performs an action; AND/OR logic and condition scope.
Answer "same" when nothing from this list differs, "minor" for a small nuance that does not change implementation, and "different" only when you can name a concrete difference from the list. Never report a difference you cannot point to in the text. The BACK-TRANSLATION is only a reading aid: a different word for the same thing there (for example a synonym of a component name) is not a difference; judge the TRANSLATION itself.
Write each issue as one short English sentence naming the phrase. Return only JSON."""
JUDGE_USER = "ORIGINAL:\n{original}\n\nTRANSLATION:\n{translation}\n\nBACK-TRANSLATION:\n{back}"
JUDGE_GRAMMAR = r'''
root ::= "{\"verdict\":\"" verdict "\",\"issues\":[" issues? "]}"
verdict ::= "same" | "minor" | "different"
issues ::= issue ("," issue){0,4}
issue ::= "\"" char{1,240} "\""
char ::= [^"\\\x00-\x1f] | "\\" ["\\/nt]
'''


CONFIRM_SYSTEM = """You check translations of automotive engineering requirements.
You get the ORIGINAL requirement in {language} and its TRANSLATION in {target}. Read both carefully and compare them directly.
Report only differences that change what an engineer implements or tests: a missing or added condition, action or qualifier; negation; obligation strength (shall / should / may / shall not); a number, unit, limit, name or ID; comparison direction or whether a boundary is included; timing words (while / until / within / after / before / for); AND/OR logic.
Different words for the same thing (synonyms, word order, style) are never a difference.
Answer "same" when nothing from this list differs, "minor" for a small nuance, "different" only for a concrete difference you can quote from both texts. Return only JSON."""
CONFIRM_USER = "ORIGINAL:\n{original}\n\nTRANSLATION:\n{translation}"


def judge_messages(original: str, back: str, language: str, translation: str = "") -> list[dict[str, str]]:
    name = language_display_name(language)
    return [{"role": "system", "content": JUDGE_SYSTEM.format(language=name)},
            {"role": "user", "content": JUDGE_USER.format(original=original, translation=translation or "(not shown)",
                                                          back=back)}]


_NOT_A_CHANGE = re.compile(r"equivalent|which is similar|are synonyms|is similar but|does not change|doesn't change|same meaning|synonym|no (?:real |actual )?difference|"
                          r"slight(?:ly)? different in (?:nuance|wording)|only (?:a )?(?:wording|stylistic)", re.IGNORECASE)


def parse_verdict(raw: str) -> dict:
    data = json.loads(raw)
    verdict = data.get("verdict")
    issues = data.get("issues", [])
    if verdict not in VERDICTS or not isinstance(issues, list):
        raise ValueError("Invalid meaning-check verdict.")
    issues = [str(issue).strip().lstrip("> ").strip() for issue in issues if str(issue).strip()]
    if verdict == "same":
        issues = []
    if verdict == "different":
        # Drop points the judge itself calls equivalent; none left = a nuance.
        real = [issue for issue in issues if not _NOT_A_CHANGE.search(issue)]
        if issues and not real:
            verdict = "minor"
        elif real:
            issues = real
    return {"verdict": verdict, "issues": issues}


def judge(engine, original: str, back: str, language: str, translation: str = "") -> dict:
    """Ask the loaded model whether the back-translation keeps the original meaning."""
    from llama_cpp import LlamaGrammar
    grammar = LlamaGrammar.from_string(JUDGE_GRAMMAR, verbose=False)
    messages = judge_messages(original, back, language, translation)
    with engine._lock:
        response = engine._runtime.create_chat_completion(
            messages=messages, grammar=grammar, max_tokens=512, temperature=0.0, top_p=1.0,
            top_k=1, min_p=0.0, repeat_penalty=1.0, seed=engine.decoding.seed, stream=False)
    choice = response["choices"][0]
    if choice.get("finish_reason") != "stop":
        raise ValueError("Meaning check output was cut off.")
    return parse_verdict(choice["message"]["content"])


def confirm(engine, original: str, translation: str, issues: list[str], language: str, target: str) -> dict:
    """Independent second look at a 'different' verdict: the two languages
    compared directly, without the back-translation (which can add its own
    errors). A difference is reported only when both looks agree."""
    from llama_cpp import LlamaGrammar
    grammar = LlamaGrammar.from_string(JUDGE_GRAMMAR, verbose=False)
    messages = [{"role": "system", "content": CONFIRM_SYSTEM.format(language=language_display_name(language),
                                                                     target=language_display_name(target))},
                {"role": "user", "content": CONFIRM_USER.format(original=original, translation=translation)}]
    with engine._lock:
        response = engine._runtime.create_chat_completion(
            messages=messages, grammar=grammar, max_tokens=512, temperature=0.0, top_p=1.0,
            top_k=1, min_p=0.0, repeat_penalty=1.0, seed=engine.decoding.seed, stream=False)
    choice = response["choices"][0]
    if choice.get("finish_reason") != "stop":
        raise ValueError("Meaning confirmation output was cut off.")
    return parse_verdict(choice["message"]["content"])


def summary(result: dict) -> str:
    if result["verdict"] == "same":
        return "Meaning check passed: the back-translation matches the original."
    label = "Possible meaning difference" if result["verdict"] == "different" else "Small nuance difference"
    issues = " ".join(result["issues"]) or "See the back-translation."
    return f"{label}: {issues}"


def check_meaning(translate_back, engine, source_text: str, source_language: str, translation: str = "",
                  target_language: str = "") -> dict:
    """Run back-translation and comparison; failures become an 'unavailable' result."""
    started = perf_counter()
    try:
        back = translate_back()
        result = judge(engine, source_text, back, source_language, translation)
        if result["verdict"] == "different" and translation and target_language:
            try:
                checked = confirm(engine, source_text, translation, result["issues"], source_language, target_language)
                if checked["verdict"] != "different":
                    result = {**checked, "first_opinion": result["issues"]}
            except Exception:
                pass  # Keep the first verdict.
        result["back_translation"] = back
    except Exception as exc:  # Advisory: never block a translation.
        result = {"verdict": "unavailable", "issues": [], "back_translation": None,
                  "error": type(exc).__name__}
    result["seconds"] = perf_counter() - started
    result["summary"] = (summary(result) if result["verdict"] in VERDICTS
                         else "Meaning check could not be completed for this text.")
    return result
