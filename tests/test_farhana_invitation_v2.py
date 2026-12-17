"""Farhana's web invitation, version 2 (farhana-invitation/v2/), in a real browser.

Most tests run with reduced motion so the opening finishes at once; the opening
sequence itself is tested at full length. Served locally by default; to check the
deployed site:  INVITATION_URL=https://farhana-farin.netlify.app/ pytest tests/test_farhana_invitation_v2.py
"""
import re
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs

import pytest

from conftest import REPO

pytestmark = pytest.mark.e2e
pytest.importorskip("playwright.sync_api")

SITE = REPO / "farhana-invitation"
PAGE = SITE / "v2" / "index.html"
LIVE_URL = "https://farhana-farin.netlify.app/"
START_UTC = datetime(2026, 12, 28, 13, 0, tzinfo=timezone.utc)  # 7:00 PM in Dhaka
AYAH = "وَمِنْ آيَاتِهِ أَنْ خَلَقَ لَكُم مِّنْ أَنفُسِكُمْ أَزْوَاجًا لِّتَسْكُنُوا إِلَيْهَا وَجَعَلَ بَيْنَكُم مَّوَدَّةً وَرَحْمَةً"
DUA = "بَارَكَ اللَّهُ لَكُمَا وَبَارَكَ عَلَيْكُمَا وَجَمَعَ بَيْنَكُمَا فِي خَيْرٍ"
MEMORIAL_DUA = "اللَّهُمَّ اغْفِرْ لَهُ وَارْحَمْهُ"


@pytest.fixture
def v2(make_page):
    """A reduced-motion page on version 2 (the opening completes immediately)."""

    def make(**kwargs):
        kwargs.setdefault("reduced_motion", "reduce")
        return make_page("v2/", **kwargs)

    return make


def opened(v2, query="", **kwargs):
    p = v2(**kwargs)
    page = p.open(query)
    p.open_invitation()
    return p, page


