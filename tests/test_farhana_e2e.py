"""Farhana's app in a real browser: upload a guest list, generate, download, open the zip.

Starts `streamlit run farhana-app.py` on a free port and drives it with Playwright.
Skipped when Playwright or a browser isn't available."""
import io
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import zipfile

import pytest
from PIL import Image

from conftest import REPO
from helpers import make_xlsx

pytestmark = pytest.mark.e2e
sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

LIST_TAB = "📋 Guest list (Excel)"
SINGLE_TAB = "✉️ Single guest"
GENERATE_TIMEOUT = 240_000  # ms; a batch draws every card before the download appears


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server():
    port = free_port()
    log = open(REPO / "tests" / ".streamlit-e2e.log", "w")
    proc = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run", str(REPO / "farhana-app.py"),
         "--server.port", str(port), "--server.headless", "true", "--server.fileWatcherType", "none",
         "--browser.gatherUsageStats", "false"],
        cwd=REPO, stdout=log, stderr=subprocess.STDOUT,
    )
    url = f"http://127.0.0.1:{port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # localhost: never via a proxy
    deadline = time.time() + 60
    while True:
        try:
            if opener.open(f"{url}/_stcore/health", timeout=2).read() == b"ok":
                break
        except OSError:
            pass
        if proc.poll() is not None or time.time() > deadline:
            proc.kill()
            pytest.fail("Streamlit server didn't start; see tests/.streamlit-e2e.log")
        time.sleep(0.5)
    yield url
    proc.terminate()
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
    log.close()


@pytest.fixture(scope="module")
def browser():
    chrome = os.environ.get("CHROME_PATH") or shutil.which("google-chrome") or shutil.which("chromium")
    with sync_api.sync_playwright() as pw:
        try:
            if chrome:
                b = pw.chromium.launch(executable_path=chrome, args=["--no-sandbox"])
            else:
                b = pw.chromium.launch()
        except Exception as exc:  # no browser installed
            pytest.skip(f"no browser for Playwright: {exc}")
        yield b
        b.close()


@pytest.fixture
def page(server, browser):
    context = browser.new_context(accept_downloads=True, viewport={"width": 1100, "height": 1400})
    page = context.new_page()
    page.goto(server)
    page.get_by_text("Farhana's Wedding Reception Card Generator").wait_for(timeout=60_000)
    yield page
    context.close()


def open_list_tab(page):
    page.get_by_role("tab", name=LIST_TAB).click()


def upload(page, path):
    page.locator('[data-testid="stFileUploader"] input[type="file"]').set_input_files(str(path))
    page.get_by_text(path.name, exact=True).wait_for()


def submit_list(page, column=None, fmt=None):
    if column is not None:
        page.get_by_label("Guest column name").fill(column)
    if fmt:
        page.get_by_text(fmt, exact=False).first.click()
    page.get_by_role("button", name="Generate All Cards").click()


def wait_for_download_button(page, name, timeout=GENERATE_TIMEOUT):
    """Wait for the download button, but stop early, with the app's message, if the
    app shows an error, a warning or an exception instead."""
    button = page.get_by_role("button", name=name)
    problem = page.locator('[data-testid="stException"]').or_(
        page.locator('[data-testid="stAlert"]').filter(has_not_text="ready")
    )
    button.or_(problem).first.wait_for(timeout=timeout)
    if button.count() == 0:
        pytest.fail("the app showed: " + " | ".join(problem.all_inner_texts()))
    return button


def download(page, button):
    with page.expect_download(timeout=60_000) as info:
        button.click()
    return open(info.value.path(), "rb").read(), info.value.suggested_filename


def selected_tab(page):
    return page.locator('[role="tab"][aria-selected="true"]').inner_text().strip()


def test_guest_list_to_zip_of_jpegs(page, tmp_path):
    path = tmp_path / "Farhana guests.xlsx"
    path.write_bytes(make_xlsx({
        "Notes": [["Budget"], [1000]],
        "Guests": [
            ["Farhana's reception"], [],
            ["SL", "Name", "Phone"],
            [1, "Mr. Rahim Uddin", "0171"],
            [2, "MRS. NASRIN AKTER & FAMILY", "0181"],
            [3, "রহিম উদ্দিন", "0191"],
            [4, "mr. rahim uddin", "0171"],
            [5, "Professor Dr. Mohammad Abdullah Al Mamun Chowdhury & Family", "0161"],
        ],
    }))
    open_list_tab(page)
    upload(page, path)
    submit_list(page, column="name", fmt="JPEG · smaller files, same look")

    button = wait_for_download_button(page, "Download all 3 cards (ZIP)")
    page.get_by_text("3 cards are ready").wait_for()
    page.get_by_text("“Name” column on sheet “Guests”", exact=False).wait_for()
    page.get_by_text("2 rows were skipped", exact=False).wait_for()
    # st.dataframe paints its cells on a canvas; their text sits in hidden grid cells
    cells = page.locator('[role="gridcell"]')
    cells.filter(has_text="the card's fonts can't draw Bangla letters").first.wait_for(state="attached")
    cells.filter(has_text="Same name as row 4").first.wait_for(state="attached")
    page.get_by_text("First card: Mr. Rahim Uddin").wait_for()

    data, filename = download(page, button)
    assert filename == "farhana_wedding_invitations_Farhana_guests_3_cards.zip"
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.namelist() == [
            "farhana_wedding_invitations/Mr._Rahim_Uddin.jpg",
            "farhana_wedding_invitations/MRS._NASRIN_AKTER_FAMILY.jpg",  # file names keep the list's spelling
            "farhana_wedding_invitations/Professor_Dr._Mohammad_Abdullah_Al_Mamun_Chowdhury_Family.jpg",
        ]
        for name in archive.namelist():
            image = Image.open(io.BytesIO(archive.read(name)))
            assert (image.format, image.size) == ("JPEG", (1600, 2200))

    # Downloading reruns the app: the tab, the results and the button must all stay put
    page.wait_for_timeout(1500)
    assert selected_tab(page) == LIST_TAB
    again, _ = download(page, page.get_by_role("button", name="Download all 3 cards (ZIP)"))
    assert again == data


