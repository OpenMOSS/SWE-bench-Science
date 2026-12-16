"""Evaluate a calendar operation with the submitted package."""

from contextlib import redirect_stdout
import json
from pathlib import Path
import sys

op, *data = json.load(sys.stdin)
sys.path.insert(0, str(Path("source/src").resolve()))
sys.path.insert(0, str(Path.cwd()))
with redirect_stdout(sys.stderr):
    import cftime
    from wire import _build_year_one_dataset, MonthEnd, YearBegin, YearEnd

    if op == "resample":
        import warnings
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="this date/calendar/year zero")
            out = _build_year_one_dataset().resample(time="ME").mean()
        result = [out.sizes["time"], float(out["pr"].values[0]), str(out["time"].values[0])]
    else:
        dt = cftime.DatetimeGregorian(*data[:3], has_year_zero=data[3])
        value = dt + {"MonthEnd": MonthEnd, "YearBegin": YearBegin, "YearEnd": YearEnd}[op]()
        result = [value.year, value.month, value.day, value.has_year_zero]
json.dump(result, sys.stdout)
