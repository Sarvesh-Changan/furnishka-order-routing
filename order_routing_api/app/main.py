"""FastAPI application factory, lifespan, and health endpoint."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import Settings, get_settings
from app.api.errors import domain_error_handler, http_error_handler, validation_error_handler
from app.api.routes import router
from app.domain.errors import (
    AssignmentNotFoundError, DatabaseBusyError, InvalidStateTransitionError,
    OrderIdConflictError,
)
from app.infra.seed import initialize_database
from app.services.routing_service import RoutingService
from app.services.assignment_service import AssignmentService


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the Order Routing API application."""
    app_settings = settings if settings is not None else get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        """Initialize persistent state before accepting requests."""

        initialize_database(app_settings)
        application.state.routing_service = RoutingService(app_settings)
        application.state.assignment_service = AssignmentService(app_settings)
        yield

    application = FastAPI(title="Order Routing API", version="0.1.0", lifespan=lifespan)
    application.state.settings = app_settings
    application.include_router(router)
    application.add_exception_handler(RequestValidationError, validation_error_handler)
    application.add_exception_handler(StarletteHTTPException, http_error_handler)
    for error_type in (AssignmentNotFoundError, OrderIdConflictError,
                       InvalidStateTransitionError, DatabaseBusyError):
        application.add_exception_handler(error_type, domain_error_handler)
    application.add_exception_handler(Exception, domain_error_handler)

    @application.get("/health")
    async def health() -> dict[str, str]:
        """Report that the service is running."""
        return {"status": "ok"}

    @application.get("/")
    async def root() -> dict[str, str]:
        """Provide entry points for the API and its interactive documentation."""
        return {"name": "Order Routing API", "docs": "/docs", "health": "/health"}

    return application


app = create_app()
