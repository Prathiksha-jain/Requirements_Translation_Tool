"""Non-identifying local runtime metadata; Git never contacts remotes."""
import platform
import re
import subprocess
from pathlib import Path


def git_metadata(project_root: Path) -> tuple[str | None, bool | None]:
    try:
        base = ["git", "-c", "core.fsmonitor=false", "-C", str(project_root)]
        commit = subprocess.run(
            [*base, "rev-parse", "--verify", "HEAD"],
            capture_output=True, text=True, timeout=3, check=True,
        ).stdout.strip()
        if not re.fullmatch(r"[0-9a-f]{40,64}", commit):
            return None, None
        status = subprocess.run(
            [*base, "status", "--porcelain", "--untracked-files=normal"],
            capture_output=True, text=True, timeout=3, check=True,
        ).stdout
        return commit, bool(status.strip())
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None, None


def runtime_metadata() -> dict[str, str]:
    return {
        "python_version": platform.python_version(),
        "operating_system": platform.system() or "unknown",
        "machine_architecture": platform.machine() or "unknown",
    }
