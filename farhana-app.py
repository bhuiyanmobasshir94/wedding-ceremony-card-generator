import functools
import io
import os
import re
from datetime import datetime

import numpy as np
import streamlit as st
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# Set page config
st.set_page_config(
    page_title="Farhana's Wedding Reception Card Generator",
    page_icon="💍",
    layout="centered",
)

# ---------------------------------------------------------------------------
# Wedding details (bride's side)
# ---------------------------------------------------------------------------
bride_name = "Farhana Farin"
bride_parents = "Daughter of Late Mohammad Misbah Uddin & Shamsun Naher"
groom_name = "Ishbat Mahmud"
groom_parents = "Son of Mahmudul Malek & Elora Mahmud"
bismillah_text = "بسم الله الرحمن الرحيم"  # fallback if bismillah.png is missing
bismillah_meaning = ["In the name of Almighty Allah,", "the most Gracious & the most Merciful"]
invitation = [  # set as two lines, broken after "presence"
    "We cordially request the pleasure of your gracious presence",
    "and blessings at the Wedding Reception of",
]
closing_note = "Your presence and duas will make our joy complete."
reception_date = datetime(2026, 12, 28)
reception_time = "7:00 PM"
venue_name = "Senakunja"
venue_address = "Dhaka Cantonment"
rsvp_numbers = "01978-834837, 01633-579922"
gift_note = "Blessings Only"

# ---------------------------------------------------------------------------
# Rendering setup
# ---------------------------------------------------------------------------
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DESIGN_W, DESIGN_H = 800, 1100  # layout grid, in design units
RENDER_SCALE = 4  # draw at 4x so text and ornaments are smooth after downsampling
OUTPUT_SCALE = 2  # final card is 1600 x 2200 px

# Same palette as the "Classic floral" template of shyamal-app.py
TEXT = (50, 50, 50)
HEADING = (120, 40, 60)  # deep rose: headings and names
ACCENT = (180, 150, 100)  # muted gold: frame, rules, star
REGION = (150, 982)  # Bismillah centre .. "Blessings Only" centre, in design units

BISMILLAH_WIDTH = 360  # width of the calligraphy, in design units

# Gold for the Bismillah, deep enough to read on the pale watercolour
GOLD_STOPS = [(0.0, (206, 162, 76)), (0.45, (170, 122, 44)), (0.62, (222, 184, 98)), (1.0, (132, 88, 30))]


def load_font(filename, size):
    """Load a bundled font, falling back the same way groom-app.py does."""
    try:
        return ImageFont.truetype(os.path.join(SCRIPT_DIR, filename), size)
    except IOError:
        try:
            return ImageFont.truetype("Times New Roman", size)
        except IOError:
            return ImageFont.load_default(size=size)


def ordinal(n):
    """28 -> '28th', 22 -> '22nd'."""
    if 11 <= n % 100 <= 13:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def format_event_date(date):
    """datetime(2026, 12, 28) -> ('Monday', '28th December 2026')."""
    return date.strftime("%A"), f"{ordinal(date.day)} {date.strftime('%B %Y')}"


class Painter:
    """Draws in 800 x 1100 design units onto a canvas scaled by `k`.
    With dry=True nothing is drawn: used to measure a layout before placing it."""

    def __init__(self, image, k, dry=False):
        self.image = image
        self.draw = ImageDraw.Draw(image)
        self.k = k
        self.dry = dry

    def s(self, value):
        return value * self.k

    def pt(self, x, y):
        return (x * self.k, y * self.k)

    def font(self, filename, size):
        return load_font(filename, round(size * self.k))

    def textlength(self, text, font):
        return self.draw.textlength(text, font=font) / self.k

    def text(self, x, y, text, font, fill, anchor="mm"):
        if self.dry:
            return
        self.draw.text(self.pt(x, y), text, font=font, fill=fill, anchor=anchor)

    def line(self, points, fill, width=1):
        if self.dry:
            return
        self.draw.line(
            [self.pt(x, y) for x, y in points],
            fill=fill,
            width=max(1, round(width * self.k)),
            joint="curve",
        )

    def polygon(self, points, fill=None, outline=None, width=1):
        if self.dry:
            return
        self.draw.polygon(
            [self.pt(x, y) for x, y in points],
            fill=fill,
            outline=outline,
            width=max(1, round(width * self.k)),
        )

    def rectangle(self, x0, y0, x1, y1, outline, width=1):
        if self.dry:
            return
        self.draw.rectangle(
            [self.pt(x0, y0), self.pt(x1, y1)],
            outline=outline,
            width=max(1, round(width * self.k)),
        )


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------
def wrap_text(p, text, font, max_width):
    """Wrap text into the fewest lines that fit max_width, with evenly balanced
    line lengths so no paragraph ends on a single stranded word."""
    words = text.split()

    def greedy(width):
        lines, current = [], ""
        for word in words:
            trial = f"{current} {word}".strip()
            if not current or p.textlength(trial, font) <= width:
                current = trial
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)
        return lines

    line_count = len(greedy(max_width))
    low, high = 1, max_width
    while low < high:
        mid = (low + high) // 2
        if len(greedy(mid)) <= line_count:
            high = mid
        else:
            low = mid + 1
    return greedy(low)


