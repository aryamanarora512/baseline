"""Unit conversion and display formatting.

Everything is stored in metres and seconds; these helpers produce the numbers
and labels the app shows, so every screen formats values the same way.
"""

import math

METRES_PER = {"m": 1.0, "km": 1000.0, "mi": 1609.344, "yd": 0.9144, "ft": 0.3048}


def to_metres(value: float, unit: str) -> float:
    return value * METRES_PER[unit]


def from_metres(metres: float, unit: str) -> float:
    return metres / METRES_PER[unit]


def elevation_unit(distance_unit: str) -> str:
    return "ft" if distance_unit == "mi" else "m"


def format_distance(metres: float, unit: str) -> str:
    value = from_metres(metres, unit)
    if unit in ("km", "mi"):
        return f"{value:,.1f} {unit}"
    return f"{round(value):,} {unit}"


def format_duration(seconds: float) -> str:
    seconds = round(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours} h {minutes:02d} min"
    if minutes:
        return f"{minutes} min"
    return f"{secs} s"


def format_pace(seconds_per_100: float, unit: str) -> str:
    """Swim pace as m:ss per 100 of the unit, e.g. '1:32 /100 yd'."""
    total = round(seconds_per_100)
    return f"{total // 60}:{total % 60:02d} /100 {unit}"


def hours(seconds: float) -> float:
    return seconds / 3600


def is_number(value) -> bool:
    return value is not None and not (isinstance(value, float) and math.isnan(value))
