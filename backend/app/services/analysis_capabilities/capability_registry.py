from __future__ import annotations

from typing import Any

from app.services.analysis_capabilities.analyzer_contract import AnalyzerContract
from app.services.analysis_capabilities.analyzer_validator import validate_contract


class CapabilityRegistry:
    def __init__(self) -> None:
        self._contracts: dict[str, AnalyzerContract] = {}

    def register(self, contract: AnalyzerContract) -> None:
        validate_contract(contract)
        if contract.analyzer_id in self._contracts:
            raise ValueError(f"Duplicate analyzer ID: {contract.analyzer_id}")
        self._contracts[contract.analyzer_id] = contract

    def get(self, analyzer_id: str) -> AnalyzerContract:
        try:
            return self._contracts[analyzer_id]
        except KeyError as error:
            raise KeyError(f"Unknown analyzer ID: {analyzer_id}") from error

    def list_contracts(self) -> list[AnalyzerContract]:
        return [self._contracts[key] for key in sorted(self._contracts)]

    def as_dicts(self) -> list[dict[str, Any]]:
        return [contract.model_dump(mode="json") for contract in self.list_contracts()]
