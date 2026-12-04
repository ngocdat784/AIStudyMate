from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4


@dataclass(frozen=True)
class ExecutionContext:
    execution_id: str
    correlation_id: str
    idempotency_key: str
    source_fingerprint: str
    started_at: str

    @classmethod
    def create(
        cls,
        *,
        source_fingerprint: str,
        plan_version: str,
        analyzer_ids: list[str],
    ) -> "ExecutionContext":
        canonical = json.dumps(
            {
                "source_fingerprint": source_fingerprint,
                "plan_version": plan_version,
                "analyzer_ids": sorted(analyzer_ids),
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return cls(
            execution_id=str(uuid4()),
            correlation_id=str(uuid4()),
            idempotency_key=hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
            source_fingerprint=source_fingerprint,
            started_at=datetime.now(timezone.utc).isoformat(),
        )