# --- files ----------------------------------------------------------------------
class _Parse(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs, self.meta, self.forms, self.fields = [], {}, [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.refs += [a[k] for k in ("src", "href") if a.get(k)]
        if tag == "meta" and (a.get("property") or a.get("name")):
            self.meta[a.get("property") or a.get("name")] = a.get("content")
        if tag == "form":
            self.forms.append(a)
        if tag in ("input", "textarea") and a.get("name"):
            self.fields.append(a["name"])


def parse():
    parser = _Parse()
    text = PAGE.read_text(encoding="utf-8")
    parser.feed(text)
    css = re.findall(r"url\((?!data:|#)['\"]?([^)'\"]+)", text)
    return parser, css


def test_every_local_file_it_uses_exists():
    parser, css = parse()
    local = {r for r in parser.refs + css if not re.match(r"(https?:|mailto:|tel:|#|data:)", r)}
    assert local == {"../favicon.png", "../apple-touch-icon.png", "../floral.jpg", "../bismillah.png"}
    for ref in local:
        assert (PAGE.parent / ref).resolve().is_file(), ref


def test_link_preview_tags():
    meta = parse()[0].meta
    assert meta["og:url"] == LIVE_URL + "v2/"
    assert meta["og:image"] == LIVE_URL + "og-image.jpg"
    assert meta["twitter:card"] == "summary_large_image"


def test_wishes_form_is_ready_for_netlify():
    parser = parse()[0]
    (form,) = parser.forms
    assert form["name"] == "wishes" and form["method"] == "POST"
    assert form["data-netlify"] == "true" and form["netlify-honeypot"] == "bot-field"
    for field in ("form-name", "subject", "invite_link_name", "bot-field", "name", "message", "attending"):
        assert field in parser.fields, field


# --- the opening ------------------------------------------------------------------
def test_full_opening_sequence(make_page):
    """press → open → through the doorway → fade → gone: one continuous movement of about four seconds."""
    p = make_page("v2/")
    page = p.open("?to=Mr.%20Rahim%20Uddin")
    page.wait_for_timeout(300)
    page.click("#openBtn", force=True)
    t0 = time.monotonic()
    seen = {}
    while time.monotonic() - t0 < 10 and "gone" not in seen:
        classes = page.evaluate("document.getElementById('gate').className").split()
        for c in classes:
            seen.setdefault(c, round(time.monotonic() - t0, 2))
        page.wait_for_timeout(40)
    order = ["s-press", "s-open", "s-push", "s-fade", "gone"]
    assert all(s in seen for s in order), seen
    times = [seen[s] for s in order]
    assert times == sorted(times), seen
    assert 0.2 <= seen["s-open"] - seen["s-press"] <= 0.7, "the seal gives a little before the doors move"
    assert 1.0 <= seen["s-push"] - seen["s-open"] <= 1.7, "the doors are well open before the view moves in"
    assert 3.5 <= seen["gone"] <= 6.0, f"the whole opening took {seen['gone']}s"
    assert not page.evaluate("document.body.classList.contains('locked')")
    assert page.is_hidden("#gate") and page.is_hidden("#skipBtn")
    assert page.locator("#petals .petal").count() > 10
    assert p.errors == []


LEFT_LEAF_TURN = "Math.round(new DOMMatrix(getComputedStyle(document.querySelector('.leaf.left')).transform).m13 * 1000)"


def test_doors_swing_inward_in_one_movement(make_page):
    p = make_page("v2/")
    page = p.open()
    frame = page.locator(".casing").bounding_box()
    page.click("#openBtn", force=True)
    page.wait_for_function("document.getElementById('gate').classList.contains('s-open')", timeout=4000)
    page.wait_for_timeout(900)
    early = page.evaluate(LEFT_LEAF_TURN)
    # the frame stays where it is while the doors move behind it
    assert page.locator(".casing").bounding_box() == frame
    page.wait_for_timeout(2200)
    late = page.evaluate(LEFT_LEAF_TURN)
    # m13 = -sin(angle): the left door turns away from the viewer, gathering speed then settling
    assert 0 > early > late, (early, late)
    assert late <= -900, f"door should end near 74°, m13={late / 1000}"
    # each half of the wax seal travels with its own door
    assert page.locator(".leaf.left .seal-half").count() == 1
    assert page.locator(".leaf.right .seal-half").count() == 1


@pytest.mark.parametrize("viewport", [(390, 844), (1280, 800)])
def test_view_lands_on_the_card(make_page, viewport):
    """The card seen through the doorway ends exactly where the real card settles."""
    p = make_page("v2/", viewport=viewport)
    page = p.open()
    page.click("#openBtn", force=True)
    page.wait_for_function("document.getElementById('gate').classList.contains('s-fade')", timeout=6000)
    page.wait_for_timeout(450)
    gx, gy, gw, cx, cy, cw = page.evaluate(
        """() => {
            const g = document.querySelector('.ghost-card').getBoundingClientRect();
            const card = document.getElementById('card');
            const c = card.getBoundingClientRect();
            const m = new DOMMatrixReadOnly(getComputedStyle(card).transform);
            return [g.left + g.width / 2, g.top + g.height / 2, g.width,
                    c.left + c.width / 2 - m.e, c.top + c.height / 2 - m.f, card.offsetWidth];
        }"""
    )
    assert abs(gx - cx) <= 3 and abs(gy - cy) <= 3 and abs(gw - cw) <= 3, (gx, gy, gw, cx, cy, cw)


def test_skip_finishes_the_opening_at_once(make_page):
    p = make_page("v2/")
    page = p.open()
    page.click("#openBtn", force=True)
    page.wait_for_selector("#skipBtn", state="visible")
    page.wait_for_timeout(1500)
    page.click("#skipBtn")
    page.wait_for_function("!document.body.classList.contains('locked')", timeout=1500)
    assert page.is_hidden("#gate") and page.is_hidden("#skipBtn")
    assert "arrive" in page.get_attribute("#card", "class")


def test_reduced_motion_opens_at_once_without_petals(v2):
    p = v2()
    page = p.open()
    t0 = time.monotonic()
    p.open_invitation()
    assert time.monotonic() - t0 < 2.5
    assert page.locator("#petals .petal").count() == 0
    page.click("#ameenBtn")
    assert page.locator(".spark").count() == 0
    assert page.evaluate("getComputedStyle(document.querySelector('footer')).opacity") == "1"
    assert p.errors == []


def test_keyboard_opens(v2):
    p = v2()
    page = p.open()
    page.keyboard.press("Enter")
    page.wait_for_function("!document.body.classList.contains('locked')", timeout=3000)


# --- content ------------------------------------------------------------------------
def test_wording(v2):
    p, page = opened(v2)
    card = page.inner_text(".card")
    assert card.index("Farhana Farin") < card.index("with") < card.index("Ishbat Mahmud")
    assert page.text_content(".ayah").strip() == AYAH
    assert page.inner_text(".dua-ar").strip() == DUA
    body = page.inner_text("body").casefold()
    for text in (
        "Surah Ar-Rum · 30:21",
        "Daughter of\nLate Mohammad Misbah Uddin\n& Shamsun Naher",
        "Son of\nMahmudul Malek\n& Elora Mahmud",
        "Monday, 28 December 2026",
        "7:00 PM",
        "Remembered with Love",
        "Your presence and duas will make our joy complete.",
        "We hope to see you there, In shaa Allah.",
    ):
        assert text.casefold() in body, text
    assert "blessings only" not in body
    assert page.locator(".ayah .w").count() == len(AYAH.split())


def test_rsvp_numbers(v2):
    page = v2().open()
    assert page.locator("#phones a").evaluate_all("els => els.map(a => [a.textContent.trim(), a.getAttribute('href')])") == [
        ["01978-834837", "tel:+8801978834837"],
        ["01633-579922", "tel:+8801633579922"],
    ]


def test_countdown(v2):
    now = datetime(2026, 12, 17, 5, 29, 30, tzinfo=timezone.utc)
    page = v2().open(clock=now)
    left = START_UTC - now
    assert [page.inner_text(s) for s in ("#cD", "#cH", "#cM", "#cS")] == [
        str(left.days), f"{left.seconds // 3600:02d}", f"{left.seconds % 3600 // 60:02d}", f"{left.seconds % 60:02d}",
    ]


@pytest.mark.parametrize(
    "when, title",
    [
        (datetime(2026, 12, 28, 13, 30, tzinfo=timezone.utc), "The celebration has begun"),
        (datetime(2026, 12, 29, 4, 0, tzinfo=timezone.utc), "Thank you for celebrating with us"),
    ],
)
def test_countdown_on_and_after_the_day(v2, when, title):
    page = v2().open(clock=when)
    assert page.inner_text("#countTitle") == title
    assert not page.is_visible("#count")


def test_calendar_and_map(v2):
    p, page = opened(v2)
    assert "&dates=20261228T130000Z/20261228T160000Z" in page.get_attribute("#gcalBtn", "href")
    assert page.get_attribute("#mapBtn", "href").endswith("query=Senakunja%2C%20Dhaka%20Cantonment%2C%20Dhaka")
    with page.expect_download() as info:
        page.click("#icsBtn")
    lines = Path(info.value.path()).read_bytes().decode("utf-8").split("\r\n")
    assert "DTSTART:20261228T130000Z" in lines and "LOCATION:Senakunja\\, Dhaka Cantonment\\, Dhaka" in lines


# --- the interactive moments ---------------------------------------------------------
def test_light_the_lanterns(v2):
    p, page = opened(v2)
    lanterns = page.locator(".lantern")
    assert lanterns.count() == 3
    for i in range(3):
        assert "all-lit" not in page.get_attribute("#night", "class")
        lanterns.nth(i).click(force=True)  # they sway
        assert lanterns.nth(i).get_attribute("aria-pressed") == "true"
    assert "all-lit" in page.get_attribute("#night", "class")
    assert page.inner_text("#litMsg") == "May Allah fill their home with light, love and mercy."
    assert page.is_hidden("#lanternHint")
    glow = page.locator(".lantern.l1 svg").evaluate("e => getComputedStyle(e).getPropertyValue('--glow').trim()")
    assert float(glow) > 0.5
    assert p.errors == []


def test_memorial_lamp(v2):
    p, page = opened(v2)
    assert "Farhana’s father is not with us on this day" in page.inner_text("#memText")
    assert "show" not in page.get_attribute("#memDua", "class")
    page.click("#memLamp")
    assert page.get_attribute("#memLamp", "aria-pressed") == "true"
    assert "show" in page.get_attribute("#memDua", "class")
    assert page.inner_text("#memDua .ar").strip() == MEMORIAL_DUA
    assert page.is_hidden("#memHint")


def test_memorial_can_be_switched_off(v2):
    p = v2()

    def without_memorial(route):
        response = route.fetch()
        body = response.text().replace("enabled: true,", "enabled: false,", 1)
        route.fulfill(response=response, body=body)

    p.page.route(re.compile(r".*/v2/(\?.*)?$"), without_memorial)
    page = p.open()
    p.open_invitation()
    assert page.locator("#memorial").count() == 0
    assert p.errors == []


def test_say_ameen(v2):
    p, page = opened(v2)
    page.click("#ameenBtn")
    assert page.inner_text("#ameenThanks") == "Ameen. JazakAllahu khairan for your dua."


def test_sound_toggle_is_remembered(v2):
    p = v2()
    page = p.open()
    assert page.get_attribute("#soundBtn", "aria-pressed") == "true"
    page.click("#soundBtn")
    assert page.get_attribute("#soundBtn", "aria-pressed") == "false"
    page.reload()
    assert page.get_attribute("#soundBtn", "aria-pressed") == "false"
    p.open_invitation()
    page.locator(".lantern").first.click(force=True)  # makes no sound now, and no error
    assert p.errors == []


# --- duas & wishes ----------------------------------------------------------------------
def capture_posts(page, status=200):
    posts = []

    def handle(route):
        if route.request.method == "POST":
            posts.append(route.request)
            route.fulfill(status=status, body="ok" if status == 200 else "error")
        else:
            route.continue_()

    page.route("**/*", handle)
    return posts


def test_send_a_dua(v2):
    p = v2()
    posts = capture_posts(p.page)
    page = p.open("?to=Mr.%20Rahim%20Uddin")
    p.open_invitation()
    assert page.input_value("#wName") == "Mr. Rahim Uddin"
    page.fill("#wMsg", "May Allah bless your marriage with love, mercy and barakah.")
    page.click("text=Yes, In shaa Allah")
    page.click("#sendBtn")
    page.wait_for_selector("#thanks.show")
    assert len(posts) == 1
    request = posts[0]
    assert request.url.rstrip("/") == p.base.split("/v2/")[0].rstrip("/")
    assert request.headers["content-type"] == "application/x-www-form-urlencoded"
    fields = parse_qs(request.post_data, keep_blank_values=True)
    assert fields["form-name"] == ["wishes"]  # once, even if Netlify injects its own
    assert fields["name"] == ["Mr. Rahim Uddin"]
    assert fields["message"] == ["May Allah bless your marriage with love, mercy and barakah."]
    assert fields["attending"] == ["Yes, In shaa Allah"]
    assert fields["invite_link_name"] == ["Mr. Rahim Uddin"]
    assert fields["bot-field"] == [""]
    assert page.is_hidden("#wishForm")
    assert page.inner_text("#thanksText") == "Mr. Rahim Uddin, your dua is on its way to Farhana & Ishbat."


def test_dua_needs_a_name_and_message(v2):
    p = v2()
    posts = capture_posts(p.page)
    page = p.open()
    p.open_invitation()
    page.evaluate("document.getElementById('wishForm').noValidate = true")  # test our own check
    page.fill("#wName", "   ")
    page.fill("#wMsg", "Mubarak!")
    page.click("#sendBtn")
    assert page.inner_text("#formStatus") == "Please write your name and a few words."
    assert posts == []


def test_dua_that_fails_to_send_can_be_retried(v2):
    p = v2()
    posts = capture_posts(p.page, status=500)
    page = p.open()
    p.open_invitation()
    page.fill("#wName", "Mrs. Nasrin Akter")
    page.fill("#wMsg", "Mubarak to you both.")
    page.click("#sendBtn")
    page.wait_for_function("document.getElementById('formStatus').textContent.startsWith('It didn’t send')")
    assert len(posts) == 1
    assert page.is_visible("#wishForm") and page.is_enabled("#sendBtn")
    assert page.is_hidden("#thanks")


# --- links, sharing, layout --------------------------------------------------------------
def test_personal_greeting_is_text_not_html(v2):
    page = v2().open("?to=%3Cimg%20src%3Dx%20onerror%3Dwindow.hacked%3D1%3E")
    page.wait_for_timeout(300)
    assert page.inner_text("#gateDear") == "Dear <img src=x onerror=window.hacked=1>"
    assert page.evaluate("window.hacked") is None
    assert page.locator("#gate img, .card img").count() == 0


def test_share_copies_the_plain_link(v2):
    p = v2(permissions=["clipboard-read", "clipboard-write"])
    page = p.open("?to=Mr.%20Rahim%20Uddin")
    p.open_invitation()
    page.evaluate("delete navigator.share")
    page.click("#shareBtn")
    page.wait_for_selector("#toast.show")
    assert page.evaluate("navigator.clipboard.readText()") == p.base  # .../v2/, without the guest's name


@pytest.mark.parametrize("viewport", [(320, 568), (360, 640), (390, 844), (430, 932), (768, 1024), (1280, 800), (1920, 1080)])
def test_layout_fits(v2, viewport):
    p = v2(viewport=viewport)
    page = p.open("?to=Professor%20Dr.%20Mohammad%20Abdullah%20Al%20Mamun%20Chowdhury%20%26%20Family")
    page.evaluate("document.fonts.ready")
    w, h = viewport
    doors = page.locator(".portal").bounding_box()
    assert doors["x"] >= 0 and doors["x"] + doors["width"] <= w and doors["y"] >= 0 and doors["y"] + doors["height"] <= h, doors
    assert page.locator(".tap").bounding_box()["y"] + 20 <= h
    for ctrl in ("#soundBtn",):
        box = page.locator(ctrl).bounding_box()
        assert box["x"] + box["width"] <= w and box["y"] >= 0
    p.open_invitation()
    assert page.evaluate("document.documentElement.scrollWidth") <= w, "page scrolls sideways"
    card = page.locator(".card").bounding_box()
    for el in page.locator(".card-in > *").all():
        box = el.bounding_box()
        if box:
            assert card["x"] <= box["x"] and box["x"] + box["width"] <= card["x"] + card["width"] + 0.5
            assert card["y"] <= box["y"] and box["y"] + box["height"] <= card["y"] + card["height"] + 0.5
    for name in page.locator(".card .name").all():
        assert name.evaluate("e => e.getClientRects().length") == 1
        assert name.evaluate("e => e.querySelector('.ink').getClientRects().length") == 1


@pytest.mark.parametrize("viewport", [(360, 640), (390, 844), (1280, 800)])
def test_footer_clears_the_hosts_corner_badge(v2, viewport):
    p, page = opened(v2, viewport=viewport)
    page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
    page.wait_for_timeout(300)
    last = page.locator("footer .love").bounding_box()
    assert last["y"] + last["height"] <= viewport[1] - 64, last


NOTHING_HIDDEN = """() => ({
  clipped: [...document.querySelectorAll('.ink')].filter(e => e.offsetParent && getComputedStyle(e).clipPath.includes('100%')).length,
  undrawn: [...document.querySelectorAll('.henna')].filter(e => getComputedStyle(e).strokeDashoffset !== '0px' && getComputedStyle(e).strokeDashoffset !== '0').length,
  faded: [...document.querySelectorAll('.card .fade, .reveal, .ayah .w')].filter(e => getComputedStyle(e).opacity !== '1').length,
})"""


def test_without_javascript_the_invitation_still_shows(v2):
    page = v2(java_script_enabled=False, reduced_motion="no-preference").open()
    assert not page.is_visible("#gate")
    assert page.is_visible(".card")
    assert "Farhana Farin" in page.inner_text(".card")
    page.wait_for_timeout(200)
    assert page.evaluate(NOTHING_HIDDEN) == {"clipped": 0, "undrawn": 0, "faded": 0}


def test_reduced_motion_hides_nothing(v2):
    p, page = opened(v2)
    page.wait_for_timeout(300)
    hidden = page.evaluate(NOTHING_HIDDEN)
    assert hidden["clipped"] == 0 and hidden["undrawn"] == 0, hidden
