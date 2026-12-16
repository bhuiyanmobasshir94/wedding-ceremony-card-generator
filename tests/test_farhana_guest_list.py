"""Reading guest lists (Excel / CSV) and packing the cards into a zip."""
import io
import zipfile

import pytest
from PIL import Image

from helpers import make_xlsx


def read(farhana, data, column="Guest Name", filename="guests.xlsx"):
    return farhana.read_guest_list(data, filename, column)


# --- Excel -------------------------------------------------------------------
def test_simple_list(farhana):
    data = make_xlsx({"Sheet1": [["Guest Name", "Phone"], ["Mr. Rahim Uddin", "0171"], ["Mrs. Nasrin Akter", "0181"]]})
    guests = read(farhana, data)
    assert guests.names == ["Mr. Rahim Uddin", "Mrs. Nasrin Akter"]
    assert (guests.column, guests.sheet, guests.header_row) == ("Guest Name", "Sheet1", 1)
    assert guests.skipped == [] and guests.blank_rows == 0


@pytest.mark.parametrize("typed", ["Guest Name", "guest name", "  GUEST   NAME  ", "Guest\tName"])
def test_column_name_ignores_case_and_spaces(farhana, typed):
    data = make_xlsx({"Sheet1": [["guest  name"], ["Mr. Rahim Uddin"]]})
    assert read(farhana, data, column=typed).names == ["Mr. Rahim Uddin"]


def test_heading_below_a_title_and_not_in_the_first_column(farhana):
    data = make_xlsx(
        {
            "List": [
                ["Farhana's reception: guest list"],
                [],
                ["Serial", "Side", "Name", "Table"],
                [1, "Bride", "Mr. Rahim Uddin", 4],
                [2, "Bride", "Dr. Kamal Hossain", 5],
            ]
        }
    )
    guests = read(farhana, data, column="Name")
    assert guests.names == ["Mr. Rahim Uddin", "Dr. Kamal Hossain"]
    assert guests.header_row == 3


def test_column_on_a_later_sheet(farhana):
    data = make_xlsx({"Notes": [["Budget", "Amount"], ["Hall", 1000]], "Guests": [["Guest Name"], ["Mr. Rahim Uddin"]]})
    guests = read(farhana, data)
    assert guests.sheet == "Guests" and guests.names == ["Mr. Rahim Uddin"]


def test_cell_values_are_cleaned(farhana):
    data = make_xlsx({"S": [["Guest Name"], ["  Mr.   Rahim  Uddin "], [12345.0], [7], ["Ms. Zoë Ågren"]]})
    assert read(farhana, data).names == ["Mr. Rahim Uddin", "12345", "7", "Ms. Zoë Ågren"]


def test_blank_cells_between_names_are_counted_but_not_trailing_ones(farhana):
    data = make_xlsx({"S": [["Guest Name"], ["A. Rahman"], [None], [""], ["B. Karim"], [None], [None]]})
    guests = read(farhana, data)
    assert guests.names == ["A. Rahman", "B. Karim"] and guests.blank_rows == 2
    assert guests.rows == [2, 5]


def test_rows_that_cannot_get_a_card_are_reported(farhana):
    too_long = "Mr. " + "Abdullah " * 9  # 85 characters
    data = make_xlsx(
        {
            "S": [
                ["Guest Name"],
                ["Mr. Rahim Uddin"],  # row 2
                ["রহিম উদ্দিন"],  # row 3: Bangla letters
                ["mr. rahim   uddin"],  # row 4: same as row 2
                [too_long],  # row 5
                ["Guest Name"],  # row 6: heading repeated, silently ignored
                ["Dr. Kamal Hossain"],  # row 7
            ]
        }
    )
    guests = read(farhana, data)
    assert guests.names == ["Mr. Rahim Uddin", "Dr. Kamal Hossain"] and guests.rows == [2, 7]
    reasons = {row["Row"]: row["Reason"] for row in guests.skipped}
    assert set(reasons) == {3, 4, 5}
    assert reasons[3] == "Use English letters (the card's fonts can't draw Bangla letters)"
    assert reasons[4] == "Same name as row 2"
    assert "80 characters" in reasons[5]


def test_missing_column_lists_the_headings_found(farhana):
    data = make_xlsx({"S": [["Name", "Phone", "Table"], ["Mr. Rahim Uddin", "0171", 4]]})
    with pytest.raises(farhana.GuestListError) as error:
        read(farhana, data, column="Guest Name")
    message = str(error.value)
    assert "Guest Name" in message and "“Name”" in message and "“Phone”" in message


def test_column_with_no_names(farhana):
    with pytest.raises(farhana.GuestListError, match="No guest names found"):
        read(farhana, make_xlsx({"S": [["Guest Name"], [None]]}))


def test_formulas_without_saved_values_get_a_hint(farhana):
    # openpyxl writes formulas without their computed values, like a file made by a script
    data = make_xlsx({"S": [["First", "Guest Name"], ["Rahim", '=CONCAT("Mr. ", A2)']]})
    with pytest.raises(farhana.GuestListError, match="formulas"):
        read(farhana, data)


def test_only_unusable_names(farhana):
    with pytest.raises(farhana.GuestListError) as error:
        read(farhana, make_xlsx({"S": [["Guest Name"], ["রহিম"]]}))
    assert "formulas" not in str(error.value)


def test_empty_workbook(farhana):
    with pytest.raises(farhana.GuestListError, match="looks empty"):
        read(farhana, make_xlsx({"S": []}))


@pytest.mark.parametrize("column", ["", "   ", None])
def test_column_name_is_required(farhana, column):
    data = make_xlsx({"S": [["Guest Name"], ["Mr. Rahim Uddin"]]})
    with pytest.raises(farhana.GuestListError, match="enter the guest column name"):
        read(farhana, data, column=column)


