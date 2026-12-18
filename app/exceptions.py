"""Domain exceptions raised by the service layer."""


class ServiceError(Exception):
    """Base class for errors a blueprint translates into an HTTP response."""

    status_code = 500
    code = "service_error"

    def __init__(self, message: str, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details


class ConflictError(ServiceError):
    status_code = 409
    code = "conflict"


class AuthenticationError(ServiceError):
    status_code = 401
    code = "authentication_required"


class InvalidTokenError(ServiceError):
    status_code = 401
    code = "invalid_token"


class NotFoundError(ServiceError):
    status_code = 404
    code = "not_found"


class BadRequestError(ServiceError):
    status_code = 400
    code = "bad_request"
