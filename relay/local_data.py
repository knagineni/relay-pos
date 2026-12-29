"""Keep local simulator databases together while preserving existing installations."""

from pathlib import Path


def database_path(filename: str) -> Path:
    target = Path(".relay/data") / filename
    legacy = Path(filename)
    if legacy.is_file() and not target.exists():
        return legacy
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    return target