def draw_centered_lines(p, center_x, y, lines, font, fill, line_height):
    for line in lines:
        p.text(center_x, y, line, font, fill)
        y += line_height
    return y


def draw_spaced_text(p, center_x, y, text, font, fill, spacing):
    """Draw letter-spaced text centred on center_x; returns its total width."""
    widths = [p.textlength(ch, font) for ch in text]
    total_width = sum(widths) + spacing * (len(text) - 1)
    x = center_x - total_width / 2
    for ch, width in zip(text, widths):
        p.text(x, y, ch, font, fill, anchor="lm")
        x += width + spacing
    return total_width


@functools.lru_cache(maxsize=None)
def bismillah_mask(width_px):
    """The ﷽ calligraphy as an ink mask `width_px` wide.

    Pillow's FreeType can't rasterise Amiri's single ﷽ glyph ("raster overflow"),
    so bismillah.png holds that glyph pre-rendered (Amiri, OFL). If the file is
    missing, the phrase is set in plain Arabic letters instead."""
    try:
        ink = Image.open(os.path.join(SCRIPT_DIR, "bismillah.png")).getchannel("A")
        return ink.resize((width_px, round(ink.height * width_px / ink.width)), Image.LANCZOS)
    except FileNotFoundError:
        import arabic_reshaper
        from bidi.algorithm import get_display

        text = get_display(arabic_reshaper.reshape(bismillah_text))
        size = width_px // 6
        while True:  # BASIC layout: the text is already shaped and in visual order
            font = ImageFont.truetype(os.path.join(SCRIPT_DIR, "Amiri-Regular.ttf"), size, layout_engine=ImageFont.Layout.BASIC)
            box = font.getbbox(text)
            if box[2] - box[0] <= width_px or size < 8:
                break
            size -= 2
        mask = Image.new("L", (box[2] - box[0] + 4, box[3] - box[1] + 4), 0)
        ImageDraw.Draw(mask).text((2 - box[0], 2 - box[1]), text, font=font, fill=255)
        return mask


def draw_bismillah(p, x, y):
    """﷽ in gold, centred on (x, y): a faint warm shadow, then a vertical gold
    gradient through the ink."""
    if p.dry:
        return
    ink = bismillah_mask(round(p.s(BISMILLAH_WIDTH)))
    pad = round(p.s(6))
    width, height = ink.width + 2 * pad, ink.height + 2 * pad
    left, top = round(p.s(x) - width / 2), round(p.s(y) - height / 2)
    mask = Image.new("L", (width, height), 0)
    mask.paste(ink, (pad, pad))

    shadow = mask.filter(ImageFilter.GaussianBlur(p.s(1.2))).point(lambda v: v * 0.28)
    offset = round(p.s(0.8))
    p.image.paste((120, 70, 40), (left + offset, top + offset), shadow)

    t = np.linspace(0, 1, height)
    column = np.stack(
        [np.interp(t, [s for s, _ in GOLD_STOPS], [c[i] for _, c in GOLD_STOPS]) for i in range(3)],
        axis=1,
    )
    gradient = np.repeat(column[:, None, :], width, axis=1).astype("uint8")
    p.image.paste(Image.fromarray(gradient, "RGB"), (left, top), mask)


