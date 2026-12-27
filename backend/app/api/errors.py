"""Service errors as HTTP answers."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import TimeoutError as PoolTimeout

from app.services import errors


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

    @app.exception_handler(errors.TooManyAttempts)
    def slow_down(_request: Request, error: errors.TooManyAttempts) -> JSONResponse:
        headers = {"Retry-After": str(error.retry_after_s)}
        return JSONResponse({"detail": str(error)}, status_code=429, headers=headers)

    @app.exception_handler(PoolTimeout)
    def busy(_request: Request, _error: PoolTimeout) -> JSONResponse:
        return JSONResponse(
            {"detail": "the database is busy"}, status_code=503, headers=RETRY_AFTER
        )
