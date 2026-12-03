"""Cloud-neutral queue boundary. The outbox remains the durable source of truth."""
from dataclasses import dataclass, field
from typing import Protocol


class JobQueue(Protocol):
    def enqueue(self, event_id: str, delay_seconds: int = 0) -> None: ...


@dataclass
class FakeJobQueue:
    jobs: list[tuple[str, int]] = field(default_factory=list)

    def enqueue(self, event_id: str, delay_seconds: int = 0) -> None:
        self.jobs.append((event_id, delay_seconds))