def draw_star_rule(p, cx, y):
    """Thin rule broken by an eight-pointed star (two overlapping squares)."""
    p.line([(cx - 140, y), (cx - 16, y)], ACCENT, 1)
    p.line([(cx + 16, y), (cx + 140, y)], ACCENT, 1)
    for side in (-1, 1):
        x = cx + side * 146
        p.polygon([(x, y - 3), (x + 3, y), (x, y + 3), (x - 3, y)], fill=ACCENT)
    r = 8
    square = [(cx - r * 0.72, y - r * 0.72), (cx + r * 0.72, y - r * 0.72), (cx + r * 0.72, y + r * 0.72), (cx - r * 0.72, y + r * 0.72)]
    diamond = [(cx, y - r), (cx + r, y), (cx, y + r), (cx - r, y)]
    p.polygon(square, fill=ACCENT)
    p.polygon(diamond, fill=ACCENT)


# ---------------------------------------------------------------------------
# Card
# ---------------------------------------------------------------------------
@functools.lru_cache(maxsize=1)
def card_base():
    """Watercolour background and frame: identical for every guest, so built once."""
    k = RENDER_SCALE
    size = (DESIGN_W * k, DESIGN_H * k)
    try:
        base = Image.open(os.path.join(SCRIPT_DIR, "floral_background.png")).convert("RGB").resize(size, Image.LANCZOS)
    except FileNotFoundError:
        base = Image.new("RGB", size, (248, 238, 236))
    Painter(base, k).rectangle(60, 60, DESIGN_W - 60, DESIGN_H - 60, outline=ACCENT, width=2)
    return base


@functools.lru_cache(maxsize=None)
def fonts(k):
    """All fonts used on the card, at render scale (loaded once)."""
    f = lambda name, size: load_font(name, round(size * k))  # noqa: E731
    return {
        "meaning": f("Lora-Italic.ttf", 20),
        "invite": f("Lora-Italic.ttf", 21),
        "names": f("GreatVibes-Regular.ttf", 58),
        "parents": f("Lora-Regular.ttf", 19),
        "with": f("Lora-Italic.ttf", 23),
        "closing": f("Lora-Italic.ttf", 20),
        "heading": f("Lora-Bold.ttf", 19),
        "detail": f("Lora-Regular.ttf", 21),
        "venue": f("Lora-Regular.ttf", 25),
        "rsvp": f("Lora-Regular.ttf", 20),
        "gift": f("GreatVibes-Regular.ttf", 34),
    }


def greeting_layout(p, guest_name):
    """Font and lines for "Dear <guest>": shrinks for long names, then wraps."""
    greeting = f"Dear {guest_name}"
    size = 44
    font = p.font("GreatVibes-Regular.ttf", size)
    while size > 32 and p.textlength(greeting, font) > 590:
        size -= 2
        font = p.font("GreatVibes-Regular.ttf", size)
    return font, wrap_text(p, greeting, font, 590)


def compose(p, guest_name, y):
    """Lay out every line of text from y downwards; returns the last line's y.
    Run once on a dry Painter to measure, then for real at the centred position."""
    f = fonts(p.k)
    cx = DESIGN_W / 2

    # ﷽  In the name of Almighty Allah ...
    draw_bismillah(p, cx, y)
    y += 50
    y = draw_centered_lines(p, cx, y, bismillah_meaning, f["meaning"], TEXT, 27) + 22

    if guest_name:
        font, lines = greeting_layout(p, guest_name)
        y = draw_centered_lines(p, cx, y, lines, font, TEXT, 38) + 14

    lines = invitation
    if max(p.textlength(line, f["invite"]) for line in lines) > 600:
        lines = wrap_text(p, " ".join(invitation), f["invite"], 600)
    y = draw_centered_lines(p, cx, y, lines, f["invite"], TEXT, 28) + 44

    # The bride's side is hosting, so the bride is named first
    for i, (name, parents) in enumerate(((bride_name, bride_parents), (groom_name, groom_parents))):
        p.text(cx, y, name, f["names"], HEADING)
        y += 44
        p.text(cx, y, parents, f["parents"], TEXT)
        if i == 0:
            y += 42
            p.text(cx, y, "with", f["with"], TEXT)
            y += 50
    y += 46

    lines = wrap_text(p, closing_note, f["closing"], 590)
    y = draw_centered_lines(p, cx, y, lines, f["closing"], TEXT, 28) + 8

    draw_star_rule(p, cx, y)
    y += 40

    # Reception (left) | Venue (right); the weekday comes from the date
    left_x, right_x = cx - 140, cx + 140
    day, date = format_event_date(reception_date)
    draw_spaced_text(p, left_x, y, "RECEPTION", f["heading"], HEADING, 2)
    draw_spaced_text(p, right_x, y, "VENUE", f["heading"], HEADING, 2)
    line_height = 28
    p.line([(cx, y - 8), (cx, y + 31 + line_height * 2 + 8)], ACCENT, 1)
    y += 31
    draw_centered_lines(p, left_x, y, [day, date, reception_time], f["detail"], TEXT, line_height)
    p.text(right_x, y + 4, venue_name, f["venue"], TEXT)
    p.text(right_x, y + 4 + 33, venue_address, f["detail"], TEXT)
    y += line_height * 2 + 44

    # RSVP 01978-834837, 01633-579922
    label_width = draw_spaced_text(p, -1000, y, "RSVP", f["heading"], HEADING, 2)  # measure only (off-card)
    numbers_width = p.textlength(rsvp_numbers, f["rsvp"])
    gap = 14
    start = cx - (label_width + gap + numbers_width) / 2
    draw_spaced_text(p, start + label_width / 2, y, "RSVP", f["heading"], HEADING, 2)
    p.text(start + label_width + gap, y, rsvp_numbers, f["rsvp"], TEXT, anchor="lm")
    y += 44

    p.text(cx, y, gift_note, f["gift"], HEADING)
    return y


