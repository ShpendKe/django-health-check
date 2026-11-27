"""Re-export of :mod:`py_health_check.contrib.psutil` for backwards compatibility."""

from py_health_check.contrib.psutil import (
    SENSOR_HIGH_THRESHOLD,
    Battery,
    CPU,
    Disk,
    Memory,
    Temperature,
)

__all__ = [
    "SENSOR_HIGH_THRESHOLD",
    "Battery",
    "CPU",
    "Disk",
    "Memory",
    "Temperature",
]
