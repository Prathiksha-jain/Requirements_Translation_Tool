"""Per-request terminology and translation-memory guidance for the model.

The guidance travels in a context variable, so concurrent requests (text
translation and a PDF job) never see each other's glossary terms.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from app.memory.store import memory_instruction
from app.terminology.glossary import RequiredTerm, terminology_instruction


@dataclass(frozen=True)
class Guidance:
    terms: tuple[RequiredTerm, ...] = ()
    memory: tuple[dict, ...] = ()
    # Problems a meaning check found in an earlier translation of this text.
    feedback: tuple[str, ...] = ()
    # Exact readings of tricky source phrases (e.g. Japanese 以上 = at least).
    hints: tuple[str, ...] = ()

    def instruction(self) -> str:
        parts = [terminology_instruction(list(self.terms)), memory_instruction(list(self.memory))]
        if self.hints:
            parts.append("Read these source phrases exactly:\n" + "\n".join(f"- {hint}" for hint in self.hints))
        if self.feedback:
            parts.append("An earlier translation of this requirement changed its meaning. Avoid these problems:\n"
                         + "\n".join(f"- {issue}" for issue in self.feedback))
        return "\n".join(part for part in parts if part)


_CURRENT: ContextVar[Guidance] = ContextVar("translation_guidance", default=Guidance())


def current_guidance() -> Guidance:
    return _CURRENT.get()


@contextmanager
def use_guidance(guidance: Guidance):
    token = _CURRENT.set(guidance)
    try:
        yield guidance
    finally:
        _CURRENT.reset(token)
