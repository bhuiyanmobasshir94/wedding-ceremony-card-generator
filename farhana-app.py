import csv
import functools
import hashlib
import io
import os
import re
import zipfile
from dataclasses import dataclass, field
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
REGION = (150, 962)  # Bismillah centre .. RSVP line centre, in design units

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


def spaced_width(p, text, font, spacing):
    """Width of letter-spaced text, in design units."""
    return sum(p.textlength(ch, font) for ch in text) + spacing * (len(text) - 1)


def draw_spaced_text(p, center_x, y, text, font, fill, spacing):
    """Draw letter-spaced text centred on center_x; returns its total width."""
    widths = [p.textlength(ch, font) for ch in text]
    total_width = spaced_width(p, text, font, spacing)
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
            if box[2] - box[0] + 4 <= width_px or size < 8:  # + the mask's 2 px margins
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
    }


GREETING_FONT = "GreatVibes-Regular.ttf"
GREETING_MAX_WIDTH = 590


def char_wrap(p, text, font, max_width):
    """Wrap by characters (preferring the last space), for words too long to fit a line."""
    lines, current = [], ""
    for ch in text:
        if current and p.textlength(current + ch, font) > max_width:
            cut = current.rfind(" ")
            if cut > 0:
                lines.append(current[:cut])
                current = current[cut + 1 :] + ch
            else:
                lines.append(current)
                current = ch
        else:
            current += ch
    lines.append(current)
    return [line.strip() for line in lines if line.strip()]


def display_name(name):
    """Script capitals are hard to read in a row, so an ALL-CAPS name (common in
    typed guest lists) is set in title case: "MR. & MRS. RAHMAN" -> "Mr. & Mrs. Rahman"."""
    letters = [c for c in name if c.isalpha()]
    if len(letters) > 3 and all(c.isupper() for c in letters):
        return name.title()
    return name


def greeting_layout(p, guest_name):
    """Font, lines and line height for "Dear <guest>".

    Like Shyamal's cards: shrinks from 44 to 32 to stay on one line, then wraps.
    Unusual names (ALL CAPS, or one very long word) keep shrinking, down to 20,
    until they wrap to two lines, and are never drawn wider than the card."""
    greeting = f"Dear {display_name(guest_name)}"
    size = 44
    font = p.font(GREETING_FONT, size)
    while size > 32 and p.textlength(greeting, font) > GREETING_MAX_WIDTH:
        size -= 2
        font = p.font(GREETING_FONT, size)
    lines = wrap_text(p, greeting, font, GREETING_MAX_WIDTH)

    def fits(lines):
        return len(lines) <= 2 and all(p.textlength(line, font) <= GREETING_MAX_WIDTH for line in lines)

    while size > 20 and not fits(lines):
        size -= 2
        font = p.font(GREETING_FONT, size)
        lines = wrap_text(p, greeting, font, GREETING_MAX_WIDTH)
    if any(p.textlength(line, font) > GREETING_MAX_WIDTH for line in lines):
        lines = char_wrap(p, greeting, font, GREETING_MAX_WIDTH)
    line_height = 38 if size >= 32 else round(size * 1.25 + 6)
    return font, lines, line_height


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
        font, lines, line_height = greeting_layout(p, guest_name)
        y = draw_centered_lines(p, cx, y, lines, font, TEXT, line_height) + 14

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
    label_width = spaced_width(p, "RSVP", f["heading"], 2)
    numbers_width = p.textlength(rsvp_numbers, f["rsvp"])
    gap = 14
    start = cx - (label_width + gap + numbers_width) / 2
    draw_spaced_text(p, start + label_width / 2, y, "RSVP", f["heading"], HEADING, 2)
    p.text(start + label_width + gap, y, rsvp_numbers, f["rsvp"], TEXT, anchor="lm")
    return y


def generate_card(guest_name):
    card = card_base().copy()

    # Measure, then centre the whole block in the card's free area
    top, bottom = REGION
    height = compose(Painter(card, RENDER_SCALE, dry=True), guest_name, 0)
    y0 = top + (bottom - top - height) / 2
    compose(Painter(card, RENDER_SCALE), guest_name, y0)

    return card.resize((DESIGN_W * OUTPUT_SCALE, DESIGN_H * OUTPUT_SCALE), Image.LANCZOS)


# ---------------------------------------------------------------------------
# Guest names
# ---------------------------------------------------------------------------
# Lora and Great Vibes cover Latin script only (incl. accents); Bangla etc. would
# print as empty boxes, so such names are caught before generating.
ALLOWED_EXTRA = set("‘’“”–—·•")
MAX_NAME_CHARS = 80  # longer greetings no longer fit the card


def clean_name(raw):
    return " ".join(raw.split())


