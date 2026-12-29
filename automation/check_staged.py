"""Reject unexpected staged files in the hosted moderation job."""
import re
import subprocess

from .runner import SITE_FILES, SITE_ROOTS

allowed = SITE_FILES | {"automation/status.json", "automation/accepted.json", "README.md",
                        "docs/DIRECT_CATALOG.md"}
paths = subprocess.check_output(["git", "diff", "--cached", "--name-only", "-z"]).decode("utf-8").split("\0")
for path in filter(None, paths):
    if path not in allowed and not path.startswith(SITE_ROOTS + ("README-PROJECTS/",)) and not re.fullmatch(r"sitemap(?:-[0-9]+)?\.xml", path):
        raise SystemExit("Unexpected staged path: " + path)
