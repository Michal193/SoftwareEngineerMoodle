"""backend-core - Core & User Management.
Layers: api/ (HTTP routes) -> services/ (business logic) -> data/ (Supabase access).
"""
import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes import router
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


@app.get("/health")
def health():
    return {"status": "ok", "service": SERVICE_NAME}
