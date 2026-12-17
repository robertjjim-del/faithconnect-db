from fastapi import FastAPI

from app.api.auth import router as auth_router
from app.core.logger import get_logger

logger = get_logger(__name__)

logger.info("Creating FastAPI app")
app = FastAPI()

logger.info("Registering routers")
app.include_router(auth_router)