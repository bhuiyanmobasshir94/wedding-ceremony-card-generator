"""Farhana's web invitation (farhana-invitation/) in a real browser.

By default the folder is served locally. To check the deployed site instead:
    INVITATION_URL=https://farhana-farin.netlify.app/ pytest tests/test_farhana_invitation.py
"""
import functools
import http.server
import os
import re
import shutil
import threading
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

import pytest

from conftest import REPO

pytestmark = pytest.mark.e2e
sync_api = pytest.importorskip("playwright.sync_api")

SITE = REPO / "farhana-invitation"
LIVE_URL = "https://farhana-farin.netlify.app/"
START_UTC = datetime(2026, 12, 28, 13, 0, tzinfo=timezone.utc)  # 7:00 PM in Dhaka (UTC+6)
AYAH = "وَمِنْ آيَاتِهِ أَنْ خَلَقَ لَكُم مِّنْ أَنفُسِكُمْ أَزْوَاجًا لِّتَسْكُنُوا إِلَيْهَا وَجَعَلَ بَيْنَكُم مَّوَدَّةً وَرَحْمَةً"
DUA = "بَارَكَ اللَّهُ لَكُمَا وَبَارَكَ عَلَيْكُمَا وَجَمَعَ بَيْنَكُمَا فِي خَيْرٍ"


@pytest.fixture(scope="module")
def site_url():
    if os.environ.get("INVITATION_URL"):
        yield os.environ["INVITATION_URL"].rstrip("/") + "/"
        return
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    handler = functools.partial(Quiet, directory=str(SITE))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()


@pytest.fixture(scope="module")
def chrome():
    path = os.environ.get("CHROME_PATH") or shutil.which("google-chrome") or shutil.which("chromium")
    with sync_api.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(executable_path=path, args=["--no-sandbox"]) if path else pw.chromium.launch()
        except Exception as exc:
            pytest.skip(f"no browser for Playwright: {exc}")
        yield browser
        browser.close()


class Page:
    """A fresh browser page on the invitation, recording console errors and failed requests."""

    def __init__(self, chrome, url, viewport=(390, 844), **context_args):
        self.context = chrome.new_context(
            viewport={"width": viewport[0], "height": viewport[1]}, accept_downloads=True, **context_args
        )
        self.page = self.context.new_page()
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(f"pageerror: {e}"))
        self.page.on("console", lambda m: m.type == "error" and self.errors.append(f"console: {m.text}"))
        self.page.on(
            "requestfailed",
            lambda r: r.url.startswith(url.split("?")[0]) and self.errors.append(f"failed: {r.url} {r.failure}"),
        )
        self.base = url

    def open(self, query="", clock=None):
        if clock:
            self.page.clock.set_fixed_time(clock)
        self.page.goto(self.base + query)
        self.page.wait_for_load_state("load")
        return self.page

    def open_invitation(self):
        self.page.click("#openBtn", force=True)  # the seal "breathes", so it never holds still
        self.page.wait_for_function("!document.body.classList.contains('locked')", timeout=5000)
        return self.page

    def close(self):
        self.context.close()


@pytest.fixture
def make_page(chrome, site_url):
    pages = []

    def make(**kwargs):
        p = Page(chrome, site_url, **kwargs)
        pages.append(p)
        return p

    yield make
    for p in pages:
        p.close()


# --- files ---------------------------------------------------------------------
class _Refs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs, self.meta = [], {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        for key in ("src", "href"):
            if a.get(key):
                self.refs.append(a[key])
        if tag == "meta" and (a.get("property") or a.get("name")):
            self.meta[a.get("property") or a.get("name")] = a.get("content")


def parse_page():
    parser = _Refs()
    parser.feed((SITE / "index.html").read_text(encoding="utf-8"))
    css = re.findall(r"url\((?!data:)['\"]?([^)'\"]+)", (SITE / "index.html").read_text(encoding="utf-8"))
    return parser, css


def test_every_local_file_the_page_uses_exists():
    parser, css = parse_page()
    local = {
        r.split("#")[0]
        for r in parser.refs + css
        if not re.match(r"(https?:|mailto:|tel:|#|data:)", r) and r.split("#")[0]
    }
    assert local == {"favicon.png", "apple-touch-icon.png", "floral.jpg", "bismillah.png"}
    for name in local:
        assert (SITE / name).is_file(), name


def test_link_preview_tags():
    meta = parse_page()[0].meta
    assert meta["og:image"] == LIVE_URL + "og-image.jpg"
    assert meta["og:url"] == LIVE_URL
    assert meta["og:title"] == "Farhana & Ishbat · Wedding Reception"
    assert meta["twitter:card"] == "summary_large_image"
    from PIL import Image

