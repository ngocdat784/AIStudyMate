from __future__ import annotations

from pathlib import Path
from typing import Any


def build_file_metadata(filename: str, content: bytes) -> dict[str, Any]:
    extension = Path(filename).suffix.casefold()
    return {
        "filename": Path(filename).name,
        "file_format": extension.removeprefix(".") or "unknown",
        "file_size": len(content),
    }
