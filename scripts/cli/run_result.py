"""Carry one simulation's status across the worker boundary."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RunResult:
    """Report lap health, timing and newly created process-cached resources."""

    request_id: str
    process_status: int
    provider: str | None
    lap_status_counts: dict[str, int] | None
    prewarm_succeeded: bool | None
    worker_healthy: bool | None
    t0_ns: int
    t1_ns: int | None
    t2_ns: int | None
    worker_pid: int | None
    used_fallback: bool
    radio_corpus_counts: tuple[int, int] | None = None
    error_type: str | None = None
    resource_construction_counts: dict[str, int] = field(default_factory=dict)
    resource_construction_after_t1: dict[str, int] = field(default_factory=dict)
    fallback_started: bool = False
    lap_trace: tuple[dict[str, object], ...] = ()

    @property
    def resource_construction_before_t1(self) -> dict[str, int]:
        """Report cache identity changes up to T1, excluding later changes."""
        return {
            name: count - self.resource_construction_after_t1.get(name, 0)
            for name, count in self.resource_construction_counts.items()
        }
