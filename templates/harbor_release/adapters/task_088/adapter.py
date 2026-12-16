"""Reconstruct plain observations. Calendar expectations stay with pytest."""

from types import SimpleNamespace
import json

from runtime import configure, observe


def resample():
    count, value, timestamp = json.loads(observe(b'["resample"]'))
    if type(count) is not int or type(value) not in (int, float) or type(timestamp) is not str:
        raise ValueError("Invalid resampling observation")
    return Observations(
        {"pr": SimpleNamespace(values=[value]), "time": SimpleNamespace(values=[timestamp])}, count
    )


class Observations(dict):
    def __init__(self, values, count):
        super().__init__(values)
        self.sizes = {"time": count}


def shift(dt, operation):
    request = [operation, dt.year, dt.month, dt.day, dt.has_year_zero]
    year, month, day, has_zero = json.loads(observe(json.dumps(request).encode()))
    if any(type(x) is not int for x in (year, month, day)) or type(has_zero) is not bool:
        raise ValueError("Invalid calendar observation")
    return SimpleNamespace(year=year, month=month, day=day, has_year_zero=has_zero)
