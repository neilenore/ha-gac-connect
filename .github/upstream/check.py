"""Report what changed in the projects this copy follows. Standard library only; runs nothing it reads.

    python .github/upstream/check.py            print a report (empty when nothing changed)
    python .github/upstream/check.py --record   accept the current state as merged
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

HA = "https://github.com/wattferry/ha-gac-connect"
LIBRARY = "https://github.com/wattferry/gac-connect"
COCKPIT = "https://github.com/VRmagician/aion-cockpit-pwa-releases"
STATE = Path(__file__).with_name("state.json")


def head(repo: str, ref: str) -> str:
    out = subprocess.run(["git", "ls-remote", repo, ref], check=True, capture_output=True, text=True).stdout
    return out.split()[0] if out.strip() else "gone"


def cockpit() -> dict[str, str]:
    """The compiled app: its client (where email sign-in lives) and the app version it reports."""
    with tempfile.TemporaryDirectory() as folder:
        subprocess.run(["git", "clone", "-q", "--depth", "1", COCKPIT, folder], check=True)
        library = Path(folder, "src", "gac_connect")
        client = (library / "client.pyc").read_bytes()
        version = re.search(rb"2\.\d+\.\d+", (library / "const.pyc").read_bytes())
        return {"cockpit_client": hashlib.sha256(client[16:]).hexdigest(),   # past the header's timestamp
                "cockpit_app_version": version.group().decode() if version else "not found"}


def current() -> dict[str, str]:
    with urllib.request.urlopen("https://pypi.org/pypi/gac-connect/json", timeout=30) as reply:
        library = json.load(reply)["info"]["version"]
    return {"ha_main": head(HA, "refs/heads/main"), "ha_pr11": head(HA, "refs/pull/11/head"),
            "library_release": library, "library_pr7": head(LIBRARY, "refs/pull/7/head"), **cockpit()}


ABOUT = {
    "ha_main": f"The Home Assistant integration changed: {HA}/commits/main",
    "ha_pr11": f"Pull request 11, which this copy is built on, changed: {HA}/pull/11",
    "library_release": "A new gac-connect library was released: https://pypi.org/project/gac-connect/",
    "library_pr7": f"The library's app-version fix changed: {LIBRARY}/pull/7",
    "cockpit_client": f"The cockpit app's GAC client changed (compiled, so compare its behaviour): {COCKPIT}",
    "cockpit_app_version": "The cockpit app reports a different GAC app version; see app_version.py",
}

now = current()
if "--record" in sys.argv:
    STATE.write_text(json.dumps(now, indent=2) + "\n")
    sys.exit()
before = json.loads(STATE.read_text())
lines = [f"- {ABOUT[key]}\n  `{str(before.get(key))[:12]}` → `{now[key][:12]}`" for key in now if before.get(key) != now[key]]
report = "\n".join(lines)
print(report)
if path := os.environ.get("REPORT"):
    Path(path).write_text(report)
