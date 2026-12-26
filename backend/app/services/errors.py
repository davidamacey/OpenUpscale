"""What can go wrong, without saying how it is sent."""

from __future__ import annotations


class ServiceError(Exception):
    """Base of the errors the API reports to the browser."""


class NotFound(ServiceError):
    pass


class Invalid(ServiceError):
    pass


class Conflict(ServiceError):
    pass


class Unavailable(ServiceError):
    pass
