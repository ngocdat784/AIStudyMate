from __future__ import annotations

from typing import Any

from jsonschema.exceptions import SchemaError
from jsonschema.validators import validator_for


def validate_output_contract(schema: dict[str, Any]) -> None:
    if not isinstance(schema, dict) or schema.get("type") != "object":
        raise ValueError("Analyzer output_schema must be a JSON Schema object.")
    if not isinstance(schema.get("$id"), str) or not schema["$id"]:
        raise ValueError("Analyzer output_schema must define a non-empty $id.")
    validator = validator_for(schema)
    try:
        validator.check_schema(schema)
    except SchemaError as error:
        raise ValueError(
            f"Analyzer output_schema is invalid: {error.message}"
        ) from error