def test_empty_upload(farhana):
    with pytest.raises(farhana.GuestListError, match="empty"):
        read(farhana, b"")


@pytest.mark.parametrize("filename", ["guests.xls", "guests.txt", "guests", None])
def test_unsupported_file_types(farhana, filename):
    with pytest.raises(farhana.GuestListError, match=r"\.xlsx"):
        read(farhana, b"Guest Name\nMr. Rahim Uddin\n", filename=filename)


@pytest.mark.parametrize("data", [b"not a spreadsheet at all", b"PK\x03\x04broken zip", b"\xd0\xcf\x11\xe0" + b"\0" * 600])
def test_unreadable_workbook(farhana, data):
    with pytest.raises(farhana.GuestListError, match="couldn't be opened"):
        read(farhana, data)


def test_uppercase_extension(farhana):
    data = make_xlsx({"S": [["Guest Name"], ["Mr. Rahim Uddin"]]})
    assert read(farhana, data, filename="GUESTS.XLSX").names == ["Mr. Rahim Uddin"]


# --- CSV ---------------------------------------------------------------------
def test_csv_with_bom_and_quoted_commas(farhana):
    data = '﻿Guest Name,Phone\n"Mr. Rahim Uddin, Jr.",0171\nMrs. Nasrin Akter,0181\n'.encode("utf-8")
    guests = read(farhana, data, filename="guests.csv")
    assert guests.names == ["Mr. Rahim Uddin, Jr.", "Mrs. Nasrin Akter"] and guests.sheet == ""


def test_csv_with_semicolons(farhana):
    data = "No;Guest Name;Table\n1;Mr. Rahim Uddin;4\n2;Dr. Kamal Hossain;5\n".encode("utf-8")
    assert read(farhana, data, filename="guests.csv").names == ["Mr. Rahim Uddin", "Dr. Kamal Hossain"]


def test_csv_single_column(farhana):
    data = b"Guest Name\nMr. Rahim Uddin\nDr. Kamal Hossain\n"
    assert read(farhana, data, filename="guests.csv").names == ["Mr. Rahim Uddin", "Dr. Kamal Hossain"]


def test_csv_saved_by_older_excel(farhana):
    data = "Guest Name\nMr. José Müller\n".encode("cp1252")
    assert read(farhana, data, filename="guests.csv").names == ["Mr. José Müller"]


def test_csv_with_bangla_names_in_utf8(farhana):
    data = "Guest Name\nরহিম\nMr. Rahim Uddin\n".encode("utf-8")
    guests = read(farhana, data, filename="guests.csv")
    assert guests.names == ["Mr. Rahim Uddin"] and guests.skipped[0]["Row"] == 2


# --- Zip ---------------------------------------------------------------------
def test_zip_entry_names_are_unique(farhana):
    names = ["Mr. Rahim", "Mr Rahim", "mr. rahim", "রহিম", "করিম"]
    entries = farhana.zip_entry_names(names, "png")
    assert entries == ["Mr._Rahim.png", "Mr_Rahim.png", "mr._rahim_2.png", "guest.png", "guest_2.png"]


@pytest.mark.parametrize("fmt, magic, kind", [("PNG", b"\x89PNG", "PNG"), ("JPEG", b"\xff\xd8\xff", "JPEG")])
def test_zip_of_cards(farhana, fmt, magic, kind):
    names = ["Mr. Rahim Uddin", "Mrs. Nasrin Akter", "Dr. Kamal Hossain"]
    calls = []
    data, count, failures = farhana.build_cards_zip(names, fmt, lambda i, total, name: calls.append((i, total, name)))
    assert (count, failures) == (3, [])
    assert calls == [(1, 3, names[0]), (2, 3, names[1]), (3, 3, names[2])]
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.testzip() is None
        ext = farhana.CARD_FORMATS[fmt]["ext"]
        assert archive.namelist() == [f"farhana_wedding_invitations/{farhana.safe_filename(n)}.{ext}" for n in names]
        for info in archive.infolist():
            blob = archive.read(info)
            assert blob.startswith(magic)
            image = Image.open(io.BytesIO(blob))
            assert (image.format, image.size) == (kind, (1600, 2200))


def test_one_failing_card_does_not_stop_the_batch(farhana, monkeypatch):
    real = farhana.generate_card

    def flaky(name):
        if name == "Broken Guest":
            raise RuntimeError("boom")
        return real(name)

    monkeypatch.setattr(farhana, "generate_card", flaky)
    data, count, failures = farhana.build_cards_zip(["Mr. Rahim Uddin", "Broken Guest", "Dr. Kamal Hossain"], "JPEG")
    assert count == 2
    assert failures == [{"Name": "Broken Guest", "Reason": "Couldn't draw this card (boom)"}]
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert len(archive.namelist()) == 2


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
def test_format_limits_keep_the_zip_manageable(farhana, fmt):
    spec = farhana.CARD_FORMATS[fmt]
    sizes = [len(farhana.encode_card(farhana.generate_card(n), fmt)) / 1e6 for n in ("Mr. Rahim Uddin", "Dr. Kamal Hossain")]
    per_card = max(sizes)
    assert per_card <= spec["mb_per_card"] * 1.1, f"{fmt} cards are {per_card:.2f} MB, caption says {spec['mb_per_card']}"
    assert per_card * spec["max_cards"] <= 210, "a full zip should stay near 200 MB (server memory)"
    assert farhana.format_caption(fmt) == f"About {spec['mb_per_card']:.1f} MB per card · up to {spec['max_cards']} guests per zip"
