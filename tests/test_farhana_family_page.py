"""The family's page for reading the duas & wishes (farhana-invitation/site/family/), in a real browser.

The wishes backend is played by the browser itself (each test answers /api/wishes as the
real one would), so these tests never read or change real wishes, even against the live
site:  INVITATION_URL=https://farhana-farin.netlify.app/ pytest tests/test_farhana_family_page.py
"""
import json
import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlparse

import pytest

from conftest import REPO

pytestmark = pytest.mark.e2e
pytest.importorskip("playwright.sync_api")

PAGE = REPO / "farhana-invitation" / "site" / "family" / "index.html"
PASS = "rose-amber-lantern"
WISHES = [
    {"id": "2026-12-17T09-30-00-000Z-0000aaaa", "at": "2026-12-17T09:30:00.000Z", "name": "Mr. Kamal Hossain",
     "message": "Barakallahu lakuma.\nSee you on the 28th, In shaa Allah!", "attending": "yes", "invite": "Kamal Bhai"},
    {"id": "2026-12-17T08-00-00-000Z-0000bbbb", "at": "2026-12-17T08:00:00.000Z", "name": "Mrs. Nasrin Akter",
     "message": "আল্লাহ তোমাদের বরকত দিন। Mubarak!", "attending": "no", "invite": ""},
    {"id": "2026-12-17T06-28-24-903Z-0000cccc", "at": "2026-12-17T06:28:24.903Z", "name": "<img src=x onerror=window.hacked=1>",
     "message": "=HYPERLINK(\"http://x\")", "attending": "", "invite": ""},
]


class FakeBackend:
    """Answers /api/wishes like the real backend, and records what the page asked."""

    def __init__(self, page, wishes=WISHES, passcode=PASS, status=None):
        self.wishes = [dict(w) for w in wishes]
        self.passcode = passcode
        self.status = status  # force an answer, e.g. 503
        self.requests = []
        page.route("**/api/wishes*", self.handle)

    def handle(self, route):
        req = route.request
        self.requests.append((req.method, req.url, req.headers.get("authorization")))
        if self.status:
            return route.fulfill(status=self.status, content_type="application/json",
                                 body=json.dumps({"ok": False, "error": "The family page isn’t set up yet."}))
        if req.headers.get("authorization") != f"Bearer {self.passcode}":
            return route.fulfill(status=401, content_type="application/json",
                                 body=json.dumps({"ok": False, "error": "That passcode didn’t work."}))
        if req.method == "DELETE":
            wish_id = parse_qs(urlparse(req.url).query)["id"][0]
            self.wishes = [w for w in self.wishes if w["id"] != wish_id]
            return route.fulfill(status=200, content_type="application/json", body='{"ok":true}')
        counts = {"total": len(self.wishes), "yes": 0, "no": 0, "unsure": 0}
        for w in self.wishes:
            counts[w["attending"] or "unsure"] += 1
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps({"ok": True, "wishes": self.wishes, "counts": counts}))


@pytest.fixture
def family(make_page):
    def make(**kwargs):
        kwargs.setdefault("reduced_motion", "reduce")
        p = make_page("family/", **kwargs)
        return p, FakeBackend(p.page)

    return make


def unlock(page, passcode=PASS):
    page.fill("#pass", passcode)
    page.click("#openBtn")


def opened(family, **kwargs):
    p, backend = family(**kwargs)
    page = p.open()
    unlock(page)
    page.wait_for_selector("#board:not([hidden]) .wish")
    return p, page, backend


