"""FastAPI application factory and health endpoint."""

from fastapi import FastAPI

from app.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the Order Routing API application."""
    app_settings = settings if settings is not None else get_settings()
    application = FastAPI(title="Order Routing API", version="0.1.0")
    application.state.settings = app_settings

    @application.get("/health")
    async def health() -> dict[str, str]:
        """Report that the service is running."""
        return {"status": "ok"}

    return application


app = create_app()
