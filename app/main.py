from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.api.errors import database_error_handler, validation_error_handler
from app.api.health import router as health_router
from app.modules.library.router import router as library_router
from app.modules.queue.router import router as queue_router
from app.modules.sessions.router import router as sessions_router
from app.modules.users.router import router as profiles_router


def create_app() -> FastAPI:
    application = FastAPI(title="NextMic", version="0.1.0")
    application.add_exception_handler(SQLAlchemyError, database_error_handler)
    application.add_exception_handler(RequestValidationError, validation_error_handler)
    application.include_router(health_router)
    application.include_router(profiles_router)
    application.include_router(library_router)
    application.include_router(queue_router)
    application.include_router(sessions_router)
    return application


app = create_app()