# --- the file --------------------------------------------------------------------------
class _Parse(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs, self.meta = [], {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.refs += [a[k] for k in ("src", "href") if a.get(k)]
        if tag == "meta" and a.get("name"):
            self.meta[a["name"]] = a.get("content")


def test_page_is_private_and_its_files_exist():
    parser = _Parse()
    text = PAGE.read_text(encoding="utf-8")
    parser.feed(text)
    assert parser.meta["robots"] == "noindex, nofollow"
    assert parser.meta["referrer"] == "no-referrer"
    local = {r for r in parser.refs + re.findall(r"url\(([^)#]+)\)", text) if not re.match(r"(https?:|#|data:)", r)}
    assert local == {"../favicon.png", "../apple-touch-icon.png", "../bismillah.png"}
    for ref in local:
        assert (PAGE.parent / ref).resolve().is_file(), ref
    # nothing on the invitation links here: the family shares the address themselves
    assert "/family" not in (PAGE.parent.parent / "index.html").read_text(encoding="utf-8")
    toml = (REPO / "farhana-invitation" / "netlify.toml").read_text()
    assert 'for = "/family/*"' in toml and 'X-Robots-Tag = "noindex, nofollow"' in toml and 'Cache-Control = "no-store"' in toml


# --- opening it ------------------------------------------------------------------------
def test_locked_until_the_passcode(family):
    p, backend = family()
    page = p.open()
    assert page.is_visible("#lock") and page.is_hidden("#board")
    assert backend.requests == []  # nothing is asked for without a passcode
    unlock(page, "wrong")
    page.wait_for_function("document.getElementById('lockNote').textContent === 'That passcode didn’t work.'")
    assert page.is_hidden("#board") and page.locator(".wish").count() == 0
    unlock(page)
    page.wait_for_selector("#board:not([hidden]) .wish")
    assert page.is_hidden("#lock")
    assert backend.requests[-1] == ("GET", p.base.replace("family/", "api/wishes"), f"Bearer {PASS}")
    assert [e for e in p.errors if "401" not in e] == []  # the wrong passcode's 401 is expected


def test_shows_every_wish_with_counts(family):
    p, page, _ = opened(family)
    assert [page.text_content(s) for s in ("#nTotal", "#nYes", "#nNo")] == ["3", "1", "1"]
    cards = page.locator(".wish")
    assert cards.count() == 3
    first = cards.nth(0)
    assert first.locator(".who").text_content() == "Mr. Kamal Hossain"
    assert first.locator(".msg").inner_text() == "Barakallahu lakuma.\nSee you on the 28th, In shaa Allah!"
    assert first.locator(".badge").text_content() == "Joining, In shaa Allah"
    assert first.locator("time").text_content() == "17 Dec, 3:30 pm"  # Dhaka time
    assert first.locator(".via").text_content() == "Invited as Kamal Bhai"
    second = cards.nth(1)
    assert second.locator(".msg").text_content() == "আল্লাহ তোমাদের বরকত দিন। Mubarak!"
    assert second.locator(".badge").text_content() == "Can’t come"
    assert second.locator(".via").is_hidden()
    third = cards.nth(2)
    assert third.locator(".badge").is_hidden()  # didn't say
    # names and messages are shown as text, never run as HTML
    assert third.locator(".who").text_content() == "<img src=x onerror=window.hacked=1>"
    assert page.locator("#list img").count() == 0 and page.evaluate("window.hacked") is None
    assert p.errors == []


def test_filters(family):
    p, page, _ = opened(family)
    page.click(".chip[data-show=yes]")
    assert page.locator(".wish .who").all_text_contents() == ["Mr. Kamal Hossain"]
    page.click(".chip[data-show=no]")
    assert page.locator(".wish .who").all_text_contents() == ["Mrs. Nasrin Akter"]
    assert page.get_attribute(".chip[data-show=no]", "aria-pressed") == "true"
    page.click(".chip[data-show=all]")
    assert page.locator(".wish").count() == 3


def test_empty(family):
    p, backend = family()
    backend.wishes = []
    page = p.open()
    unlock(page)
    page.wait_for_selector("#empty:not([hidden])")
    assert page.text_content("#empty") == "No wishes yet. They’ll appear here as guests send them from the invitation."
    assert page.text_content("#nTotal") == "0"


def test_not_set_up_yet(family):
    p, backend = family()
    backend.status = 503
    page = p.open()
    unlock(page)
    page.wait_for_function("document.getElementById('lockNote').textContent === 'The family page isn’t set up yet.'")


def test_remembered_on_this_device_until_locked(family):
    p, page, backend = opened(family)
    page.reload()
    page.wait_for_selector("#board:not([hidden]) .wish")  # no passcode needed again
    page.click("#lockBtn")
    assert page.is_visible("#lock") and page.text_content("#lockNote") == "Locked on this device."
    assert page.locator(".wish").count() == 0
    page.reload()
    page.wait_for_timeout(300)
    assert page.is_visible("#lock") and page.is_hidden("#board")


def test_family_link_opens_it_elsewhere(family, make_page):
    p, page, _ = opened(family, permissions=["clipboard-read", "clipboard-write"])
    page.click("#linkBtn")
    link = page.evaluate("navigator.clipboard.readText()")
    assert link == p.base + "#key=" + PASS
    assert page.text_content("#toast") == "Family link copied. Share it only with family."
    other = make_page("family/", viewport=(1280, 800))
    FakeBackend(other.page)
    other.page.goto(link)
    other.page.wait_for_selector("#board:not([hidden]) .wish")
    assert other.page.url == p.base  # the key leaves the address bar
    # a stale link falls back to the passcode
    stale = make_page("family/")
    FakeBackend(stale.page)
    stale.page.goto(p.base + "#key=old")
    stale.page.wait_for_function("document.getElementById('lockNote').textContent.startsWith('That link didn’t work')")


def test_remove_a_wish(family):
    p, page, backend = opened(family)
    page.on("dialog", lambda d: d.accept() if d.message == "Remove the wish from Mrs. Nasrin Akter? This can’t be undone." else d.dismiss())
    page.locator(".wish", has_text="Nasrin").locator(".remove").click()
    page.wait_for_function("document.querySelectorAll('.wish').length === 2")
    method, url, auth = backend.requests[-1]
    assert method == "DELETE" and url.endswith("/api/wishes?id=2026-12-17T08-00-00-000Z-0000bbbb") and auth == f"Bearer {PASS}"
    assert page.text_content("#nNo") == "0"
    page.click("#refreshBtn")
    page.wait_for_function("document.getElementById('updated').textContent.startsWith('Updated')")
    assert "Mrs. Nasrin Akter" not in page.locator(".wish .who").all_text_contents()


def test_keeping_a_wish_when_asked(family):
    p, page, backend = opened(family)
    page.on("dialog", lambda d: d.dismiss())
    page.locator(".wish").first.locator(".remove").click()
    page.wait_for_timeout(300)
    assert page.locator(".wish").count() == 3
    assert all(m == "GET" for m, _, _ in backend.requests)


def test_download_as_a_spreadsheet(family):
    p, page, _ = opened(family)
    with page.expect_download() as info:
        page.click("#csvBtn")
    assert info.value.suggested_filename == "farhana-ishbat-wishes.csv"
    raw = open(info.value.path(), "rb").read()
    assert raw.startswith(b"\xef\xbb\xbf")  # so Excel reads the Bangla correctly
    text = raw.decode("utf-8-sig")
    rows = text.split("\r\n")
    assert rows[0] == '"Sent (Dhaka time)","Name","Will join","Dua or wish","Invited as"'
    assert rows[1] == '"17 Dec, 3:30 pm","Mr. Kamal Hossain","Joining, In shaa Allah","Barakallahu lakuma.\nSee you on the 28th, In shaa Allah!","Kamal Bhai"'
    assert '"আল্লাহ তোমাদের বরকত দিন। Mubarak!"' in text
    assert '"\'=HYPERLINK(""http://x"")"' in text  # never a live formula


@pytest.mark.parametrize("viewport", [(320, 568), (390, 844), (1280, 800)])
def test_layout_fits(family, viewport):
    p, page, _ = opened(family, viewport=viewport)
    w = viewport[0]
    assert page.evaluate("document.documentElement.scrollWidth") <= w
    for sel in ("#refreshBtn", "#csvBtn", "#linkBtn", "#lockBtn"):
        box = page.locator(sel).bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= w, sel
        assert page.locator(sel + " .label").is_visible(), "the tools keep their words"


def test_last_wish_clears_the_hosts_corner_badge(family):
    """Netlify's free-plan badge sits in the bottom corner (about 64px tall): the last Remove link stays clear of it."""
    p, page, _ = opened(family, viewport=(390, 844))
    page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
    last = page.locator(".wish").last.locator(".remove").bounding_box()
    assert last["y"] + last["height"] <= 844 - 70, last
