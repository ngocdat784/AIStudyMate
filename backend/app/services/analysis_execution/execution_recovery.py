from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable

from app.services.analysis_execution.execution_context import ExecutionContext


class TransientExecutionError(RuntimeError):
    pass


class ExecutionAttemptError(RuntimeError):
    def __init__(self, cause: Exception, attempts: int) -> None:
        super().__init__(str(cause))
        self.cause = cause
        self.attempts = attempts


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 2
    base_delay_seconds: float = 0.05

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least one.")
        if self.base_delay_seconds < 0:
            raise ValueError("base_delay_seconds cannot be negative.")


def run_with_recovery(
    runner: Callable[[ExecutionContext], Any],
    context: ExecutionContext,
    policy: RetryPolicy,
) -> tuple[Any, int]:
    attempt = 0
    while True:
        attempt += 1
        try:
            return runner(context), attempt
        except Exception as error:
            if (
                isinstance(error, TransientExecutionError)
                and attempt < policy.max_attempts
            ):
                time.sleep(policy.base_delay_seconds * (2 ** (attempt - 1)))
                continue
            raise ExecutionAttemptError(error, attempt) from error
