"""Service errors as HTTP answers."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import TimeoutError as PoolTimeout

from app.db import AWAY
from app.services import errors

LOG = logging.getLogger("openupscale.api")


class Error(BaseModel):
    detail: str


STATUS = {
    errors.NotFound: 404,
    errors.Invalid: 400,
    errors.Conflict: 409,
    errors.Unavailable: 503,
    errors.NotSignedIn: 401,
}
# 422 is a request that does not fit the contract; it has the same body as every other error.
RESPONSES = {code: {"model": Error} for code in (*STATUS.values(), 422)}
RETRY_AFTER = {"Retry-After": "5"}


def install(app: FastAPI) -> None:
    @app.exception_handler(errors.ServiceError)
    def service_error(_request: Request, error: errors.ServiceError) -> JSONResponse:
        code = STATUS[type(error)]
        headers = RETRY_AFTER if code == 503 else None
        return JSONResponse({"detail": str(error)}, status_code=code, headers=headers)

    @app.exception_handler(RequestValidationError)
    def invalid_request(_request: Request, error: RequestValidationError) -> JSONResponse:
        found = "; ".join(
            f"{'.'.join(map(str, item['loc'][1:]))}: {item['msg']}" for item in error.errors()
        )
        return JSONResponse({"detail": found}, status_code=422)

    # Only uploads have this one, so it is not among the answers of every route.
    @app.exception_handler(errors.TooLarge)
    def too_large(_request: Request, error: errors.TooLarge) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=413)

    @app.exception_handler(errors.TooManyAttempts)
    def slow_down(_request: Request, error: errors.TooManyAttempts) -> JSONResponse:
        headers = {"Retry-After": str(error.retry_after_s)}
        return JSONResponse({"detail": str(error)}, status_code=429, headers=headers)

    def database_away(_request: Request, error: Exception) -> JSONResponse:
        LOG.error("the database cannot be used (%s)", type(error).__name__)
        busy = isinstance(error, PoolTimeout)
        detail = "the database is busy" if busy else "the database does not answer, try again"
        return JSONResponse({"detail": detail}, status_code=503, headers=RETRY_AFTER)

    for kind in AWAY:
        app.add_exception_handler(kind, database_away)
