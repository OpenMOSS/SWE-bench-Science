"""Minimal, ordered pytest observations shared by both verifier profiles."""

import pytest


class Inventory:
    def __init__(self, emit):
        self.emit = emit
        self.worker_fault = False

    def pytest_collection_finish(self, session):
        self.emit(["collection", [i.nodeid for i in session.items]])

    @pytest.hookimpl(hookwrapper=True, tryfirst=True)
    def pytest_runtest_makereport(self, item, call):
        result = yield
        report = result.get_result()
        category = None
        if report.failed:
            # An exception may originate in either the submission or the
            # evaluation environment. Do not infer its cause from a log line.
            category = "exception"
            if call.excinfo is not None and call.excinfo.type is AssertionError:
                category = "assertion"
        report.science_failure = category
        report.science_xfail = item.get_closest_marker("xfail") is not None

    def pytest_runtest_logreport(self, report):
        self.emit(
            [
                "result",
                report.nodeid,
                report.when,
                report.outcome,
                report.science_xfail or hasattr(report, "wasxfail"),
                report.science_failure,
            ]
        )
