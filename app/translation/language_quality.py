"""Deterministic target-language and automotive-semantics checks.

These checks never edit model text. They detect observable failures that a
literal-integrity check cannot see:

* copied source text returned as the "translation";
* prose in the wrong script or (for Latin-script pairs) the wrong language;
* a unit word repeated after a protected value that already carries its unit
  (for example ``200 ms秒``);
* a comparison word repeated beside a protected comparison that already carries
  its operator (for example ``≥ 50 km/h以上``);
* lost obligation (``shall``/``must``) between source and translation.

Hard failures are returned as codes for a retry/reject decision; modality loss
is reported as a review warning because legitimate phrasings vary by language.
"""
from __future__ import annotations

import re
import unicodedata

from app.protection.patterns import CANONICAL_PLACEHOLDER, NUMBER_UNIT
from app.protection.protector import EngineeringTokenProtector
from app.protection.exceptions import ProtectionError

LATIN_LANGUAGES = frozenset(("en", "es", "de", "fr", "it", "pt"))

# ---------------------------------------------------------------- scripts

def _script(char: str) -> str | None:
    if not unicodedata.category(char).startswith("L"):
        return None
    code = ord(char)
    if 0x3040 <= code <= 0x30FF or 0x31F0 <= code <= 0x31FF or 0xFF66 <= code <= 0xFF9D:
        return "kana"
    if (0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF or 0xF900 <= code <= 0xFAFF
            or 0x20000 <= code <= 0x2FFFF):
        return "han"
    if 0xAC00 <= code <= 0xD7AF or 0x1100 <= code <= 0x11FF or 0x3130 <= code <= 0x318F:
        return "hangul"
    if 0x0900 <= code <= 0x097F or 0xA8E0 <= code <= 0xA8FF:
        return "devanagari"
    if "LATIN" in unicodedata.name(char, ""):
        return "latin"
    return "other"


def script_profile(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for char in text:
        script = _script(char)
        if script:
            counts[script] = counts.get(script, 0) + 1
    return counts


# Scripts that count as the target language's own writing system.
TARGET_SCRIPTS = {
    "ja": frozenset(("kana", "han")),
    "zh-Hans": frozenset(("han",)),
    "zh-Hant": frozenset(("han",)),
    "ko": frozenset(("hangul", "han")),
    "hi": frozenset(("devanagari",)),
}


# ------------------------------------------------ Latin-script language ID
# Short, distinctive function words. Used only to tell Latin-script languages
# apart for wrong-language detection, never to judge translation quality.
FUNCTION_WORDS = {
    "en": frozenset("the and of to is are shall must be when if within than with for this that not or by from which while".split()),
    "es": frozenset("el la los las y del que es son debe deberá cuando si dentro de con para este esta no por mientras se".split()),
    "de": frozenset("der die das und ist sind muss müssen wenn innerhalb von mit für nicht oder durch während den dem des ein eine zu".split()),
    "fr": frozenset("le la les et du des est sont doit doivent lorsque quand si dans avec pour ce cette ne pas ou par pendant une un".split()),
    "it": frozenset("il lo la gli le e del della che è sono deve devono quando se entro con per questo questa non o da durante un una".split()),
    "pt": frozenset("o a os as e do da que é são deve devem quando se dentro com para este esta não ou por durante um uma".split()),
}
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)


def latin_language_scores(text: str) -> dict[str, int]:
    words = [w.casefold() for w in _WORD.findall(text)]
    return {code: sum(w in vocabulary for w in words) for code, vocabulary in FUNCTION_WORDS.items()}


# --------------------------------------------------------- normalization

def protected_prose(text: str, *, canonical: bool = False) -> str:
    """Return text with engineering literals removed (detection only)."""
    if canonical:
        return CANONICAL_PLACEHOLDER.sub(" ", text)
    try:
        protection = EngineeringTokenProtector().protect(text)
    except ProtectionError:
        return text
    return CANONICAL_PLACEHOLDER.sub(" ", protection.protected_text)


