"""The server keeps answering /health while a CSV import is running (needed by AB#280).

Docker's health check (PR #74) restarts backend-core when /health does not answer 3 times in
a row (about 24 seconds). An import creates up to 1,000 users one by one, so it can take
longer than that. If the import blocked the whole server, a big import would be killed in the
middle. Here the fake "create user" waits until the test lets it go, and meanwhile the test
asks /health: it must answer right away, while the import is still in the middle.

Fakes only: no real Supabase or database.
"""
import asyncio
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import httpx

from app.api.account_guard import get_account_repository
from app.api.admin_routes import get_admin_store, get_provisioner_factory
from app.api.profile_routes import get_identity_repository
from app.main import app

SAMPLE = (Path(__file__).parent / "fixtures" / "sample_users_import.csv").read_bytes()
AUTH = {"Authorization": "Bearer test-only-token"}


def test_health_answers_while_an_import_is_running():
    import_is_running = threading.Event()   # set when the import reaches the first user
    let_import_finish = threading.Event()   # set by the test after it asked /health

    class Store:
        def existing_national_ids(self, ids):
            return {"757491188"} & ids  # already in the system (seed)

    @contextmanager
    def connect(actor_id=None):
        yield Store()

    class Provisioner:
        def __init__(self, store):
            pass

        def create_user(self, row):
            import_is_running.set()
            # Blocking wait, like a slow network call. The timeout only stops the test from
            # hanging forever if the import blocks the server (then the test fails below).
            let_import_finish.wait(timeout=2)
            return "created", ""

    class Identity:
        def current_user(self, token):
            return {"id": "admin-1"}

    class Accounts:
        def own_account(self, token, user_id):
            return {"role": "admin", "status": "active"}

    overrides = {get_identity_repository: Identity, get_account_repository: Accounts,
                 get_admin_store: lambda: connect, get_provisioner_factory: lambda: Provisioner}
    app.dependency_overrides.update(overrides)

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            import_request = asyncio.create_task(client.post(
                "/api/core/admin/users/import", headers=AUTH,
                files={"file": ("users.csv", SAMPLE, "text/csv")}))
            # Wait (without blocking the server) until the import is in the middle.
            for _ in range(200):
                if import_is_running.is_set():
                    break
                await asyncio.sleep(0.01)
            started = time.monotonic()
            health = await client.get("/health")
            health_seconds = time.monotonic() - started
            still_importing = not import_request.done()
            let_import_finish.set()
            report = await import_request
            return health, health_seconds, still_importing, report

    try:
        health, health_seconds, still_importing, report = asyncio.run(scenario())
    finally:
        let_import_finish.set()
        for dep in overrides:
            app.dependency_overrides.pop(dep, None)

    assert health.status_code == 200
    assert still_importing, "the import should still be running when /health is asked"
    assert health_seconds < 1, f"/health waited {health_seconds:.1f}s for the import"
    assert report.status_code == 200
    assert report.json()["summary"]["imported"] == 7
