"""backend-core - Core & User Management.
Layers: api/ (HTTP routes) -> services/ (business logic) -> data/ (Supabase access).
"""
import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes import router
from app.api.auth_routes import router as auth_router
from app.api.profile_routes import router as profile_router
from app.api.admin_routes import router as admin_router
from app.api.password_reset_routes import router as password_reset_router
from app.api.account_guard import active_identity
from app.api.audit_routes import router as audit_router
from app.api.security_log_middleware import security_log_middleware
from app.api.security_log_routes import router as security_log_router
from app.api.two_factor_routes import router as two_factor_router
from app.services import backup_scheduler

SERVICE_NAME = os.getenv("SERVICE_NAME", "backend-core")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start background jobs when the server starts, stop them when it stops."""
    task = asyncio.create_task(backup_scheduler.backup_loop()) if backup_scheduler.is_enabled() else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="backend-core", description="Core & User Management", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router, prefix="/api/core")
app.include_router(auth_router, prefix="/api/core")
# AB#215: a blocked account loses access to her profile on the next request.
app.include_router(profile_router, prefix="/api/core", dependencies=[Depends(active_identity)])
app.include_router(admin_router, prefix="/api/core")
app.include_router(password_reset_router, prefix="/api/core")
app.include_router(audit_router, prefix="/api/core")
app.include_router(security_log_router, prefix="/api/core")
app.middleware("http")(security_log_middleware)  # #251: log every 401/403 (after the response)
app.include_router(two_factor_router, prefix="/api/core")


@app.middleware("http")
async def private_responses(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith(("/api/core/auth/", "/api/core/profile", "/api/core/admin/", "/api/core/security-log")):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError):
    # Validation must never echo passwords, tokens or protected profile input.
    return JSONResponse(status_code=422, content={"detail": "הקלט אינו תקין"})


@app.get("/health")
def health():
    return {"status": "ok", "service": SERVICE_NAME}
