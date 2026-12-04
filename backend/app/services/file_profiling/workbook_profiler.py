from __future__ import annotations

from typing import Any

from app.services.file_profiling import profile_file


def profile_workbook(filename: str, content: bytes) -> dict[str, Any]:
    if not filename.casefold().endswith(".xlsx"):
        raise ValueError("Workbook profiling requires an .xlsx file.")
    return profile_file(filename, content)
