"""The card itself: wording, order, layout limits and the Bismillah."""
import shutil
from datetime import datetime

import numpy as np
import pytest
from PIL import Image, ImageChops

from conftest import REPO


def record(farhana, guest):
    """Lay the card out without drawing; return every text line drawn, the
    Bismillah calls, and the block height."""
    texts, bismillah = [], []

    class Recorder(farhana.Painter):
        def text(self, x, y, text, font, fill, anchor="mm"):
            texts.append(text)

    original = farhana.draw_bismillah
    farhana.draw_bismillah = lambda p, x, y: bismillah.append((x, y))
    try:
        height = farhana.compose(Recorder(Image.new("RGB", (8, 8)), farhana.RENDER_SCALE, dry=True), guest, 0)
    finally:
        farhana.draw_bismillah = original
    return texts, bismillah, height


def test_card_has_every_detail_in_order(farhana):
    texts, bismillah, _ = record(farhana, "Mr. Rahim Uddin")
    joined = "".join(texts)  # letter-spaced headings are drawn one character at a time
    expected = [
        "In the name of Almighty Allah,",
        "the most Gracious & the most Merciful",
        "Dear Mr. Rahim Uddin",
        "We cordially request the pleasure of your gracious presence",
        "and blessings at the Wedding Reception of",
        "Farhana Farin",
        "Daughter of Late Mohammad Misbah Uddin & Shamsun Naher",
        "with",
        "Ishbat Mahmud",
        "Son of Mahmudul Malek & Elora Mahmud",
        "Your presence and duas will make our joy complete.",
        "Monday",
        "28th December 2026",
        "7:00 PM",
        "Senakunja",
        "Dhaka Cantonment",
        "01978-834837, 01633-579922",
    ]
    positions = [texts.index(line) for line in expected]
    assert positions == sorted(positions), "lines are out of order"
    for heading in ("RECEPTION", "VENUE", "RSVP"):
        assert heading in joined
    assert len(bismillah) == 1 and bismillah[0][1] == 0, "Bismillah should open the card"


def test_removed_and_foreign_wording_is_gone(farhana):
    joined = " ".join(record(farhana, "Mr. Rahim Uddin")[0])
    for gone in ("Blessings Only", "SHREE", "GANESHAYA", "Shyamal", "Tropa", "01711-194052"):
        assert gone.casefold() not in joined.casefold()


def test_no_greeting_without_a_name(farhana):
    texts = record(farhana, "")[0]
    assert not any(t.startswith("Dear") for t in texts)


@pytest.mark.parametrize(
    "day, expected",
    [(1, "1st"), (2, "2nd"), (3, "3rd"), (4, "4th"), (11, "11th"), (12, "12th"), (13, "13th"),
     (21, "21st"), (22, "22nd"), (23, "23rd"), (28, "28th"), (101, "101st"), (111, "111th")],
)
def test_ordinal(farhana, day, expected):
    assert farhana.ordinal(day) == expected


def test_reception_date(farhana):
    assert farhana.format_event_date(datetime(2026, 12, 28)) == ("Monday", "28th December 2026")
    assert farhana.format_event_date(farhana.reception_date) == ("Monday", "28th December 2026")


@pytest.mark.parametrize(
    "name",
    [
        "Mr. Rahim Uddin",
        "Professor Dr. Mohammad Abdullah Al Mamun Chowdhury & Family",
        "Professor Dr. Mohammad Abdullah Al Mamun Chowdhury & Family, Gulshan-2, Dhaka 1"[:80],
        "MRS. WAHIDA MOMTAZ WAHAB & MR. MOHAMMAD WASIM WAHAB & FAMILY MEMBERS OF MIRPUR"[:80],
        "Mohammadabdullahalmamunchowdhuryandfamilyofgulshantwodhakaonetwoonetwomoretext"[:80],
        "Mm" * 40,
    ],
)
def test_long_names_fit_the_card(farhana, name):
    painter = farhana.Painter(Image.new("RGB", (8, 8)), farhana.RENDER_SCALE, dry=True)
    font, lines, _ = farhana.greeting_layout(painter, name)
    assert all(painter.textlength(line, font) <= farhana.GREETING_MAX_WIDTH + 0.5 for line in lines)
    height = record(farhana, name)[2]
    top, bottom = farhana.REGION
    assert height <= bottom - top, f"text block ({height:.0f}) taller than the space ({bottom - top})"


def test_everyday_names_keep_shyamals_sizes(farhana):
    painter = farhana.Painter(Image.new("RGB", (8, 8)), farhana.RENDER_SCALE, dry=True)
    font, lines, line_height = farhana.greeting_layout(painter, "Mr. Rahim Uddin")
    assert (font.size, len(lines), line_height) == (44 * farhana.RENDER_SCALE, 1, 38)
    font, lines, line_height = farhana.greeting_layout(
        painter, "Professor Dr. Mohammad Abdullah Al Mamun Chowdhury & Family"
    )
    assert (font.size, len(lines), line_height) == (32 * farhana.RENDER_SCALE, 2, 38)


