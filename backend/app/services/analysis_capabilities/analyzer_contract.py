from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


_SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


class AnalyzerContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    analyzer_id: str = Field(min_length=1)
    domain: str = Field(min_length=1)
    data_types: tuple[str, ...] = ()
    required_fields: tuple[str, ...] = ()
    optional_fields: tuple[str, ...] = ()
    minimum_records: int = Field(default=1, ge=0)
    supported_formats: tuple[str, ...] = ()
    required_units: tuple[str, ...] = ()
    temporal_requirements: dict[str, Any] = Field(default_factory=dict)
    dependencies: tuple[str, ...] = ()
    output_schema: dict[str, Any]
    version: str
    enabled: bool = True

    @model_validator(mode="after")
    def validate_version_and_fields(self) -> "AnalyzerContract":
        if not _SEMVER.fullmatch(self.version):
            raise ValueError("Analyzer version must follow Semantic Versioning.")
        if set(self.required_fields) & set(self.optional_fields):
            raise ValueError("Required and optional fields must not overlap.")
        return self
