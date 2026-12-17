"""The wishes backend (farhana-invitation/netlify/): its own Node tests, and how it's wired up on Netlify."""
import re
import shutil
import subprocess

import pytest

from conftest import REPO

PROJECT = REPO / "farhana-invitation"


def test_backend_logic():
    """Runs farhana-invitation/tests/*.test.mjs (Node's built-in test runner, no packages needed)."""
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js isn't installed")
    tests = sorted(str(p.relative_to(PROJECT)) for p in (PROJECT / "tests").glob("*.test.mjs"))
    assert tests == ["tests/wishes.test.mjs"]
    result = subprocess.run([node, "--test", *tests], cwd=PROJECT, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-2000:]
    assert re.search(r"^# fail 0$", result.stdout, re.M) and re.search(r"^# pass (\d+)$", result.stdout, re.M)


def test_netlify_wiring():
    toml = (PROJECT / "netlify.toml").read_text()
    assert 'publish = "site"' in toml and 'directory = "netlify/functions"' in toml
    function = (PROJECT / "netlify" / "functions" / "wishes.mjs").read_text()
    assert 'export const config = { path: "/api/wishes" };' in function
    assert 'getStore({ name: "wishes", consistency: "strong" })' in function
    assert "WISHES_PASSCODE" in function
    # only the function lives in the functions folder (Netlify deploys every file there)
    assert sorted(p.name for p in (PROJECT / "netlify" / "functions").iterdir()) == ["wishes.mjs"]
    package = (PROJECT / "package.json").read_text()
    assert '"@netlify/blobs": "^11.' in package
