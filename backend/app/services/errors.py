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


class TooLarge(ServiceError):
    """It will not fit however often it is sent."""


class Unavailable(ServiceError):
    pass


class NotSignedIn(ServiceError):
    pass


class TooManyAttempts(ServiceError):
    def __init__(self, retry_after_s: int) -> None:
        super().__init__(f"too many attempts, try again in {retry_after_s} seconds")
        self.retry_after_s = retry_after_s
