import os

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

# Route modules for tenant/admin operations and authentication/login flows.
from app.api import (
    church, directory, duplicates, guests, members, rota, serving, signups, tenants,
)
from app.api.auth import router as auth_router

# Shared application logger configured in app/core/logger.py.
from app.core.logger import get_logger
from app.services.directory import DirectoryRefusedError, PersonNotFoundError
from app.services.errors import NotFoundError, RefusedError

# Create a module-scoped logger for startup and router-registration messages.
logger = get_logger(__name__)

# Instantiate the root FastAPI application (entry point for Uvicorn).
logger.info("Creating FastAPI app")
# The API pages (/docs) are for development, so they are off on Render, which sets RENDER.
app = FastAPI(openapi_url=None if os.getenv("RENDER") else "/openapi.json")

# Register all API routers so their endpoints are exposed under `app`.
logger.info("Registering routers")
app.include_router(tenants.router)
app.include_router(auth_router)
app.include_router(members.router)
app.include_router(directory.router)
app.include_router(duplicates.router)
app.include_router(signups.router)
app.include_router(rota.router)
app.include_router(guests.router)
app.include_router(church.router)
app.include_router(serving.router)
app.add_exception_handler(PersonNotFoundError, directory.not_found)
app.add_exception_handler(DirectoryRefusedError, directory.refused)


@app.exception_handler(NotFoundError)
def not_found(_request: Request, exc: NotFoundError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status.HTTP_404_NOT_FOUND)


@app.exception_handler(RefusedError)
def refused(_request: Request, exc: RefusedError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status.HTTP_409_CONFLICT)


# Future invite-link flow:
# Register a public invite-resolution router here (e.g. GET /invites/resolve?token=...)
# once `app/api/invites.py` is created.