def generate_card(guest_name):
    card = card_base().copy()

    # Measure, then centre the whole block in the card's free area
    top, bottom = REGION
    height = compose(Painter(card, RENDER_SCALE, dry=True), guest_name, 0)
    y0 = top + max(0, (bottom - top - height) / 2)
    compose(Painter(card, RENDER_SCALE), guest_name, y0)

    return card.resize((DESIGN_W * OUTPUT_SCALE, DESIGN_H * OUTPUT_SCALE), Image.LANCZOS)


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
# Lora and Great Vibes cover Latin script only (incl. accents); Bangla etc. would
# print as empty boxes, so such names are caught before generating.
ALLOWED_EXTRA = set("‘’“”–—·•")


def clean_name(raw):
    return " ".join(raw.split())


def unsupported_chars(name):
    return sorted({c for c in name if ord(c) > 0x24F and c not in ALLOWED_EXTRA})


def safe_filename(name):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_") or "guest"


@st.cache_data(show_spinner=False, max_entries=16)
def render_card_files(guest_name):
    """Card as a full-size PNG (download) and a light JPEG (on-screen preview).
    Cached, so regenerating a name or re-running after a download is instant."""
    card = generate_card(guest_name)
    png = io.BytesIO()
    card.save(png, format="PNG", compress_level=6)
    preview = io.BytesIO()
    card.resize((800, 1100), Image.LANCZOS).save(preview, format="JPEG", quality=88)
    return png.getvalue(), preview.getvalue()


st.title("💍 Farhana's Wedding Reception Card Generator")
st.markdown("Type a guest's name and download a personalized card.")

with st.form("card_form", border=False):
    guest_input = st.text_input("Guest Name", placeholder="e.g. Mr. Rahim Uddin", max_chars=80)
    submitted = st.form_submit_button("Generate Card", type="primary", use_container_width=True)

if submitted:
    name = clean_name(guest_input)
    bad = unsupported_chars(name)
    if not name:
        st.warning("Please enter the guest name to generate a personalized card.")
    elif bad:
        st.warning(
            "Please type the name in English letters. The card's fonts can't draw: "
            + " ".join(bad)
        )
    else:
        with st.spinner("Designing the card..."):
            png, preview = render_card_files(name)
        st.session_state["card"] = {"guest": name, "png": png, "preview": preview}

card = st.session_state.get("card")
if card:
    st.download_button(
        "⬇️ Download PNG",
        card["png"],
        file_name=f"farhana_wedding_invitation_{safe_filename(card['guest'])}.png",
        mime="image/png",
        type="primary",
        use_container_width=True,
        key="download_png",
    )
    st.image(card["preview"], caption=card["guest"], use_column_width=True)

# Footer
st.markdown("---")
st.markdown("💕 Create beautiful personalized wedding invitation cards in seconds!")
