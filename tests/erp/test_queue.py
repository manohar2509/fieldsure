"""No Google calls: inspect the platform queue's transport payload."""
import base64
import json
from unittest.mock import Mock

import pytest

from services.worker.platform.gcp.jobs import CloudTasksQueue
from services.worker.platform.jobs import FakeJobQueue


def test_fake_queue_keeps_event_and_delay():
    queue = FakeJobQueue()
    queue.enqueue("OP-1:authorise", 8)
    assert queue.jobs == [("OP-1:authorise", 8)]


def test_cloud_tasks_uses_oidc_and_snapshot_id_only(monkeypatch):
    session = Mock()
    monkeypatch.setattr("services.worker.platform.gcp.jobs.google.auth.default",
                        lambda **kwargs: (object(), "demo"))
    monkeypatch.setattr("services.worker.platform.gcp.jobs.AuthorizedSession", lambda _: session)
    queue = CloudTasksQueue("projects/demo/locations/asia-south1/queues/outbox",
                            "https://worker.test/", "invoker@test")
    queue.enqueue("OP-1:authorise", 8)
    args, kwargs = session.post.call_args
    assert args[0].endswith("/queues/outbox/tasks")
    task = json.loads(kwargs["data"])["task"]
    request = task["httpRequest"]
    assert request["oidcToken"] == {"serviceAccountEmail": "invoker@test", "audience": "https://worker.test"}
    assert request["url"] == "https://worker.test/tasks/sync"
    assert json.loads(base64.b64decode(request["body"])) == {"event_id": "OP-1:authorise"}
    session.post.return_value.raise_for_status.assert_called_once()
    queue.close()
    session.close.assert_called_once()


def test_cloud_tasks_failure_is_not_swallowed(monkeypatch):
    session = Mock()
    session.post.return_value.raise_for_status.side_effect = RuntimeError("queue unavailable")
    monkeypatch.setattr("services.worker.platform.gcp.jobs.google.auth.default", lambda **_: (object(), "demo"))
    monkeypatch.setattr("services.worker.platform.gcp.jobs.AuthorizedSession", lambda _: session)
    with pytest.raises(RuntimeError, match="queue unavailable"):
        CloudTasksQueue("queue", "https://worker.test", "invoker@test").enqueue("E1")