def _comparable(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(_WORD.findall(text))


def _meaningful(prose: str) -> bool:
    words = _WORD.findall(prose)
    letters = sum(len(w) for w in words)
    cjk = sum(1 for c in prose if _script(c) in ("han", "kana", "hangul"))
    return len(words) >= 3 or cjk >= 4 or letters >= 12


# ------------------------------------------------------------ hard checks

def language_problem(source_prose: str, target_prose: str, source_language: str,
                     target_language: str) -> str | None:
    """Return COPIED_SOURCE / WRONG_SCRIPT / WRONG_LANGUAGE, or None.

    Both arguments must already have engineering literals removed.
    """
    if not _meaningful(source_prose):
        return None
    if _comparable(source_prose) and _comparable(source_prose) == _comparable(target_prose):
        if source_language in LATIN_LANGUAGES and target_language in LATIN_LANGUAGES:
            # Mixed-language documents often contain text already in the
            # target language (an English heading in a Spanish spec). Only a
            # copy that is clearly in the source language is an error.
            scores = latin_language_scores(source_prose)
            if scores[source_language] >= 2 and scores[source_language] > scores[target_language]:
                return "COPIED_SOURCE"
            return None
        if script_profile(source_prose).keys() <= {"latin"} and target_language in LATIN_LANGUAGES:
            return None  # Latin text inside a non-Latin source, kept as-is.
        return "COPIED_SOURCE"
    profile = script_profile(target_prose)
    letters = sum(profile.values())
    if not letters:
        return "WRONG_SCRIPT"
    if target_language in TARGET_SCRIPTS:
        own = sum(profile.get(script, 0) for script in TARGET_SCRIPTS[target_language])
        if own < max(1, 0.3 * letters):
            return "WRONG_SCRIPT"
        if target_language in ("zh-Hans", "zh-Hant") and profile.get("kana", 0) > 0.1 * own:
            return "WRONG_SCRIPT"  # Japanese output for a Chinese target.
        if target_language == "ja" and source_language in ("zh-Hans", "zh-Hant") and not profile.get("kana"):
            # Japanese prose of any length uses kana; pure Han is copied Chinese.
            if len(target_prose.strip()) > 8:
                return "WRONG_LANGUAGE"
        return None
    if target_language in LATIN_LANGUAGES:
        foreign = letters - profile.get("latin", 0)
        if foreign > 0.1 * letters:
            return "WRONG_SCRIPT"
        # A single stray CJK/Hangul/Devanagari character inside Latin prose
        # ("Fahrzeugg专geschwindigkeit") is corrupted output, not a translation.
        source_profile = script_profile(source_prose)
        if any(profile.get(script) and not source_profile.get(script)
               for script in ("han", "kana", "hangul", "devanagari")):
            return "WRONG_SCRIPT"
        if source_language in LATIN_LANGUAGES:
            scores = latin_language_scores(target_prose)
            words = len(_WORD.findall(target_prose))
            if (words >= 6 and scores[source_language] >= 3
                    and scores[source_language] > 2 * max(1, scores[target_language])):
                return "WRONG_LANGUAGE"
    return None


# Spelled-out unit names that duplicate a protected value's own unit.
UNIT_WORDS = {
    "ms": "ミリ秒 毫秒 मिलीसेकंड मिली सेकंड milisegundos milisegundo Millisekunden Millisekunde millisecondes milliseconde millisecondi millisecondo milissegundos milissegundo 밀리초 milliseconds millisecond",
    "s": "秒間 秒钟 秒鐘 秒 सेकंड segundos segundo Sekunden Sekunde secondes seconde secondi secondo 초 seconds second",
    "seconds": "秒間 秒钟 秒鐘 秒 सेकंड segundos segundo Sekunden Sekunde secondes seconde secondi secondo 초 seconds second",
    "second": "秒間 秒钟 秒鐘 秒 सेकंड segundos segundo Sekunden Sekunde secondes seconde secondi secondo 초 seconds second",
    "us": "マイクロ秒 微秒 माइक्रोसेकंड microsegundos Mikrosekunden microsecondes microsecondi 마이크로초 microseconds",
    "µs": "マイクロ秒 微秒 माइक्रोसेकंड microsegundos Mikrosekunden microsecondes microsecondi 마이크로초 microseconds",
    "μs": "マイクロ秒 微秒 माइक्रोसेकंड microsegundos Mikrosekunden microsecondes microsecondi 마이크로초 microseconds",
    "min": "分間 分钟 分鐘 मिनट minutos minuto Minuten Minute minutes minuti 분 minutes",
    "h": "時間 小时 小時 घंटे घंटा horas hora Stunden Stunde heures heure ore ora 시간 hours hour",
    "km/h": "キロメートル毎時 キロ毎時 キロ 公里每小时 公里/小时 公里 千米每小时 千米 किलोमीटर kilómetros kilometros Kilometer kilomètres chilometri quilômetros quilómetros 킬로미터 kilometers kilometres",
    "V": "ボルト 伏特 伏 वोल्ट voltios volts Volt volt 볼트",
    "mV": "ミリボルト 毫伏 मिलीवोल्ट milivoltios Millivolt millivolts 밀리볼트",
    "A": "アンペア 安培 एम्पियर amperios Ampere ampères ampere 암페어",
    "mA": "ミリアンペア 毫安 मिलीएम्पियर miliamperios Milliampere milliampères 밀리암페어",
    "°C": "℃ 摂氏 摄氏度 攝氏度 度 डिग्री grados Grad degrés gradi graus 도 degrees",
    "rpm": "回転毎分 回転 转每分钟 转/分 आरपीएम revoluciones Umdrehungen tours giri rotações 회전",
    "Hz": "ヘルツ 赫兹 赫茲 हर्ट्ज़ hercios Hertz hertz 헤르츠",
    "kHz": "キロヘルツ 千赫 किलोहर्ट्ज़ kilohercios Kilohertz kilohertz 킬로헤르츠",
    "%": "パーセント 百分之 प्रतिशत por ciento porcentaje Prozent pour cent per cento por cento 퍼센트 percent per cent",
    "m": "メートル 米 मीटर metros Meter mètres metri 미터 meters metres",
    "mm": "ミリメートル 毫米 मिलीमीटर milímetros Millimeter millimètres millimetri 밀리미터 millimeters",
    "kg": "キログラム 千克 公斤 किलोग्राम kilogramos Kilogramm kilogrammes chilogrammi quilogramas 킬로그램 kilograms",
    "bar": "バール 巴 बार bares",
    "kPa": "キロパスカル 千帕 किलोपास्कल kilopascales Kilopascal kilopascals 킬로파스칼",
    "Nm": "ニュートンメートル 牛米 牛·米 न्यूटन मीटर newton metros Newtonmeter newton-mètres 뉴턴미터",
}
# A time value already carries its unit; any spelled-out time unit after it
# duplicates or contradicts it ("200 ms秒", "200 ms Sekunden").
_TIME_WORDS = " ".join(UNIT_WORDS[key] for key in ("ms", "s", "us", "min", "h"))
for _key in ("ms", "s", "seconds", "second", "us", "µs", "μs", "min", "h"):
    UNIT_WORDS[_key] = _TIME_WORDS

COMPARISON_PHRASES = tuple(sorted({
    *"以上 以下 超過 超える 超えた 未満 より大きい より小さい を上回る を下回る".split(),
    *"大于 小于 大於 小於 超过 不低于 不高于 不少于 不多于 至少 至多 高于 低于".split(),
    *"이상 이하 초과 미만".split(),
    "से अधिक", "से कम", "से ज़्यादा", "से ज्यादा", "कम से कम", "अधिकतम", "न्यूनतम",
    "mayor que", "menor que", "más de", "menos de", "al menos", "como mínimo", "como máximo",
    "superior a", "inferior a",
    "größer als", "kleiner als", "mehr als", "weniger als", "mindestens", "höchstens",
    "supérieur à", "supérieure à", "inférieur à", "inférieure à", "plus de", "moins de",
    "au moins", "au plus",
    "maggiore di", "minore di", "più di", "meno di", "almeno", "al massimo",
    "maior que", "menor que", "mais de", "pelo menos", "no mínimo", "no máximo",
    "greater than", "less than", "more than", "fewer than", "at least", "at most",
    "above", "below", "exceeds", "exceeding",
}, key=len, reverse=True))
_COMPARISON = re.compile("|".join(re.escape(p) for p in COMPARISON_PHRASES), re.IGNORECASE)
_PHRASES = "|".join(re.escape(p) for p in COMPARISON_PHRASES)
# Directly adjacent only: "at least [S1]", "大于[S1]", "[S1]以上", "[S1] से अधिक".
_COMPARISON_BEFORE = re.compile(
    r"(?:(?<![^\W\d_])(?:" + "|".join(re.escape(p) for p in COMPARISON_PHRASES if p[0].isascii()) + r")"
    r"|(?:" + "|".join(re.escape(p) for p in COMPARISON_PHRASES if not p[0].isascii()) + r"))[\s\u3000]*$",
    re.IGNORECASE)
_COMPARISON_AFTER = re.compile(r"^[\s\u3000]*(?:" + _PHRASES + r")", re.IGNORECASE)


def _unit_of(value: str) -> str | None:
    value = value.strip()
    stripped = value.lstrip("<>=!≤≥ \t")
    if stripped.endswith("%"):
        return "%"
    match = NUMBER_UNIT.fullmatch(stripped)
    return match.group("unit") if match else None


def _is_comparison(value: str) -> bool:
    return bool(re.match(r"\s*(?:<=|>=|==|!=|<|>|=|≤|≥)", value))


HANGUL_PARTICLES = frozenset("로에의를을이가은는간동")


def _starts_with_word(text: str, words: list[str]) -> bool:
    text = text.lstrip(" \t　")
    for word in sorted(words, key=len, reverse=True):
        if text[:len(word)].casefold() == word.casefold():
            rest = text[len(word):len(word) + 1]
            # Han/kana unit words are complete on their own. Latin, Hangul and
            # Devanagari words need a boundary ("초" must not match "초과").
            if _script(word[-1]) in ("han", "kana") or not rest or not rest.isalpha():
                return True
            if _script(word[-1]) == "hangul" and (len(word) > 1 or rest in HANGUL_PARTICLES):
                # Korean particles attach directly ("킬로미터로"); one-syllable
                # units still must not match words such as 초과 or 도달.
                return True
    return False


def slot_neighbourhood(canonical: str, values: tuple[str, ...]) -> list[tuple[str, str, str]]:
    """(value, text before, text after) for each canonical slot, in order."""
    output = []
    matches = list(CANONICAL_PLACEHOLDER.finditer(canonical))
    for match in matches:
        index = int(match.group()[8:12]) - 1
        if not 0 <= index < len(values):
            continue
        before = CANONICAL_PLACEHOLDER.sub(" ", canonical[max(0, match.start() - 14):match.start()])
        after = CANONICAL_PLACEHOLDER.sub(" ", canonical[match.end():match.end() + 14])
        output.append((values[index], before, after))
    return output


def redundancy_problem(source_canonical: str, target_canonical: str,
                       values: tuple[str, ...]) -> str | None:
    """UNIT_DUPLICATED / COMPARISON_DUPLICATED for canonical (placeholder) text."""
    source_context = {value: (before, after) for value, before, after
                      in slot_neighbourhood(source_canonical, values)}
    for value, before, after in slot_neighbourhood(target_canonical, values):
        unit = _unit_of(value)
        if unit and unit in UNIT_WORDS and _starts_with_word(after, UNIT_WORDS[unit].split()):
            source_after = source_context.get(value, ("", ""))[1]
            if not _starts_with_word(source_after, UNIT_WORDS[unit].split()):
                return "UNIT_DUPLICATED"
        if _is_comparison(value):
            # Only a comparison word directly beside the value counts.
            src_before, src_after = source_context.get(value, ("", ""))
            added = _COMPARISON_BEFORE.search(before) or _COMPARISON_AFTER.search(after)
            if added and not _COMPARISON.search(src_before + " " + src_after):
                return "COMPARISON_DUPLICATED"
    return None


# ------------------------------------------------------------- modality

OBLIGATION = {
    "en": r"\b(?:shall|must|is required to|are required to|has to|have to|mandatory|prohibited)\b",
    "ja": r"てはならない|ではならない|てはいけない|しなければならない|なければならない|しなければならず|ねばならない|ものとする|こととする|必要がある|すること(?:。|$)|必須",
    "zh-Hans": r"不得|禁止|必须|应当|应该|应|须|需要|务必",
    "zh-Hant": r"不得|禁止|必須|應當|應該|應|須|需要|務必",
    "ko": r"해서는\s*안\s*된다|하여서는\s*안\s*된다|해서는\s*안\s*됩니다|[가-힣]야\s*(?:한다|합니다|하며|하고|함|하는)|필수",
    "hi": r"चाहिए|अनिवार्य|आवश्यक(?!ता)|होगा|होगी|होंगे|करेगा|करेगी|करेंगे|ना होगा|अवश्य",
    "es": r"\b(?:deberá|deberán|debe|deben|tiene que|tienen que|ha de|han de|es obligatorio|está obligado)\b",
    "de": r"\b(?:darf\s+nicht|dürfen\s+nicht|darf\s+kein\w*|dürfen\s+kein\w*|muss|müssen|soll|sollen|hat\b.{0,40}\bzu|haben\b.{0,40}\bzu|ist\b.{0,40}\bzu|sind\b.{0,40}\bzu|erforderlich|verpflichtet)\b",
    "fr": r"\b(?:doit|doivent|devra|devront|est tenu|sont tenus|il faut|obligatoire)\b",
    "it": r"\b(?:deve|devono|dovrà|dovranno|è obbligatori[oa]|è necessario)\b",
    "pt": r"\b(?:deve|devem|deverá|deverão|tem de|têm de|tem que|têm que|é obrigatório)\b",
}
_OBLIGATION = {code: re.compile(pattern, re.IGNORECASE) for code, pattern in OBLIGATION.items()}


def has_obligation(text: str, language: str) -> bool:
    pattern = _OBLIGATION.get(language)
    return bool(pattern and pattern.search(text))


def obligation_count(text: str, language: str) -> int:
    pattern = _OBLIGATION.get(language)
    return len(pattern.findall(text)) if pattern else 0


def modality_problem(source: str, target: str, source_language: str,
                     target_language: str) -> str | None:
    """Every source obligation needs obligation wording in the translation.

    Counted per occurrence, so "X shall ... Y shall ..." translated with only
    one obligation is caught. Extra target obligations are never flagged:
    some languages repeat the modal for readability.
    """
    if source_language not in _OBLIGATION or target_language not in _OBLIGATION:
        return None
    if source_language == "ja" and target_language == "en":
        source = re.sub(r"定めるものとする", "定める", source)
        if re.search(r"\b(?:permitted|allowed)\s+only\b|\bonly\s+(?:permitted|allowed)\b", target, re.IGNORECASE):
            source = re.sub(r"許可するものとする", "許可する", source)
    target_count, source_count = obligation_count(target, target_language), obligation_count(source, source_language)
    # English shares one modal across coordinated verbs ("shall enter X and
    # set Y"), so for English only a fully missing obligation is reliable.
    if target_language == "en" and source_count and target_count:
        return None
    if target_count < source_count:
        return "MODALITY_WEAKENED"
    return None


# Recommendation ("should") is a different requirement strength from both
# obligation ("shall") and permission ("may"). For Hindi only unambiguous
# words count, because चाहिए is used for both "should" and "must".
RECOMMENDATION = {
    "en": r"\b(?:should|is recommended|are recommended|it is recommended|preferably|is desirable)\b",
    "ja": r"望ましい|望ましく|推奨|好ましい|べきである|べきだ",
    "zh-Hans": r"宜|建议|推荐|最好",
    "zh-Hant": r"宜|建議|推薦|最好",
    "ko": r"바람직하다|바람직합니다|바람직함|권장|것이\s*좋다",
    "de": r"\b(?:sollte|sollten|empfohlen|empfiehlt|wünschenswert)\b",
    "fr": r"\b(?:devrait|devraient|recommandé|recommandée|recommande|il est conseillé|souhaitable)\b",
    "es": r"\b(?:debería|deberían|se recomienda|recomendable|conviene)\b",
    "it": r"\b(?:dovrebbe|dovrebbero|si raccomanda|raccomandato|consigliato|consigliabile)\b",
    "pt": r"\b(?:deveria|deveriam|recomenda-se|recomendável|é recomendado|recomendado)\b",
    # Only unambiguous words: चाहिए is used for both "should" and "must".
    "hi": r"वांछनीय|अनुशंसित|अनुशंसा|सिफारिश",
}
PERMISSION = {
    "en": r"\b(?:may|is permitted to|are permitted to|is allowed to|are allowed to)\b",
    "ja": r"てもよい|でもよい|てもよく|差し支えない|ことができる|可能である",
    "zh-Hans": r"可以|可|允许",
    "zh-Hant": r"可以|可|允許",
    "ko": r"해도\s*된다|할\s*수\s*있다|허용",
    "de": r"\b(?:darf|dürfen|kann|können|zulässig)\b",
    "fr": r"\b(?:peut|peuvent|pourra|pourront|est autorisé|autorisé)\b",
    "es": r"\b(?:puede|pueden|podrá|podrán|se permite|está permitido)\b",
    "it": r"\b(?:può|possono|potrà|potranno|è consentito|è permesso)\b",
    "pt": r"\b(?:pode|podem|poderá|poderão|é permitido)\b",
}
_RECOMMENDATION = {code: re.compile(pattern, re.IGNORECASE) for code, pattern in RECOMMENDATION.items()}
_PERMISSION = {code: re.compile(pattern, re.IGNORECASE) for code, pattern in PERMISSION.items()}
# Negated permission words are prohibitions ("darf nicht" = shall not), so they
# are removed before looking for a real permission.
PROHIBITION = {
    "en": r"\bmay\s+not\b|\bis not (?:permitted|allowed)\b",
    "ja": r"てはならない|ではならない|てはいけない|することができない",
    "zh-Hans": r"不可以|不可|不允许|不得",
    "zh-Hant": r"不可以|不可|不允許|不得",
    "ko": r"해서는\s*안\s*된다|할\s*수\s*없다",
    "de": r"\b(?:darf|dürfen|kann|können)\b(?:\s+\w+){0,6}?\s+(?:nicht|kein\w*)\b|\bnicht\s+zulässig\b",
    "fr": r"\bne\s+(?:peut|peuvent|pourra|pourront)\b|\bn'est pas autorisé\b",
    "es": r"\bno\s+(?:puede|pueden|podrá|podrán|se permite|está permitido)\b",
    "it": r"\bnon\s+(?:può|possono|potrà|potranno|è consentito|è permesso)\b",
    "pt": r"\bnão\s+(?:pode|podem|poderá|poderão|é permitido)\b",
}
_PROHIBITION = {code: re.compile(pattern, re.IGNORECASE) for code, pattern in PROHIBITION.items()}


def _without_prohibitions(text: str, language: str) -> str:
    pattern = _PROHIBITION.get(language)
    return pattern.sub(" ", text) if pattern else text


def strength_problem(source: str, target: str, source_language: str,
                     target_language: str) -> str | None:
    """A recommendation or permission must not become a different strength.

    "should" translated as "shall" (or 望ましい as しなければならない) turns
    an optional recommendation into a mandatory requirement. Only flagged when
    the source has the wording and the translation has none of it.
    """
    for table, code in ((_RECOMMENDATION, "RECOMMENDATION_CHANGED"), (_PERMISSION, "PERMISSION_CHANGED")):
        source_pattern, target_pattern = table.get(source_language), table.get(target_language)
        if table is _PERMISSION:
            source = _without_prohibitions(source, source_language)
            target = _without_prohibitions(target, target_language)
        if source_pattern and target_pattern and source_pattern.search(source) and not target_pattern.search(target):
            return code
        # A source whose only modal is a recommendation must not gain a "shall"
        # ("... 望ましい" applies to the whole sentence). Hindi words are ambiguous.
        if (table is _RECOMMENDATION and "hi" not in (source_language, target_language)
                and source_pattern and source_pattern.search(source)
                and source_language in _OBLIGATION and target_language in _OBLIGATION
                and not _OBLIGATION[source_language].search(source)
                and _OBLIGATION[target_language].search(target)):
            return code
    return None


# Inclusive (>=, <=) versus strict (>, <) comparison wording. 以上/以下 and
# 이상/이하 include the boundary; translating "more than 2 s" as "2 s以上"
# silently changes the requirement.
STRICT = {
    "en": r"\b(?:greater than|more than|higher than|longer than|shorter than|exceeds?|exceeding|above|less than|fewer than|lower than|below)\b",
    "ja": r"超え|超過|超|より大きい|より小さい|より長い|より短い|を上回|を下回|未満",
    "zh-Hans": r"(?<!不)(?:大于|小于|超过|低于|高于|长于|短于)",
    "zh-Hant": r"(?<!不)(?:大於|小於|超過|低於|高於|長於|短於)",
    "ko": r"초과|미만|보다 크|보다 작|보다 길|보다 짧",
    "hi": r"से अधिक(?! नहीं)|से ज़्यादा|से ज्यादा|(?<!कम )से कम(?! नहीं)|से ऊपर|से नीचे|के ऊपर|के नीचे|से लंबे|से लंबा",
    "de": r"\b(?:länger als|mehr als|größer als|höher als|kürzer als|weniger als|kleiner als|niedriger als|überschreit\w*|unterschreit\w*|oberhalb|unterhalb)\b",
    "fr": r"\b(?:plus de|plus que|supérieur[e]?s? à|inférieur[e]?s? à|moins de|dépasse\w*|en dessous de|au-dessus de|au-delà de)",
    "es": r"\b(?:más de|mayor(?:es)? que|menor(?:es)? que|inferior(?:es)? a|superior(?:es)? a|menos de|supera\w*|por debajo de|por encima de)",
    "it": r"\b(?:più di|maggiore di|minore di|inferiore a|superiore a|meno di|supera\w*|al di sotto d\w*|al di sopra d\w*|oltre)",
    "pt": r"\b(?:mais de|maior(?:es)? que|menor(?:es)? que|inferior(?:es)? a|superior(?:es)? a|menos de|excede\w*|ultrapass\w*|abaixo de|acima de)",
}
INCLUSIVE = {
    "en": r"\b(?:at least|at most|minimum|maximum|inclusive|both included|within|no later than|or more|or greater|or higher|or less|or lower|or fewer|not less than|not more than|no less than|no more than|minimum of|maximum of)\b",
    "ja": r"(?<=[\s0-9A-Za-z%℃°日回名倍個年月])以[上下]|少なくとも|最低|最大|から.{0,20}まで|以内|～|〜",
    "zh-Hans": r"以上|以下|不低于|不高于|不少于|不多于|至少|至多|不小于|不大于",
    "zh-Hant": r"以上|以下|不低於|不高於|不少於|不多於|至少|至多|不小於|不大於",
    "ko": r"이상|이하|최소|최대|이내",
    "hi": r"कम से कम|अधिकतम|न्यूनतम|से कम नहीं|से अधिक नहीं|सहित",
    "de": r"\b(?:mindestens|höchstens|einschließlich|oder mehr|oder weniger)\b",
    "fr": r"\b(?:au moins|au plus|au minimum|au maximum|inclus|incluse)\b",
    "es": r"\b(?:al menos|como mínimo|como máximo|ambos incluidos|inclusive|o más|o menos)\b",
    "it": r"\b(?:almeno|al massimo|al minimo|inclusi|incluso|o più|o meno)\b",
    "pt": r"\b(?:pelo menos|no mínimo|no máximo|inclusive|ou mais|ou menos)\b",
}
_STRICT = {code: re.compile(pattern, re.IGNORECASE) for code, pattern in STRICT.items()}
_INCLUSIVE = {code: re.compile(pattern, re.IGNORECASE) for code, pattern in INCLUSIVE.items()}


def _boundary_kind(text: str, language: str) -> str | None:
    strict = bool(_STRICT[language].search(text))
    inclusive = bool(_INCLUSIVE[language].search(text))
    if strict == inclusive:
        return None  # None of either, or both: nothing reliable to compare.
    return "strict" if strict else "inclusive"


# Range and time-limit words count as a boundary in a translation, but a source
# that has only these may be rendered without any comparison word
# ("within 50 ms" -> "50 msで", "0～100" -> "0 to 100").
_NOTHING = re.compile(r"(?!)")
_WEAK_BOUND = {"en": re.compile(r"\b(?:within|no later than|inclusive|both included)\b", re.IGNORECASE),
               "ja": re.compile(r"以内|～|〜|から.{0,20}まで")}


# A range marked as including its limits must stay marked in the translation.
_INCLUSIVE_RANGE = {
    "en": r"\b(?:inclusive|both included|including the limits)\b", "de": r"einschließlich|inklusive",
    "fr": r"\binclus(?:e|es)?\b", "es": r"incluidos|inclusive|incluido", "it": r"\binclus[io]\b|compresi",
    "pt": r"inclusive|incluídos", "zh-Hans": r"含|包括", "zh-Hant": r"含|包括",
    "ja": r"(?<=[\s0-9A-Za-z%℃°日回名倍個年月])以上[^、。]{0,12}以下|含む|含め|から.{0,20}まで", "ko": r"이상.{0,30}이하|포함", "hi": r"सहित|समेत|शामिल",
}
_INCLUSIVE_RANGE_RE = {code: re.compile(pattern, re.IGNORECASE) for code, pattern in _INCLUSIVE_RANGE.items()}


def boundary_problem(source: str, target: str, source_language: str,
                     target_language: str) -> str | None:
    source_range, target_range = _INCLUSIVE_RANGE_RE.get(source_language), _INCLUSIVE_RANGE_RE.get(target_language)
    if source_range and target_range and source_range.search(
            re.sub(r"から.{0,20}まで", " ", source) if source_language == "ja" else source) and not target_range.search(target) \
            and not (_INCLUSIVE.get(target_language) and re.search(r"at least|at most|or more|or less|mindestens|höchstens|au moins|au plus",
                                                                    target, re.IGNORECASE)):
        return "INCLUSIVE_LOST"
    if source_language not in _STRICT or target_language not in _STRICT:
        return None
    before = _boundary_kind(source, source_language)
    after = _boundary_kind(target, target_language)
    if before and after and before != after:
        return "COMPARISON_BOUNDARY"
    core = _boundary_kind(_WEAK_BOUND.get(source_language, _NOTHING).sub(" ", source), source_language)
    if core and not _STRICT[target_language].search(target) and not _INCLUSIVE[target_language].search(target):
        # "länger als 200 ms" translated as "for 200 ms": the comparison is gone.
        return "COMPARISON_MISSING"
    return None


WARNING_TEXT = {
    "COPIED_SOURCE": "The translation is identical to the source text.",
    "WRONG_SCRIPT": "The translation is not written in the target language's script.",
    "WRONG_LANGUAGE": "The translation appears to be in the source language, not the target language.",
    "UNIT_DUPLICATED": "A unit word is repeated after a value that already includes its unit (for example '200 ms 秒').",
    "COMPARISON_DUPLICATED": "A comparison word is repeated beside a value that already includes its operator (for example '≥ 50 km/h 以上').",
    "MODALITY_WEAKENED": "The source states an obligation (shall/must) more often than the translation does; a mandatory statement may have been weakened.",
    "RECOMMENDATION_CHANGED": "The source is a recommendation (should / 望ましい), but the translation does not say so; it may have become a mandatory requirement.",
    "PERMISSION_CHANGED": "The source is a permission (may / てもよい), but the translation does not say so.",
    "INCLUSIVE_LOST": "The source says the range includes its limits (inclusive), but the translation does not.",
    "COMPARISON_MISSING": "The source compares a value (more than / at least ...), but the translation has no comparison word.",
    "PHRASE_WRONG": "A phrase was mistranslated into a different meaning (for example Spanish 'si bien' = although, for 'either').",
    "BROKEN_GRAMMAR": "The sentence has a broken construction (for example 無効にするしなければならない, or German '90° größer ist' without 'als').",
    "WHILE_BECAME_UNTIL": "The source says 'while / as long as', but the translation says 'until', which can invert the requirement.",
    "COMPARISON_BOUNDARY": "Comparison boundary changed: 'more than / less than' (strict) and 'at least / at most' (inclusive, 以上/以下/이상/이하) are not interchangeable.",
}


def review_warnings(source: str, target: str, source_language: str,
                    target_language: str) -> list[str]:
    """Human-readable review warnings for plain (restored) source/target text."""
    if not source.strip() or not target.strip():
        return []
    codes: list[str] = []
    problem = language_problem(protected_prose(source), protected_prose(target),
                               source_language, target_language)
    if problem:
        codes.append(problem)
    try:
        protector = EngineeringTokenProtector()
        src = protector.protect(source)
        values = tuple(span.original_text for span in src.protected_spans)
        tgt = protector.protect(target, values or None)
        # Map target spans back onto the source slot numbering by value.
        lookup: dict[str, int] = {}
        for span in src.protected_spans:
            lookup.setdefault(span.original_text, int(span.placeholder[8:12]))
        canonical = tgt.original_text
        parts, cursor = [], 0
        for span in tgt.protected_spans:
            if span.original_text in lookup:
                parts.extend((canonical[cursor:span.start_position],
                              f"__IAST_P{lookup[span.original_text]:04d}__"))
                cursor = span.end_position
        parts.append(canonical[cursor:])
        redundancy = redundancy_problem(src.protected_text, "".join(parts), values)
        if redundancy:
            codes.append(redundancy)
    except ProtectionError:
        pass
    for check in (modality_problem, strength_problem, boundary_problem, timing_problem, grammar_problem, phrase_problem):
        found = check(protected_prose(source), protected_prose(target), source_language, target_language)
        if found:
            codes.append(found)
    return [WARNING_TEXT[code] for code in codes]


# Proactive hints: CJK/Korean boundary words attached to a value are a common
# source of strict/inclusive mix-ups, so each one is spelled out up front.
_HINT_VALUE = r"([0-9][0-9.,]*\s*[^\s0-9、。，,()（）]{0,6}?)"
_BOUNDARY_HINTS = {
    "ja": ((_HINT_VALUE + r"以上", "'{0}以上' means '{0} or more' / 'at least {0}' (inclusive), never 'more than {0}'"),
           (_HINT_VALUE + r"以下", "'{0}以下' means '{0} or less' / 'at most {0}' (inclusive), never 'less than {0}'"),
           (_HINT_VALUE + r"未満", "'{0}未満' means 'less than {0}' (strict)"),
           (_HINT_VALUE + r"を?超", "'{0}を超' means 'more than / exceeds {0}' (strict)")),
    "ko": ((_HINT_VALUE + r"\s*이상", "'{0} 이상' means 'at least {0}' (inclusive), never 'more than {0}'"),
           (_HINT_VALUE + r"\s*이하", "'{0} 이하' means 'at most {0}' (inclusive), never 'less than {0}'"),
           (_HINT_VALUE + r"\s*미만", "'{0} 미만' means 'less than {0}' (strict)"),
           (_HINT_VALUE + r"\s*초과", "'{0} 초과' means 'more than {0}' (strict)")),
    "zh-Hans": ((r"(?:至少|不少于|不低于)\s*为?\s*" + _HINT_VALUE, "'at least {0}' (inclusive)"),
                (r"(?:超过|大于|高于)\s*" + _HINT_VALUE, "'more than {0}' (strict)")),
    "zh-Hant": ((r"(?:至少|不少於|不低於)\s*為?\s*" + _HINT_VALUE, "'at least {0}' (inclusive)"),
                (r"(?:超過|大於|高於)\s*" + _HINT_VALUE, "'more than {0}' (strict)")),
}


def boundary_hints(source: str, source_language: str) -> tuple[str, ...]:
    hints = []
    for pattern, text in _BOUNDARY_HINTS.get(source_language, ()):
        for match in re.finditer(pattern, source):
            hint = "Comparison boundary: " + text.format(match.group(1).strip())
            if hint not in hints:
                hints.append(hint)
    return tuple(hints[:4])


# "solange / tant que / finché / mientras / enquanto / 間は" mean "while, as long
# as"; "until" inverts a prohibition ("shall not be released until ..." is the
# opposite of "shall not be released while ...").
WHILE = {
    "de": r"\bsolange\b", "fr": r"\btant que\b", "it": r"\bfinché\b(?!\s+non\b)",
    "es": r"\bmientras\b", "pt": r"\benquanto\b", "ja": r"間は|間、", "ko": r"동안에?는",
    "zh-Hans": r"期间|时，", "zh-Hant": r"期間|時，", "hi": r"जब तक",
}
_WHILE = {code: re.compile(pattern, re.IGNORECASE) for code, pattern in WHILE.items()}
_UNTIL = re.compile(r"\buntil\b|\btill\b", re.IGNORECASE)
_UNTIL_SOURCE = {"de": r"\bbis\b", "fr": r"jusqu", "it": r"finché\s+non|fino a quando non", "es": r"\bhasta\b",
                 "pt": r"\baté\b", "ja": r"まで", "ko": r"까지", "zh-Hans": r"直到|直至", "zh-Hant": r"直到|直至",
                 "hi": r"तक नहीं"}


def timing_problem(source: str, target: str, source_language: str, target_language: str) -> str | None:
    pattern = _WHILE.get(source_language)
    if target_language != "en" or pattern is None or not pattern.search(source):
        return None
    if _UNTIL.search(target) and not re.search(_UNTIL_SOURCE.get(source_language, r"(?!)"), source, re.IGNORECASE):
        return "WHILE_BECAME_UNTIL"
    return None


_WHILE_HINT = {"de": "solange", "fr": "tant que", "it": "finché", "es": "mientras", "pt": "enquanto", "ja": "間は"}


def while_hints(source: str, source_language: str) -> tuple[str, ...]:
    pattern = _WHILE.get(source_language)
    word = _WHILE_HINT.get(source_language)
    if pattern and word and pattern.search(source):
        return (f"Timing: '{word}' means 'while' / 'as long as' (the condition holds during the action), never 'until'.",)
    return ()


# Broken modal endings, e.g. 無効にするしなければならない (a dictionary-form verb
# followed by しなければならない), which a reader sees as an obvious error.
_GRAMMAR = {"ja": re.compile(r"(?:する|しる|える|いる|させる|れる)(?:しなければ|しなくては)ならない"),
            # "der Lenkwinkel 90° größer ist" / "8 V unterhalb liegt": comparison without "als"/"von".
            "de": re.compile(r"(?<!\bals )\b(?:größer|kleiner|höher|niedriger|länger|kürzer)\s+(?:ist|sind|liegt|liegen)\b"
                             r"|\b(?:unterhalb|oberhalb)\s+(?:ist|sind|liegt|liegen)\b"),
            "ko": re.compile(r"(?:한다|하다)해야\s*한다")}


def grammar_problem(source: str, target: str, source_language: str, target_language: str) -> str | None:
    pattern = _GRAMMAR.get(target_language)
    return "BROKEN_GRAMMAR" if pattern and pattern.search(target) else None


# English phrases the local models translate badly, with the exact wording to
# use per target. Each applies only when the phrase is in the source.
_ENGLISH_PHRASES = (
    (r"\bshould\b", "'should' is a recommendation", {
        "ja": "〜することが望ましい", "zh-Hans": "宜", "zh-Hant": "宜", "ko": "〜하는 것이 바람직하다", "de": "sollte",
        "fr": "devrait", "es": "debería", "it": "dovrebbe", "pt": "deveria", "hi": "〜करना वांछनीय है"}),
    (r"\b(?:greater|more|longer|higher) than\b|\bexceeds?\b", "'more than / greater than X' is strict", {
        "ja": "Xを超える", "zh-Hans": "超过X / 大于X", "zh-Hant": "超過X / 大於X", "ko": "X를 초과", "de": "größer als X / mehr als X",
        "fr": "supérieur à X / plus de X", "es": "mayor que X / más de X", "it": "maggiore di X / più di X",
        "pt": "maior que X / mais de X", "hi": "X से अधिक"}),
    (r"\b(?:below|less than|lower than)\b", "'below / less than X' is strict", {
        "ja": "X未満", "zh-Hans": "低于X / 小于X", "zh-Hant": "低於X / 小於X", "ko": "X 미만", "de": "unter X / kleiner als X",
        "fr": "inférieur à X", "es": "inferior a X", "it": "inferiore a X", "pt": "inferior a X", "hi": "X से कम"}),
    (r"\beither\b.+\bor\b", "'either A or B' is a plain OR", {
        "ja": "AまたはBのいずれか", "zh-Hans": "A或B中任一", "zh-Hant": "A或B中任一", "ko": "A 또는 B 중 하나",
        "de": "entweder A oder B", "fr": "soit A, soit B", "es": "Si se cumple A o B", "it": "A oppure B", "pt": "A ou B",
        "hi": "A या B में से कोई भी"}),
    (r"\bwithout interruption\b|\buninterrupted|\bcontinuously\b", "'without interruption' means", {
        "ja": "途切れることなく継続した場合", "zh-Hans": "不间断地持续", "zh-Hant": "不間斷地持續", "ko": "중단 없이 지속", "de": "ohne Unterbrechung",
        "fr": "sans interruption", "es": "sin interrupción", "it": "senza interruzione", "pt": "sem interrupção",
        "hi": "बिना रुकावट लगातार"}),
    (r"\bsimultaneously\b", "'simultaneously' means", {
        "ja": "同時に", "zh-Hans": "同时", "zh-Hant": "同時", "ko": "동시에", "de": "gleichzeitig", "fr": "simultanément",
        "es": "simultáneamente", "it": "contemporaneamente", "pt": "simultaneamente", "hi": "एक साथ"}),
)


def english_phrase_hints(source: str, source_language: str, target_language: str) -> tuple[str, ...]:
    if source_language != "en":
        return ()
    return tuple(f"{meaning}: {words[target_language]}" for pattern, meaning, words in _ENGLISH_PHRASES
                 if target_language in words and re.search(pattern, source, re.IGNORECASE))


# Phrases that are always wrong for the given English wording.
_WRONG_PHRASE = {
    "es": (re.compile(r"\beither\b", re.IGNORECASE), re.compile(r"\bsi bien\b", re.IGNORECASE)),
    "ja": (re.compile(r"without interruption", re.IGNORECASE), re.compile(r"続かずに|継続せずに|(?:未満|超え|超過)[^、。]{0,4}となることなく")),
    "de": (re.compile(r"\b(?:below|less than)\b", re.IGNORECASE), re.compile(r"\bunterlieg(?:t|en)\b")),
}


def phrase_problem(source: str, target: str, source_language: str, target_language: str) -> str | None:
    """Known mistranslations from English, plus key qualifiers that vanished."""
    if source_language != "en":
        return None
    wrong = _WRONG_PHRASE.get(target_language)
    if wrong and wrong[0].search(source) and wrong[1].search(target):
        return "PHRASE_WRONG"
    if target_language in _STRICT:
        # Two or more strict limits in English need at least two in the target.
        count = len(_STRICT["en"].findall(source))
        found = len(_STRICT[target_language].findall(target))
        if target_language == "de":
            found += len(re.findall(r"\b(?:unter|über)\b", target))
        if target_language == "ja":
            found += target.count("より")
        if count >= 2 and found < count and target_language in ("de", "ja"):
            return "COMPARISON_MISSING"
    return None


def japanese_modal_hints(source: str, source_language: str, target_language: str) -> tuple[str, ...]:
    if source_language != "ja" or target_language != "en":
        return ()
    hints = []
    if re.search(r"すること[。）]?\s*$", source.strip()):
        hints.append("The ending '〜すること' is a mandatory requirement: write a full sentence with 'shall'. If no "
                     "subject is stated, use the passive, e.g. 発火を防止すること = 'Ignition shall be prevented.' "
                     "Never write 'To prevent', 'Prevent' or 'Prevention of'.")
    if "望ましい" in source and not _OBLIGATION["ja"].search(source):
        hints.append("'〜することが望ましい' covers the whole sentence: use 'should' for every action and never 'shall'.")
    hints += [f"'{word}' means '{meaning}'" for word, meaning in _JAPANESE_WORDING.items() if word in source]
    # One-word table labels have no context, so only a whole label matches.
    if source.strip() in _JAPANESE_LABELS:
        hints.append(f"This is a table or section label meaning '{_JAPANESE_LABELS[source.strip()]}'")
    return tuple(hints)


_JAPANESE_WORDING = {"本書": "this document", "対応サービス": "supported services", "要求内容": "requirement description",
                     "実車試験": "vehicle test", "横滑り": "vehicle sideslip", "指摘事項": "review findings",
                     "ヒーターによる昇温中": "while being heated by the heater"}
_JAPANESE_LABELS = {"拡張": "Extended", "範囲": "Range", "対象": "Subject", "参加者": "Participants", "判定": "Decision"}