def test_csv_to_zip_of_pngs(page, tmp_path):
    path = tmp_path / "guests.csv"
    path.write_text("Guest Name\nMr. Rahim Uddin\nDr. Kamal Hossain\n", encoding="utf-8")
    open_list_tab(page)
    upload(page, path)
    submit_list(page)  # default column "Guest Name", default format PNG

    button = wait_for_download_button(page, "Download all 2 cards (ZIP)")
    assert page.get_by_text("skipped", exact=False).count() == 0
    data, _ = download(page, button)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        assert names == ["farhana_wedding_invitations/Mr._Rahim_Uddin.png", "farhana_wedding_invitations/Dr._Kamal_Hossain.png"]
        for name in names:
            image = Image.open(io.BytesIO(archive.read(name)))
            assert (image.format, image.size) == ("PNG", (1600, 2200))


def test_wrong_column_name_shows_the_columns(page, tmp_path):
    path = tmp_path / "guests.xlsx"
    path.write_bytes(make_xlsx({"Sheet1": [["Name", "Phone"], ["Mr. Rahim Uddin", "0171"]]}))
    open_list_tab(page)
    upload(page, path)
    submit_list(page, column="Guest Name")
    page.get_by_text("Couldn't find a column called “Guest Name”", exact=False).wait_for(timeout=30_000)
    page.get_by_text("“Name”, “Phone”", exact=False).wait_for()
    assert page.get_by_role("button", name=re.compile("Download all")).count() == 0


def test_too_many_pngs_suggests_jpeg(page, tmp_path):
    path = tmp_path / "big.xlsx"
    path.write_bytes(make_xlsx({"S": [["Guest Name"]] + [[f"Guest Number {i}"] for i in range(1, 62)]}))
    open_list_tab(page)
    page.get_by_text("up to 60 guests per zip", exact=False).wait_for()  # the limits show before uploading
    page.get_by_text("up to 300 guests per zip", exact=False).wait_for()
    upload(page, path)
    submit_list(page)
    page.get_by_text("This list has 61 guests, and a PNG batch can hold up to 60 cards", exact=False).wait_for(timeout=30_000)
    page.get_by_text("Choose JPEG (up to 300 cards)", exact=False).wait_for()
    assert page.get_by_role("button", name=re.compile("Download all")).count() == 0


def test_single_guest_still_works(page):
    assert selected_tab(page) == SINGLE_TAB
    page.get_by_label("Guest Name", exact=True).fill("Mr. Rahim Uddin")
    page.get_by_role("button", name="Generate Card", exact=True).click()
    button = wait_for_download_button(page, "Download PNG", timeout=60_000)
    data, filename = download(page, button)
    assert filename == "farhana_wedding_invitation_Mr._Rahim_Uddin.png"
    image = Image.open(io.BytesIO(data))
    assert (image.format, image.size) == ("PNG", (1600, 2200))
    page.wait_for_timeout(1500)
    assert page.get_by_role("button", name="Download PNG").count() == 1  # still there after the rerun


def test_a_failed_request_clears_the_last_result(page, tmp_path):
    path = tmp_path / "guest_list_final.xlsx"  # underscores must show as written, not as italics
    path.write_bytes(make_xlsx({"S": [["Guest Name"], ["Mr. Rahim Uddin"], [None], [None], ["Dr. Kamal Hossain"]]}))
    open_list_tab(page)
    upload(page, path)
    submit_list(page, fmt="JPEG · smaller files, same look")
    wait_for_download_button(page, "Download all 2 cards (ZIP)")
    page.get_by_text("of guest_list_final.xlsx.", exact=False).wait_for()
    page.get_by_text("2 empty cells were left out (between the names).").wait_for()

    submit_list(page, column="Phone Number")
    page.get_by_text("Couldn't find a column called “Phone Number”", exact=False).wait_for(timeout=30_000)
    # Streamlit can show the error a moment before it clears the previous run's output
    expect(page.get_by_role("button", name=re.compile("Download all"))).to_have_count(0, timeout=10_000)
    expect(page.get_by_text("cards are ready", exact=False)).to_have_count(0, timeout=10_000)
