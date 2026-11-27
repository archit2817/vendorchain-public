from __future__ import annotations


class AppError(Exception):
    """Base application error."""


class AuthError(AppError):
    pass


class ForbiddenError(AppError):
    pass


class NotFoundError(AppError):
    pass


class ValidationError(AppError):
    pass


class ConflictError(AppError):
    pass
