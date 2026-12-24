import os

from fastapi import FastAPI

# Route modules for tenant/admin operations and authentication/login flows.
from app.api import directory, members, tenants
from app.api.auth import router as auth_router

# Shared application logger configured in app/core/logger.py.
from app.core.logger import get_logger
from app.services.directory import DirectoryRefusedError, PersonNotFoundError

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
app.add_exception_handler(PersonNotFoundError, directory.not_found)
app.add_exception_handler(DirectoryRefusedError, directory.refused)

# Future invite-link flow:
# Register a public invite-resolution router here (e.g. GET /invites/resolve?token=...)
# once `app/api/invites.py` is created.