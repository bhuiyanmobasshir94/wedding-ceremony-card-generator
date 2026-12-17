import importlib.util
import logging
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

_apps = {}


def load_app(filename):
    """Import an app file as a module (its name has a hyphen, so it can't be a
    plain import). Its Streamlit calls run in "bare" mode and draw nothing."""
    if filename not in _apps:
        logging.getLogger("streamlit").setLevel(logging.ERROR)
        name = filename.replace("-", "_").removesuffix(".py")
        spec = importlib.util.spec_from_file_location(name, REPO / filename)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _apps[filename] = module
    return _apps[filename]


@pytest.fixture(scope="session")
def farhana():
    return load_app("farhana-app.py")


# --- the web invitation (farhana-invitation/) in a real browser -------------------
SITE = REPO / "farhana-invitation" / "site"  # what Netlify publishes


@pytest.fixture(scope="session")
def site_url():
    """The invitation's root URL: INVITATION_URL if set (e.g. the live site), else a local server."""
    import functools
    import http.server
    import os
    import threading

    if os.environ.get("INVITATION_URL"):
        yield os.environ["INVITATION_URL"].rstrip("/") + "/"
        return

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(SITE)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()


@pytest.fixture(scope="session")
def chrome():
    import os
    import shutil

    sync_api = pytest.importorskip("playwright.sync_api")
    path = os.environ.get("CHROME_PATH") or shutil.which("google-chrome") or shutil.which("chromium")
    with sync_api.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(executable_path=path, args=["--no-sandbox"]) if path else pw.chromium.launch()
        except Exception as exc:
            pytest.skip(f"no browser for Playwright: {exc}")
        yield browser
        browser.close()


class InvitationPage:
    """A fresh browser page on one version of the invitation, recording console
    errors and failed requests to the site itself."""

    def __init__(self, chrome, url, viewport=(390, 844), **context_args):
        self.context = chrome.new_context(
            viewport={"width": viewport[0], "height": viewport[1]}, accept_downloads=True, **context_args
        )
        self.page = self.context.new_page()
        self.errors = []
        self.base = url
        self.page.on("pageerror", lambda e: self.errors.append(f"pageerror: {e}"))
        self.page.on("console", lambda m: m.type == "error" and self.errors.append(f"console: {m.text}"))
        self.page.on(
            "requestfailed",
            lambda r: r.url.startswith(url.split("?")[0]) and self.errors.append(f"failed: {r.url} {r.failure}"),
        )

    def open(self, query="", clock=None):
        if clock:
            self.page.clock.set_fixed_time(clock)
        self.page.goto(self.base + query)
        self.page.wait_for_load_state("load")
        return self.page

    def open_invitation(self, timeout=12000):
        self.page.click("#openBtn", force=True)  # the seal "breathes", so it never holds still
        self.page.wait_for_function("!document.body.classList.contains('locked')", timeout=timeout)
        return self.page

    def close(self):
        self.context.close()


@pytest.fixture
def make_page(chrome, site_url):
    pages = []

    def make(path="", **kwargs):
        p = InvitationPage(chrome, site_url + path, **kwargs)
        pages.append(p)
        return p

    yield make
    for p in pages:
        p.close()
