"""Records every blocked request (HTTP 401 / 403) in the security log (#251, AB#242).

It sits around the whole app, so every protected route is covered without each route having
to remember to call a logger. The write runs AFTER the response was sent (background task):
the caller gets exactly the answer it would get without the log, and if the log cannot be
written the only effect is a warning in the server log."""
from starlette.background import BackgroundTask, BackgroundTasks
from starlette.requests import Request

from app.services import security_log_service


def _bearer(authorization: str | None) -> str | None:
    scheme, _, token = (authorization or "").partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else None


async def security_log_middleware(request: Request, call_next):
    response = await call_next(request)
    if security_log_service.should_log(response.status_code, request.url.path, request.method):
        task = BackgroundTask(security_log_service.record_block, response.status_code,
                              request.url.path, request.method,
                              _bearer(request.headers.get("authorization")))
        if response.background is None:
            response.background = task
        else:  # keep whatever the route already scheduled
            tasks = BackgroundTasks()
            tasks.tasks.append(response.background)
            tasks.tasks.append(task)
            response.background = tasks
    return response
