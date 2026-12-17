"""Pytest plugin loaded by tools/score.py inside the scoring subprocess (`-p score_plugin`).

- Removes the paths in SCORE_BLOCK_PATHS from sys.path before any test imports `city`, so the
  reference engine (installed in the dev venv) can never stand in for the engine under test.
- Checks that `city` comes from SCORE_ENGINE_ROOT.
- Writes one JSON line per test to SCORE_OUT: outcome, markers, recorded properties, message.
- With SCORE_COLLECT=1 it only lists the tests and their markers (the manifest).
- Stops any single test after SCORE_TEST_TIMEOUT seconds.
"""

import json
import os
import signal
import sys
from pathlib import Path
from types import FrameType
from typing import Any

import pytest

OUT = os.environ.get("SCORE_OUT", "")
ROOT = os.environ.get("SCORE_ENGINE_ROOT", "")
COLLECT = os.environ.get("SCORE_COLLECT") == "1"
TIMEOUT = int(os.environ.get("SCORE_TEST_TIMEOUT", "600"))
BLOCKED = {
    os.path.realpath(p) for p in os.environ.get("SCORE_BLOCK_PATHS", "").split(os.pathsep) if p
}

sys.path[:] = [p for p in sys.path if os.path.realpath(p or os.curdir) not in BLOCKED]

_markers: dict[str, dict[str, Any]] = {}
_reports: dict[str, dict[str, Any]] = {}


def _write(record: dict[str, Any]) -> None:
    with open(OUT, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")


def pytest_sessionstart(session: pytest.Session) -> None:
    if COLLECT:
        return
    try:
        import city
    except Exception as error:  # the engine does not import: every test will fail
        _write({"engine": None, "import_error": f"{type(error).__name__}: {error}"})
        return
    where = os.path.realpath(getattr(city, "__file__", "") or "")
    _write({"engine": where})
    if ROOT and not where.startswith(os.path.realpath(ROOT) + os.sep):
        pytest.exit(f"imported city from {where}, not from {ROOT}", returncode=3)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        marks = {m.name: m.args[0] for m in item.iter_markers() if m.args}
        info = {k: marks.get(k) for k in ("tier", "rule", "kind", "stage")}
        _markers[item.nodeid] = info
        if COLLECT:
            _write({"nodeid": item.nodeid, **info})
    if COLLECT:
        items.clear()


def _timeout(signum: int, frame: FrameType | None) -> None:
    raise TimeoutError(f"test ran longer than {TIMEOUT} s")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item | None) -> Any:
    previous = signal.signal(signal.SIGALRM, _timeout)
    signal.alarm(TIMEOUT)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
    record = _reports.pop(item.nodeid, {"outcome": "not run"})
    _write({"nodeid": item.nodeid, **_markers.get(item.nodeid, {}), **record})


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    record = _reports.setdefault(report.nodeid, {"outcome": "passed", "props": {}})
    record["props"].update(dict(report.user_properties))
    if report.failed:
        record["outcome"] = "failed"
        message = getattr(report.longrepr, "reprcrash", None)
        text = message.message if message is not None else str(report.longrepr)
        record.setdefault("message", text.splitlines()[0][:400] if text else "")
    elif report.skipped and record["outcome"] == "passed":
        record["outcome"] = "skipped"


def pytest_collectreport(report: pytest.CollectReport) -> None:
    if report.failed:
        _write({"collect_error": str(Path(report.nodeid)), "message": str(report.longrepr)[-400:]})
