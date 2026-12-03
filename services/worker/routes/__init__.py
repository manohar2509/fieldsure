"""One module per resource in docs/api.md. `routers` is what main.py mounts."""
from services.worker.routes import health, tasks

routers = [health.router, tasks.router]