def unsupported_chars(name):
    return sorted({c for c in name if ord(c) > 0x24F and c not in ALLOWED_EXTRA})


SCRIPTS = [("Bangla", 0x0980, 0x09FF), ("Arabic", 0x0600, 0x06FF), ("Devanagari", 0x0900, 0x097F)]


def describe_unsupported(chars):
    """'Bangla letters' rather than a row of loose vowel signs; other symbols are listed."""
    for script, low, high in SCRIPTS:
        if any(low <= ord(c) <= high for c in chars):
            return f"{script} letters"
    return "these characters: " + " ".join(chars)


def md_escape(text):
    """Show user-supplied text literally in Streamlit's markdown messages."""
    return re.sub(r"([\\`*_{}\[\]()<>#+!|~$])", r"\\\1", str(text))


def safe_filename(name):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_") or "guest"


# ---------------------------------------------------------------------------
# Guest list (Excel / CSV) -> many cards in one zip
# ---------------------------------------------------------------------------
HEADER_SCAN_ROWS = 20  # the column heading may sit below a title or a few notes
ZIP_FOLDER = "farhana_wedding_invitations"

# A batch's zip stays in memory until it's downloaded, and serving the download
# briefly needs it again: measured server peaks were 1.17 GB for a 470 MB zip and
# 745 MB for 250 MB. Capping each zip near 200 MB keeps the peak under the 690 MB
# that Streamlit Community Cloud guarantees every app.
CARD_FORMATS = {
    "PNG": {
        "label": "PNG · best quality",
        "ext": "png",
        "save": {"format": "PNG", "compress_level": 6},
        "mb_per_card": 3.15,
        "max_cards": 60,
    },
    "JPEG": {
        "label": "JPEG · smaller files, same look",
        "ext": "jpg",
        "save": {"format": "JPEG", "quality": 92},  # side by side at 100%, no visible difference from PNG
        "mb_per_card": 0.65,
        "max_cards": 300,
    },
}


def format_caption(fmt):
    spec = CARD_FORMATS[fmt]
    return f"About {spec['mb_per_card']:.1f} MB per card · up to {spec['max_cards']} guests per zip"


class GuestListError(Exception):
    """A problem with the uploaded guest list, worded for the person using the app."""


@dataclass
class GuestList:
    names: list  # cleaned, drawable, unique (ignoring case), in sheet order
    rows: list  # 1-based row number of each name
    column: str  # the column heading as written in the file
    sheet: str  # sheet the column was found on ("" for CSV)
    header_row: int  # 1-based row number of the heading
    skipped: list = field(default_factory=list)  # {"Row", "Name", "Reason"} per row without a card
    blank_rows: int = 0  # empty cells between names


def normalize_header(value):
    """'  Guest   NAME ' -> 'guest name'."""
    return " ".join(str(value).split()).casefold()


