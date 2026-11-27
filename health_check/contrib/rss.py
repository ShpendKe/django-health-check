"""Re-export of :mod:`py_health_check.contrib.rss` for backwards compatibility."""

from py_health_check.contrib.rss import (
    AWS,
    Azure,
    Feed,
    GoogleCloud,
    Heroku,
    Hetzner,
)

__all__ = [
    "AWS",
    "Azure",
    "Feed",
    "GoogleCloud",
    "Heroku",
    "Hetzner",
]
