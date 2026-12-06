"""Recover pending rows even when a commit's queue notification was lost."""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import Engine

from services.worker.erp.base import ErpAdapter
from services.worker.outbox.dispatcher import deliver, pending_events
from services.worker.outbox.invoices import reconcile as reconcile_invoices
from services.worker.outbox.procurement import reconcile
from services.worker.platform.jobs import JobQueue

log = logging.getLogger(__name__)
RECONCILE_SECONDS = 60


class Poller:
    def __init__(self, engine: Engine, erp: ErpAdapter, queue: JobQueue | None = None):
        self.engine, self.erp, self.queue = engine, erp, queue
        self.stop_event = threading.Event()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="outbox")
        self.next_try: dict[str, float] = {}
        self.next_reconcile = 0.0

    def start(self) -> None:
        self.future = self.executor.submit(self.run)

    def run_once(self) -> None:
        with self.engine.connect() as conn:
            events = pending_events(conn)
        for event_id in events:
            if self.stop_event.is_set():
                break
            if self.next_try.get(event_id, 0) > time.monotonic():
                continue
            try:
                if self.queue:
                    self.queue.enqueue(event_id)
                    # Duplicate tasks remain safe; retry lost delivery after a minute.
                    self.next_try[event_id] = time.monotonic() + 60
                else:
                    result = deliver(self.engine, self.erp, event_id)
                    self.next_try[event_id] = time.monotonic() + result.retry_seconds
            except Exception:
                log.exception("outbox event %s failed; continuing scan", event_id)
                self.next_try[event_id] = time.monotonic() + 5
        if time.monotonic() >= self.next_reconcile:
            self.next_reconcile = time.monotonic() + RECONCILE_SECONDS
            try:
                reconcile(self.engine, self.erp)
            except Exception:
                log.exception("procurement reconcile failed; continuing")
            try:
                reconcile_invoices(self.engine, self.erp)
            except Exception:
                log.exception("invoice reconcile failed; continuing")
        active = set(events)
        self.next_try = {key: value for key, value in self.next_try.items() if key in active}

    def run(self) -> None:
        while not self.stop_event.is_set():
            try:
                self.run_once()
            except Exception:
                log.exception("outbox scan failed; retrying")
            self.stop_event.wait(1)

    def close(self) -> None:
        self.stop_event.set()
        self.executor.shutdown(wait=True)