    assert Image.open(SITE / "og-image.jpg").size == (1200, 630)
    assert Image.open(SITE / "apple-touch-icon.png").size == (180, 180)


def test_site_folder_holds_only_what_is_published():
    assert sorted(p.name for p in SITE.iterdir()) == [
        "apple-touch-icon.png", "bismillah.png", "favicon.png", "floral.jpg", "index.html", "og-image.jpg",
    ]


# --- opening -------------------------------------------------------------------
def test_loads_cleanly_and_opens(make_page):
    p = make_page()
    page = p.open()
    assert page.is_visible("#gate") and page.is_visible("#openBtn")
    assert page.evaluate("document.body.classList.contains('locked')")
    assert page.inner_text("#gateDear") == "Dear Family & Friends"
    p.open_invitation()
    assert "open" in page.get_attribute("#gate", "class")
    page.wait_for_selector("#gate", state="hidden", timeout=5000)
    assert "maps.google.com/maps?q=Senakunja" in page.get_attribute("#mapFrame", "src")
    page.wait_for_timeout(500)
    assert p.errors == []


def test_keyboard_opens_the_invitation(make_page):
    p = make_page()
    page = p.open()
    page.keyboard.press("Enter")
    page.wait_for_function("!document.body.classList.contains('locked')", timeout=5000)


def test_wording(make_page):
    p = make_page()
    page = p.open()
    p.open_invitation()
    card = page.inner_text(".card")
    assert card.index("Farhana Farin") < card.index("with") < card.index("Ishbat Mahmud")
    for text in ("In the name of Almighty Allah,", "Wedding Reception of", "28 DECEMBER 2026", "Senakunja, Dhaka Cantonment"):
        assert text.casefold() in card.casefold()
    body = page.inner_text("body")
    assert page.inner_text(".ayah").strip() == AYAH
    assert page.inner_text(".dua-ar").strip() == DUA
    for text in (
        "Surah Ar-Rum · 30:21",
        "Daughter of\nLate Mohammad Misbah Uddin\n& Shamsun Naher",
        "Son of\nMahmudul Malek\n& Elora Mahmud",
        "Monday, 28 December 2026",
        "7:00 PM",
        "Your presence and duas will make our joy complete.",
    ):
        assert text.casefold() in body.casefold(), text
    assert "blessings only" not in body.casefold()
    assert page.locator('[lang="ar"][dir="rtl"]').count() == 2


def test_rsvp_numbers_call_bangladesh(make_page):
    page = make_page().open()
    links = page.locator("#phones a")
    assert links.evaluate_all("els => els.map(a => [a.textContent.trim(), a.getAttribute('href')])") == [
        ["01978-834837", "tel:+8801978834837"],
        ["01633-579922", "tel:+8801633579922"],
    ]


# --- dates ---------------------------------------------------------------------
def test_countdown_before_the_reception(make_page):
    now = datetime(2026, 12, 17, 5, 29, 30, tzinfo=timezone.utc)
    page = make_page().open(clock=now)
    left = START_UTC - now  # 11 days, 7:30:30
    assert page.inner_text("#cD") == str(left.days)
    assert page.inner_text("#cH") == f"{left.seconds // 3600:02d}"
    assert page.inner_text("#cM") == f"{left.seconds % 3600 // 60:02d}"
    assert page.inner_text("#cS") == f"{left.seconds % 60:02d}"


@pytest.mark.parametrize(
    "when, title",
    [
        (datetime(2026, 12, 28, 13, 30, tzinfo=timezone.utc), "The celebration has begun"),
        (datetime(2026, 12, 29, 4, 0, tzinfo=timezone.utc), "Thank you for celebrating with us"),
    ],
)
def test_countdown_on_and_after_the_day(make_page, when, title):
    page = make_page().open(clock=when)
    assert page.inner_text("#countTitle") == title
    assert page.text_content("#countLabel") == "Alhamdulillah"  # (shown in capitals by CSS)
    assert not page.is_visible("#count")


def test_google_calendar_link(make_page):
    href = make_page().open().get_attribute("#gcalBtn", "href")
    assert href.startswith("https://calendar.google.com/calendar/render?action=TEMPLATE")
    assert "&dates=20261228T130000Z/20261228T160000Z" in href
    assert "Senakunja%2C%20Dhaka%20Cantonment%2C%20Dhaka" in href
    assert "Wedding%20Reception%20%C2%B7%20Farhana%20%26%20Ishbat" in href


def test_calendar_file(make_page):
    p = make_page()
    page = p.open()
    p.open_invitation()
    with page.expect_download() as info:
        page.click("#icsBtn")
    assert info.value.suggested_filename == "farhana-ishbat-reception.ics"
    text = Path(info.value.path()).read_bytes().decode("utf-8")  # keep the CRLF line ends
    lines = text.split("\r\n")
    assert lines[0] == "BEGIN:VCALENDAR" and lines[-1] == "END:VCALENDAR"
    for line in (
        "DTSTART:20261228T130000Z",
        "DTEND:20261228T160000Z",
        "SUMMARY:Wedding Reception · Farhana & Ishbat",
        "LOCATION:Senakunja\\, Dhaka Cantonment\\, Dhaka",
        "TRIGGER:-PT3H",
    ):
        assert line in lines, line


def test_directions_link(make_page):
    href = make_page().open().get_attribute("#mapBtn", "href")
    assert href == "https://www.google.com/maps/search/?api=1&query=Senakunja%2C%20Dhaka%20Cantonment%2C%20Dhaka"


# --- personal links, share, dua -------------------------------------------------
def test_personal_greeting(make_page):
    page = make_page().open("?to=Mr.%20%20Rahim%20Uddin%20")
    assert page.inner_text("#gateDear") == "Dear Mr. Rahim Uddin"
    assert page.inner_text("#cardDear") == "Dear Mr. Rahim Uddin"
    assert page.title() == "Mr. Rahim Uddin · Farhana & Ishbat · Wedding Reception"


def test_personal_greeting_is_text_not_html(make_page):
    page = make_page().open("?to=%3Cimg%20src%3Dx%20onerror%3Dwindow.hacked%3D1%3E")
    page.wait_for_timeout(300)
    assert page.inner_text("#gateDear") == "Dear <img src=x onerror=window.hacked=1>"
    assert page.evaluate("window.hacked") is None
    assert page.locator("#gate img, .card img").count() == 0


def test_share_copies_the_plain_link(make_page, site_url):
    p = make_page(permissions=["clipboard-read", "clipboard-write"])
    page = p.open("?to=Mr.%20Rahim%20Uddin")
    p.open_invitation()
    page.evaluate("delete navigator.share")  # desktop Chrome: no share sheet, so the link is copied
    page.click("#shareBtn")
    page.wait_for_selector("#toast.show")
    assert page.inner_text("#toast") == "Link copied"
    assert page.evaluate("navigator.clipboard.readText()") == site_url  # never the guest's personal link


def test_say_ameen(make_page):
    p = make_page()
    page = p.open()
    p.open_invitation()
    page.click("#ameenBtn")
    assert page.inner_text("#ameenThanks") == "Ameen. JazakAllahu khairan for your dua."
    assert page.locator(".spark").count() > 0


# --- motion, layout, no-JS -----------------------------------------------------
def test_petals_fall_when_opened(make_page):
    p = make_page()
    page = p.open()
    p.open_invitation()
    assert page.locator("#petals .petal").count() > 20


def test_reduced_motion_means_no_petals_and_everything_visible(make_page):
    p = make_page(reduced_motion="reduce")
    page = p.open()
    p.open_invitation()
    page.wait_for_timeout(600)
    assert page.locator("#petals .petal").count() == 0
    page.click("#ameenBtn")
    assert page.locator(".spark").count() == 0
    assert page.evaluate("getComputedStyle(document.querySelector('footer')).opacity") == "1"


@pytest.mark.parametrize("viewport", [(320, 568), (360, 640), (390, 844), (430, 932), (768, 1024), (1280, 800), (1920, 1080)])
def test_layout_fits(make_page, viewport):
    p = make_page(viewport=viewport)
    page = p.open("?to=Professor%20Dr.%20Mohammad%20Abdullah%20Al%20Mamun%20Chowdhury%20%26%20Family")
    page.evaluate("document.fonts.ready")
    w, h = viewport
    doors = page.locator(".doors").bounding_box()
    assert doors["x"] >= 0 and doors["x"] + doors["width"] <= w and doors["y"] + doors["height"] <= h, doors
    tap = page.locator(".tap").bounding_box()
    assert tap["y"] + tap["height"] <= h, "'Tap the seal' must be on screen"
    p.open_invitation()
    assert page.evaluate("document.documentElement.scrollWidth") <= w, "page scrolls sideways"
    card = page.locator(".card").bounding_box()
    for el in page.locator(".card-in > *").all():
        box = el.bounding_box()
        if box:
            assert card["x"] <= box["x"] and box["x"] + box["width"] <= card["x"] + card["width"] + 0.5
            assert card["y"] <= box["y"] and box["y"] + box["height"] <= card["y"] + card["height"] + 0.5
    assert page.locator(".card .name").first.evaluate("e => e.getClientRects().length") == 1


def test_without_javascript_the_invitation_still_shows(make_page):
    page = make_page(java_script_enabled=False).open()
    assert not page.is_visible("#gate")
    assert page.is_visible(".card")
    assert "Farhana Farin" in page.inner_text(".card")


@pytest.mark.parametrize("viewport", [(360, 640), (390, 844), (1280, 800)])
def test_footer_clears_the_hosts_corner_badge(make_page, viewport):
    """Netlify's free plan pins a ~44 px "Powered by Netlify" badge to the bottom-right corner."""
    p = make_page(viewport=viewport)
    page = p.open()
    p.open_invitation()
    page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
    page.wait_for_timeout(1300)  # let the footer finish fading in
    last = page.locator("footer .love").bounding_box()
    assert last["y"] + last["height"] <= viewport[1] - 64, last
