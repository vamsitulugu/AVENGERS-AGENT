"""Shared locations and the home-folder path guard (same rule as avengers_core.safe_path)."""
import os
from pathlib import Path


def home() -> Path:
    return Path(os.environ.get("AVENGERS_HOME") or Path.home()).resolve()


def data_dir() -> Path:
    d = Path(os.environ.get("AVENGERS_DATA") or (home() / "avengers_data")).resolve()
    d.mkdir(parents=True, exist_ok=True)
    return d


def safe_path(path_str: str) -> Path:
    """Resolve a path and make sure it is inside the user's home folder."""
    h = home()
    raw = os.path.expandvars(str(path_str or "~"))
    if raw == "~" or raw.startswith(("~/", "~\\")):
        raw = str(h / raw[2:]) if len(raw) > 2 else str(h)   # "~" always means the (configurable) home folder
    p = Path(raw)
    if not p.is_absolute():
        p = h / p
    p = p.resolve()
    if p != h and h not in p.parents:
        raise PermissionError(f"Path is outside your user folder: {p}")
    return p
