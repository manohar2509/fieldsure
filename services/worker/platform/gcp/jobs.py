"""Cloud Tasks REST transport, authenticated with Application Default Credentials."""
import base64
import json
from datetime import UTC, datetime, timedelta

import google.auth
from google.auth.transport.requests import AuthorizedSession


class CloudTasksQueue:
    def __init__(self, queue_path: str, worker_url: str, invoker_email: str):
        credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        self.session = AuthorizedSession(credentials)
        self.queue_path = queue_path
        self.worker_url = worker_url.rstrip("/")
        self.invoker_email = invoker_email

    def enqueue(self, event_id: str, delay_seconds: int = 0) -> None:
        task = {"httpRequest": {
            "httpMethod": "POST", "url": f"{self.worker_url}/tasks/sync",
            "headers": {"Content-Type": "application/json"},
            "body": base64.b64encode(json.dumps({"event_id": event_id}).encode()).decode(),
            "oidcToken": {"serviceAccountEmail": self.invoker_email,
                          "audience": self.worker_url},
        }, "scheduleTime": (datetime.now(UTC) + timedelta(seconds=delay_seconds)).isoformat()}
        response = self.session.post(
            f"https://cloudtasks.googleapis.com/v2/{self.queue_path}/tasks",
            data=json.dumps({"task": task}),
            headers={"Content-Type": "application/json"}, timeout=10)
        response.raise_for_status()

    def close(self) -> None:
        self.session.close()
