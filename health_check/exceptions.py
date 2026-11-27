"""Exceptions that health checks raise, provided by py-health-check."""

from py_health_check.exceptions import (
    HealthCheckError,
    HealthCheckException,
    RemoteHealthCheckError,
    RemoteServiceReturnedUnexpectedResultError,
    RemoteServiceUnavailableError,
    ServiceReturnedUnexpectedResult,
    ServiceUnavailable,
    ServiceWarning,
    StatusPageWarning,
)

__all__ = [
    "HealthCheckError",
    "HealthCheckException",
    "RemoteHealthCheckError",
    "RemoteServiceReturnedUnexpectedResultError",
    "RemoteServiceUnavailableError",
    "ServiceReturnedUnexpectedResult",
    "ServiceUnavailable",
    "ServiceWarning",
    "StatusPageWarning",
]
