"""Enforced automotive terminology.

The glossary maps an English term to its approved translation in each
language. Before translation the matching entries are given to the model as
required terminology; after translation every required term is checked and a
missing term is retried once, then reported to the reviewer.

The built-in seed glossary ships with the code. Terms added or changed in the
app are kept in ``data/glossary/user_glossary.json`` (never committed, since
project terminology can be confidential) and override the seed entries.
"""
from dataclasses import dataclass
import json
from pathlib import Path
import re
from threading import Lock
import unicodedata

from app.domain.enums import Language

BUILTIN = Path(__file__).with_name("automotive_glossary.json")
LANGUAGES = tuple(language.value for language in Language)
# Scripts without spaces between words: match as plain substrings.
UNSPACED = frozenset(("ja", "zh-Hans", "zh-Hant"))
# Languages whose nouns/adjectives inflect: allow short endings on each word.
INFLECTED = frozenset(("de", "fr", "es", "it", "pt"))


@dataclass(frozen=True)
class RequiredTerm:
    source: str
    target: str


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    text = text.replace("’", "'").replace("‐", "-").replace("‑", "-")
    return re.sub(r"\s+", " ", text).strip()


def _word_pattern(term: str, language: str, *, source: bool) -> re.Pattern:
    words = [re.escape(word) for word in normalize(term).split(" ")]
    if language in UNSPACED:
        return re.compile("".join(words))
    if language == "en":
        # Simple English plurals: "brake pedals", "switches".
        tail = r"(?:s|es)?"
    elif language in INFLECTED:
        # German case endings and Romance plurals: "Rückfallmodus" -> "Rückfallmodi"
        # is not covered, but "Bremspedals", "Bremspedalschalters", "freins" are.
        tail = r"\w{0,3}"
    else:
        tail = r"\w{0,2}" if language == "ko" else ""
    joined = r"[\s-]+".join(words) + tail
    if language == "de" and source:
        # German compounds: a term may also end a longer compound word.
        return re.compile(r"(?<![\w])\w*" + joined + r"(?!\w)" if len(words) == 1 else r"(?<!\w)" + joined + r"(?!\w)")
    return re.compile(r"(?<!\w)" + joined + r"(?!\w)")


def _stem_present(term: str, text: str, language: str) -> bool:
    """Lenient check for inflected languages: every word's stem appears in order."""
    position = 0
    for word in normalize(term).split(" "):
        stem = word if len(word) <= 5 else word[:max(5, len(word) - 2)]
        found = text.find(stem, position)
        if found < 0:
            return False
        position = found + len(stem)
    return True


def term_present(term: str, text: str, language: str) -> bool:
    normalized = normalize(text)
    if _word_pattern(term, language, source=False).search(normalized):
        return True
    return language in INFLECTED and _stem_present(term, normalized, language)


class Glossary:
    def __init__(self, user_path: Path, builtin_path: Path = BUILTIN) -> None:
        self.user_path = user_path
        self.builtin_path = builtin_path
        self._lock = Lock()

    def _read(self, path: Path) -> list[dict]:
        if not path.is_file():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        return [entry for entry in data.get("terms", []) if isinstance(entry, dict) and entry.get("en")]

    def entries(self) -> list[dict]:
        """Seed entries merged with local edits (local edits win per English term)."""
        with self._lock:
            merged: dict[str, dict] = {}
            for origin, path in (("seed", self.builtin_path), ("local", self.user_path)):
                for entry in self._read(path):
                    key = normalize(entry["en"])
                    clean = {lang: str(entry[lang]).strip() for lang in LANGUAGES
                             if isinstance(entry.get(lang), str) and entry[lang].strip()}
                    if origin == "local" and entry.get("deleted"):
                        merged.pop(key, None)
                        continue
                    merged[key] = {**merged.get(key, {}), **clean, "origin": origin}
            return sorted(merged.values(), key=lambda e: e["en"].casefold())

    def save_entry(self, entry: dict) -> dict:
        english = str(entry.get("en", "")).strip()
        if not english or len(english) > 200:
            raise ValueError("Enter the English term (up to 200 characters).")
        clean = {"en": english}
        for lang in LANGUAGES:
            value = entry.get(lang)
            if isinstance(value, str) and value.strip():
                if len(value) > 200:
                    raise ValueError("Each translation can be at most 200 characters.")
                clean[lang] = value.strip()
        with self._lock:
            local = self._read(self.user_path)
            local = [e for e in local if normalize(e["en"]) != normalize(english)]
            local.append(clean)
            self._write(local)
        return clean

    def delete_entry(self, english: str) -> None:
        with self._lock:
            local = [e for e in self._read(self.user_path) if normalize(e["en"]) != normalize(english)]
            local.append({"en": english, "deleted": True})
            self._write(local)

    def _write(self, entries: list[dict]) -> None:
        self.user_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.user_path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"terms": entries}, ensure_ascii=False, indent=1), encoding="utf-8")
        temporary.replace(self.user_path)

    def required_terms(self, source_text: str, source_language: str, target_language: str) -> list[RequiredTerm]:
        """Glossary entries whose source-language term occurs in the source text.

        Longer terms win over the terms they contain ("brake pedal switch"
        over "brake pedal"), so a requirement never gets two rules for one phrase.
        """
        normalized = normalize(source_text)
        candidates = []
        for entry in self.entries():
            source, target = entry.get(source_language), entry.get(target_language)
            if not source or not target:
                continue
            for match in _word_pattern(source, source_language, source=True).finditer(normalized):
                candidates.append((match.start(), match.end(), source, target))
        candidates.sort(key=lambda item: (-(item[1] - item[0]), item[0]))
        taken: list[tuple[int, int]] = []
        chosen: dict[str, RequiredTerm] = {}
        for start, end, source, target in candidates:
            if any(start < other_end and other_start < end for other_start, other_end in taken):
                continue
            taken.append((start, end))
            chosen.setdefault(normalize(source), RequiredTerm(source, target))
        return list(chosen.values())

    @staticmethod
    def missing_terms(terms: list[RequiredTerm], translation: str, target_language: str) -> list[RequiredTerm]:
        return [term for term in terms if not term_present(term.target, translation, target_language)]


def terminology_instruction(terms: list[RequiredTerm]) -> str:
    if not terms:
        return ""
    lines = "\n".join(f'- "{term.source}" → "{term.target}"' for term in terms)
    return ("Required terminology (approved project glossary; use exactly these target terms, "
            "inflected only where grammar requires):\n" + lines)
