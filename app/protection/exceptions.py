"""Local protection failures; independent of HTTP and translation engines."""
from app.protection.models import PlaceholderIntegrityReport


class ProtectionError(ValueError):
    """Input or mapping cannot safely be protected/restored."""


class PlaceholderIntegrityError(ProtectionError):
    def __init__(self, report: PlaceholderIntegrityReport) -> None:
        self.report = report
        super().__init__("Engineering placeholder integrity check failed.")