def cell_text(value):
    """A spreadsheet cell as a clean one-line name ('' for empty cells)."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return clean_name(str(value))


def sheets_from_xlsx(data):
    """[(sheet title, rows)] for every worksheet; formulas give their saved values."""
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # requirements.txt installs it; this guards a bare environment
        raise GuestListError("Reading Excel files needs the openpyxl package (see requirements.txt).") from exc
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # corrupt, password-protected, or not really .xlsx
        raise GuestListError(
            "This file couldn't be opened as an Excel workbook. Please save it as .xlsx "
            "(Excel: File → Save As → Excel Workbook) and upload it again. "
            "Password-protected files can't be read."
        ) from exc
    try:
        return [(ws.title, [list(row) for row in ws.iter_rows(values_only=True)]) for ws in workbook.worksheets]
    finally:
        workbook.close()


def sheets_from_csv(data):
    """[("", rows)] for a CSV file, whatever its encoding and delimiter."""
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:  # a single column has no delimiter to find
        dialect = csv.excel
    return [("", list(csv.reader(io.StringIO(text), dialect)))]


def read_guest_list(data, filename, column):
    """Find `column` (by its heading, ignoring case and extra spaces) on any sheet
    of an .xlsx or .csv file and collect the guest names below it.
    Raises GuestListError with a message for the person using the app."""
    column = clean_name(column or "")
    if not column:
        raise GuestListError("Please enter the guest column name.")
    if not data:
        raise GuestListError("The uploaded file is empty.")
    extension = os.path.splitext(filename or "")[1].lower()
    if extension == ".xlsx":
        sheets = sheets_from_xlsx(data)
    elif extension == ".csv":
        sheets = sheets_from_csv(data)
    else:
        raise GuestListError("Please upload the guest list as an Excel (.xlsx) or CSV (.csv) file.")

    wanted = normalize_header(column)
    for sheet, rows in sheets:
        for r, row in enumerate(rows[:HEADER_SCAN_ROWS]):
            for c, value in enumerate(row):
                if value is not None and normalize_header(value) == wanted:
                    return collect_names(rows, r, c, str(value).strip(), sheet)

    headings = []
    for sheet, rows in sheets:
        first = next((row for row in rows[:HEADER_SCAN_ROWS] if any(cell_text(v) for v in row)), [])
        headings += [cell_text(v) for v in first if cell_text(v)]
    headings = list(dict.fromkeys(headings))[:15]
    found = ", ".join(f"“{h}”" for h in headings) if headings else "none (the file looks empty)"
    raise GuestListError(f"Couldn't find a column called “{column}”. Column headings in this file: {found}.")


def collect_names(rows, header_index, column_index, heading, sheet):
    names, name_rows, skipped, first_seen = [], [], [], {}
    blank_rows = pending_blanks = 0
    for row_number, row in enumerate(rows[header_index + 1 :], start=header_index + 2):
        name = cell_text(row[column_index] if column_index < len(row) else None)
        if not name:
            pending_blanks += 1
            continue
        blank_rows += pending_blanks  # count gaps between names, not empty rows at the end
        pending_blanks = 0
        if normalize_header(name) == normalize_header(heading):
            continue  # the heading repeated further down the sheet
        bad = unsupported_chars(name)
        key = name.casefold()
        if bad:
            reason = f"Use English letters (the card's fonts can't draw {describe_unsupported(bad)})"
        elif len(name) > MAX_NAME_CHARS:
            reason = f"Longer than {MAX_NAME_CHARS} characters, so it won't fit on the card"
        elif key in first_seen:
            reason = f"Same name as row {first_seen[key]}"
        else:
            first_seen[key] = row_number
            names.append(name)
            name_rows.append(row_number)
            continue
        skipped.append({"Row": row_number, "Name": name, "Reason": reason})

    if not names:
        hint = " If the names come from formulas, open the file in Excel and save it once, then upload it again."
        raise GuestListError(f"No guest names found under “{heading}”." + ("" if skipped else hint))
    return GuestList(names, name_rows, heading, sheet, header_index + 1, skipped, blank_rows)


def encode_card(card, fmt):
    buffer = io.BytesIO()
    card.save(buffer, **CARD_FORMATS[fmt]["save"])
    return buffer.getvalue()


def zip_entry_names(names, extension):
    """One file name per guest, unique even when two names clean to the same text."""
    used, entries = set(), []
    for name in names:
        base = safe_filename(name)
        entry, n = f"{base}.{extension}", 2
        while entry.casefold() in used:
            entry, n = f"{base}_{n}.{extension}", n + 1
        used.add(entry.casefold())
        entries.append(entry)
    return entries


def build_cards_zip(names, fmt, on_progress=None):
    """Every guest's card in one zip, in list order.
    Returns (zip bytes, number of cards, failures as {"Name", "Reason"})."""
    spec = CARD_FORMATS[fmt]
    buffer, failures, count = io.BytesIO(), [], 0
    # Images are already compressed, so they're stored rather than deflated again
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        for i, (name, entry) in enumerate(zip(names, zip_entry_names(names, spec["ext"])), start=1):
            if on_progress:
                on_progress(i, len(names), name)
            try:
                data = encode_card(generate_card(name), fmt)
            except Exception as exc:  # one bad card shouldn't cost the whole batch
                failures.append({"Name": name, "Reason": f"Couldn't draw this card ({exc})"})
                continue
            archive.writestr(f"{ZIP_FOLDER}/{entry}", data)
            count += 1
    return buffer.getvalue(), count, failures


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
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


def single_guest_tab():
    with st.form("card_form", border=False):
        guest_input = st.text_input(
            "Guest Name", placeholder="e.g. Mr. Rahim Uddin", max_chars=MAX_NAME_CHARS, key="guest_name"
        )
        submitted = st.form_submit_button("Generate Card", type="primary", use_container_width=True)

    if submitted:
        name = clean_name(guest_input)
        bad = unsupported_chars(name)
        if not name:
            st.warning("Please enter the guest name to generate a personalized card.")
        elif bad:
            st.warning(
                f"Please type the name in English letters. The card's fonts can't draw {describe_unsupported(bad)}."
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


def generate_batch(upload, column, fmt):
    """Read the guest list, draw every card into a zip, and keep it in the session."""
    data = upload.getvalue()
    key = (hashlib.sha256(data).hexdigest(), normalize_header(column), fmt)
    previous = st.session_state.get("batch")
    if previous and previous["key"] == key:
        return  # same file, column and format: the zip below is already up to date
    # A new request replaces the last result, even if it fails: no stale zip under an
    # error message, and the old zip's memory is freed before the next one is built.
    st.session_state.pop("batch", None)

    try:
        guests = read_guest_list(data, upload.name, column)
    except GuestListError as exc:
        st.error(md_escape(exc))
        return
    limit = CARD_FORMATS[fmt]["max_cards"]
    if len(guests.names) > limit:
        other = next(k for k in CARD_FORMATS if k != fmt)
        tip = (
            f" Choose {other} (up to {CARD_FORMATS[other]['max_cards']} cards) or split the list into smaller files."
            if CARD_FORMATS[other]["max_cards"] > limit
            else " Please split the list into smaller files."
        )
        st.error(f"This list has {len(guests.names)} guests, and a {fmt} batch can hold up to {limit} cards." + tip)
        return

    progress = st.progress(0.0, text="Preparing the cards...")

    def on_progress(i, total, name):
        progress.progress((i - 1) / total, text=f"Designing card {i} of {total}: {md_escape(name)}")

    zip_bytes, count, failures = build_cards_zip(guests.names, fmt, on_progress)
    row_of = dict(zip(guests.names, guests.rows))
    failures = [{"Row": row_of.get(f["Name"]), **f} for f in failures]
    progress.empty()
    if not count:
        st.error("None of the cards could be drawn. Please try again.")
        return

    first = guests.names[0]
    preview = render_card_files(first)[1]
    stem = os.path.splitext(upload.name)[0]
    st.session_state["batch"] = {
        "key": key,
        "zip": zip_bytes,
        "count": count,
        "fmt": fmt,
        "file_name": f"farhana_wedding_invitations_{safe_filename(stem)}_{count}_cards.zip",
        "source": upload.name,
        "column": guests.column,
        "sheet": guests.sheet,
        "skipped": sorted(guests.skipped + failures, key=lambda r: r["Row"] or 0),
        "blank_rows": guests.blank_rows,
        "preview": preview,
        "first": first,
    }


def guest_list_tab():
    st.markdown(
        "Upload the guest list and choose the column that holds the names. "
        "Each guest gets their own card, and you download them all in one zip file."
    )
    with st.form("batch_form", border=False):
        upload = st.file_uploader(
            "Guest list (Excel)",
            type=["xlsx", "csv"],
            key="guest_file",
            help="An Excel workbook (.xlsx) or a CSV file with one guest per row.",
        )
        column = st.text_input(
            "Guest column name",
            value="Guest Name",
            max_chars=100,
            key="guest_column",
            help="The heading of the column with the guest names, as written in the file. "
            "Capital letters and extra spaces don't matter.",
        )
        fmt = st.radio(
            "Card format",
            list(CARD_FORMATS),
            format_func=lambda k: CARD_FORMATS[k]["label"],
            captions=[format_caption(k) for k in CARD_FORMATS],
            key="batch_format",
        )
        submitted = st.form_submit_button("Generate All Cards", type="primary", use_container_width=True)

    if submitted:
        if upload is None:
            st.warning("Please upload the guest list (.xlsx or .csv) first.")
        else:
            generate_batch(upload, column, fmt)

    batch = st.session_state.get("batch")
    if not batch:
        return
    where = f"the “{md_escape(batch['column'])}” column"
    if batch["sheet"]:
        where += f" on sheet “{md_escape(batch['sheet'])}”"
    cards = "card is" if batch["count"] == 1 else "cards are"
    st.success(f"{batch['count']} {cards} ready: guest names from {where} of {md_escape(batch['source'])}.")
    st.download_button(
        f"⬇️ Download all {batch['count']} cards (ZIP)",
        batch["zip"],
        file_name=batch["file_name"],
        mime="application/zip",
        type="primary",
        use_container_width=True,
        key="download_zip",
    )
    if batch["blank_rows"]:
        cells = "cell was" if batch["blank_rows"] == 1 else "cells were"
        st.caption(f"{batch['blank_rows']} empty {cells} left out (between the names).")
    skipped = batch["skipped"]
    if skipped:
        rows = "row was" if len(skipped) == 1 else "rows were"
        with st.expander(f"⚠️ {len(skipped)} {rows} skipped: see why", expanded=True):
            st.dataframe(skipped, use_container_width=True, hide_index=True)
    st.image(batch["preview"], caption=f"First card: {batch['first']}", use_column_width=True)


st.title("💍 Farhana's Wedding Reception Card Generator")
st.markdown("Create a personalized card for one guest, or for your whole guest list at once.")

single_tab, list_tab = st.tabs(["✉️ Single guest", "📋 Guest list (Excel)"])
with single_tab:
    single_guest_tab()
with list_tab:
    guest_list_tab()

# Footer
st.markdown("---")
st.markdown("💕 Create beautiful personalized wedding invitation cards in seconds!")
