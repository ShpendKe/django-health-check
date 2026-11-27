"""The modules taken over by py-health-check stay importable from health_check."""

import importlib

import pytest

import health_check

MODULES = [
    "base",
    "exceptions",
    "contrib.atlassian",
    "contrib.celery",
    "contrib.kafka",
    "contrib.psutil",
    "contrib.rabbitmq",
    "contrib.redis",
    "contrib.rss",
]


@pytest.mark.parametrize("module", MODULES)
def test_module__reexports_core_objects(module):
    """Every public name is the same object as in py_health_check."""
    try:
        django_module = importlib.import_module(f"health_check.{module}")
    except ModuleNotFoundError as e:
        pytest.skip(f"optional dependency missing: {e.name}")
    core_module = importlib.import_module(f"py_health_check.{module}")
    assert django_module.__all__
    for name in django_module.__all__:
        assert getattr(django_module, name) is getattr(core_module, name), name


def test_dns__reexports_core_check():
    """The DNS check comes from py_health_check."""
    from py_health_check.dns import DNS

    assert health_check.DNS is DNS


def test_health_check__subclass_of_core_base():
    """Django checks build on the core HealthCheck class."""
    from py_health_check.base import HealthCheck

    assert health_check.HealthCheck is HealthCheck
    assert issubclass(health_check.Database, HealthCheck)
