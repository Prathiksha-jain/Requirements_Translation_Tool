"""Domain failures independent of HTTP and specific translation engines."""


class UnsupportedLanguagePairError(ValueError):
    """The requested direction is outside the explicit V1 language rules."""


class InvalidTranslationUnitError(ValueError):
    """The application service received an invalid translation unit."""


class TranslationEngineError(RuntimeError):
    """A local engine failed or returned a result that violates its contract."""


class ModelNotInstalledError(TranslationEngineError):
    """Explicitly selected local model has not been prepared."""


class ModelIntegrityError(TranslationEngineError):
    """Local model provenance or artifact verification failed."""


class EngineCapabilityError(TranslationEngineError):
    """Application direction is not supported by this selected engine."""


class InputTooLongError(TranslationEngineError):
    """Atomic semantic unit exceeds the engine's safe token limit."""


class EngineOutputError(TranslationEngineError):
    """Rejected output retained only for local benchmark evidence, never a final translation."""
    def __init__(self, reason: str, raw_output: str) -> None:
        if reason not in {"OUTPUT_LIMIT", "OUTPUT_CONTRACT"}:
            raise ValueError("Unknown output failure category.")
        self.reason = reason
        self.raw_output = raw_output
        super().__init__("Local engine output rejected: " + reason)