@pytest.mark.parametrize(
    "raw, shown",
    [
        ("MR. & MRS. RAHMAN", "Mr. & Mrs. Rahman"),
        ("DR. A.K.M. FAZLUL HAQUE", "Dr. A.K.M. Fazlul Haque"),
        ("Mr. A.K.M. Rahman", "Mr. A.K.M. Rahman"),  # mixed case is left alone
        ("ABC", "ABC"),  # too short to tell
        ("Mr. Rahim Uddin", "Mr. Rahim Uddin"),
    ],
)
def test_all_caps_names_are_shown_in_title_case(farhana, raw, shown):
    assert farhana.display_name(raw) == shown


def test_card_image(farhana):
    card = farhana.generate_card("Mr. Rahim Uddin")
    assert card.size == (1600, 2200) and card.mode == "RGB"


def test_cards_differ_only_where_the_text_is(farhana):
    a = farhana.generate_card("Mr. Rahim Uddin")
    b = farhana.generate_card("Mrs. Nasrin Akter")
    box = ImageChops.difference(a, b).getbbox()
    assert box is not None, "the guest name should change the card"
    left, top, right, bottom = box
    assert left >= 2 * 60 and right <= 2 * (800 - 60), "changes should stay inside the frame"


def bismillah_centre(farhana, guest):
    height = record(farhana, guest)[2]
    top, bottom = farhana.REGION
    return top + (bottom - top - height) / 2  # design units; the card is drawn at 2x


def test_bismillah_is_painted_in_gold(farhana):
    card = farhana.generate_card("Mr. Rahim Uddin")
    y = bismillah_centre(farhana, "Mr. Rahim Uddin") * 2
    half_w = farhana.BISMILLAH_WIDTH  # (width / 2) at 2x
    area = card.crop((int(800 - half_w), int(y - 40), int(800 + half_w), int(y + 40)))
    r, g, b = (np.asarray(area, dtype=float)[..., i] for i in range(3))
    gold = int(((r > 120) & (b < 120) & (r - b > 60) & (g > 0.55 * r) & (g < 0.9 * r)).sum())
    assert gold > 2000, f"only {gold} gold pixels where the Bismillah should be"


def test_bismillah_falls_back_to_arabic_text(farhana, tmp_path, monkeypatch):
    shutil.copy(REPO / "Amiri-Regular.ttf", tmp_path)  # fonts but no bismillah.png
    monkeypatch.setattr(farhana, "SCRIPT_DIR", str(tmp_path))
    farhana.bismillah_mask.cache_clear()
    try:
        mask = farhana.bismillah_mask(1440)
        assert mask.mode == "L" and mask.width <= 1440 and mask.getbbox() is not None
    finally:
        farhana.bismillah_mask.cache_clear()


def test_bismillah_image_is_shipped(farhana):
    farhana.bismillah_mask.cache_clear()
    image = Image.open(REPO / "bismillah.png")
    assert image.mode == "RGBA" and image.width > 2000
    mask = farhana.bismillah_mask(1440)
    assert mask.width == 1440 and mask.getbbox() is not None


@pytest.mark.parametrize(
    "raw, clean", [("  Mr.   Rahim\tUddin \n", "Mr. Rahim Uddin"), ("", ""), ("   ", "")]
)
def test_clean_name(farhana, raw, clean):
    assert farhana.clean_name(raw) == clean


@pytest.mark.parametrize(
    "name, described",
    [("রহিম উদ্দিন", "Bangla letters"), ("محمد", "Arabic letters"), ("राम", "Devanagari letters"), ("Mr. ☺ Smile", "these characters: ☺")],
)
def test_unsupported_letters_are_described(farhana, name, described):
    assert farhana.describe_unsupported(farhana.unsupported_chars(name)) == described


def test_unsupported_chars(farhana):
    assert farhana.unsupported_chars("রহিম উদ্দিন")
    assert farhana.unsupported_chars("محمد")
    for fine in ("José Müller", "Mr. O’Neil & Family", "Rahim – Uddin", "Ms. Zoë Ågren"):
        assert farhana.unsupported_chars(fine) == []


@pytest.mark.parametrize(
    "name, file_name",
    [
        ("Mr. Rahim Uddin", "Mr._Rahim_Uddin"),
        ("রহিম", "guest"),
        ("../../etc/passwd", ".._.._etc_passwd"),
        ("A\\B/C:D*E?F", "A_B_C_D_E_F"),
    ],
)
def test_safe_filename(farhana, name, file_name):
    result = farhana.safe_filename(name)
    assert result == file_name and "/" not in result and "\\" not in result


@pytest.mark.parametrize(
    "text, escaped",
    [
        ("guest_list_final.xlsx", r"guest\_list\_final.xlsx"),
        ("Mr. *Star* [VIP]", r"Mr. \*Star\* \[VIP\]"),
        ("Pay $5 & $6", r"Pay \$5 & \$6"),  # $...$ would render as maths
        ("Mr. Rahim Uddin", "Mr. Rahim Uddin"),
    ],
)
def test_md_escape(farhana, text, escaped):
    assert farhana.md_escape(text) == escaped
