"""The GAC app version the library reports.

GAC does not send login codes to a client that reports an app version it considers
old, and gac-connect 0.5.0 reports 2.0.25 (wattferry/gac-connect pull request 7 has
the details). Until a library release catches up, report the current version. When GAC
moves on again, set APP_VERSION to the version the GAC app shows.
"""
from __future__ import annotations

from gac_connect import client

APP_VERSION = "2.0.36"


def _parts(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def use_current_app_version() -> None:
    """Raise the library's version to ours; never lower a newer one."""
    if _parts(client.APP_VERSION) < _parts(APP_VERSION):
        client.APP_VERSION = APP_VERSION
