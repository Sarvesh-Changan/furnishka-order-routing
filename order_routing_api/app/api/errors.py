"""Uniform JSON error response handlers."""

import logging
from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.domain.errors import (
    AssignmentNotFoundError, DatabaseBusyError, InvalidStateTransitionError,
    OrderIdConflictError,
)

logger = logging.getLogger(__name__)


def error_body(code: str, message: str, details: Any = None) -> dict[str, object]:
    """Return the shared API error body."""

    return {"error": {"code": code, "message": message, "details": details}}


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Hide submitted values while returning field-level validation issues."""

    del request
    details = []
    for issue in exc.errors():
        location = [str(part) for part in issue.get("loc", ()) if part != "body"]
        details.append({
            "field": ".".join(location),
            "issue": str(issue.get("msg", "invalid value")),
        })
    return JSONResponse(status_code=422,
                        content=error_body(
                            "VALIDATION_ERROR", "Request validation failed.", details
                        ))


async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Return HTTP errors in the API's shared error shape."""

    del request
    status = exc.status_code
    if status == 404:
        code, message = "NOT_FOUND", "The requested resource was not found."
    elif status == 405:
        code, message = "METHOD_NOT_ALLOWED", "The HTTP method is not allowed for this resource."
    else:
        code, message = "HTTP_ERROR", "The request could not be completed."
    details = exc.detail if isinstance(exc.detail, dict) else None
    if details and "code" in details:
        code = str(details["code"])
        message = str(details.get("message", message))
        details = details.get("details")
    return JSONResponse(status_code=status, content=error_body(code, message, details),
                        headers=exc.headers)


async def domain_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Map known domain errors to stable HTTP responses."""

    del request
    if isinstance(exc, AssignmentNotFoundError):
        status, code, message, headers = 404, "ASSIGNMENT_NOT_FOUND", str(exc), None
    elif isinstance(exc, OrderIdConflictError):
        status, code, message, headers = 409, "ORDER_ID_CONFLICT", str(exc), None
    elif isinstance(exc, InvalidStateTransitionError):
        status, code, message, headers = 409, "INVALID_STATE", str(exc), None
    elif isinstance(exc, DatabaseBusyError):
        status, code, message, headers = 503, "DATABASE_BUSY", str(exc), {"Retry-After": "1"}
    else:
        status, code, message, headers = 500, "INTERNAL_ERROR", "An internal error occurred.", None
        logger.exception("Unhandled request exception", exc_info=exc)
    return JSONResponse(status_code=status, content=error_body(code, message), headers=headers)
