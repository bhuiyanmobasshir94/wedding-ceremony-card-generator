"""Every app in the repo starts and makes a card (Streamlit's AppTest, no browser)."""
import pytest
from streamlit.testing.v1 import AppTest

from conftest import REPO

TIMEOUT = 180


def run(app):
    return AppTest.from_file(str(REPO / app), default_timeout=TIMEOUT).run()


def button(at, label):
    return next(b for b in at.button if b.label == label)


@pytest.mark.parametrize(
    "app", ["groom-app.py", "bride-app.py", "shyamal-app.py", "shyamal-invitation-app.py", "farhana-app.py"]
)
def test_app_starts(app):
    at = run(app)
    assert not at.exception


@pytest.mark.parametrize("app", ["groom-app.py", "bride-app.py"])
def test_original_apps_make_a_card(app):
    at = run(app)
    at.text_input[0].set_value("Mr. Rahim Uddin")
    button(at, "Generate Card").click()
    at.run()
    assert not at.exception
    assert len(at.get("imgs")) == 1


def test_shyamal_app_makes_both_templates():
    at = run("shyamal-app.py")
    for template in at.radio[0].options:
        at.text_input[0].set_value("Mr. Rahim Uddin")
        at.radio[0].set_value(template)
        button(at, "Generate Card").click()
        at.run()
        assert not at.exception
        assert at.session_state["card"]["template"] == template
        assert at.session_state["card"]["png"].startswith(b"\x89PNG")


# --- Farhana -----------------------------------------------------------------
def test_farhana_has_both_tabs():
    at = run("farhana-app.py")
    assert [t.label for t in at.tabs] == ["✉️ Single guest", "📋 Guest list (Excel)"]
    assert at.text_input(key="guest_column").value == "Guest Name"
    fmt = at.radio(key="batch_format")
    assert [o.split(" ·")[0] for o in fmt.options] == ["PNG", "JPEG"]  # options show their labels
    assert fmt.value == "PNG"


def test_farhana_single_card():
    at = run("farhana-app.py")
    at.text_input(key="guest_name").set_value("  Mr.   Rahim  Uddin ")
    button(at, "Generate Card").click()
    at.run()
    assert not at.exception and not at.warning
    card = at.session_state["card"]
    assert card["guest"] == "Mr. Rahim Uddin"
    assert card["png"].startswith(b"\x89PNG") and card["preview"].startswith(b"\xff\xd8")
    assert len(at.get("imgs")) == 1


@pytest.mark.parametrize(
    "name, warning",
    [("", "Please enter the guest name"), ("   ", "Please enter the guest name"), ("রহিম উদ্দিন", "English letters")],
)
def test_farhana_single_card_warnings(name, warning):
    at = run("farhana-app.py")
    at.text_input(key="guest_name").set_value(name)
    button(at, "Generate Card").click()
    at.run()
    assert not at.exception
    assert warning in at.warning[0].value
    assert "card" not in at.session_state


def test_farhana_guest_list_needs_a_file():
    at = run("farhana-app.py")
    button(at, "Generate All Cards").click()
    at.run()
    assert not at.exception
    assert "upload the guest list" in at.warning[0].value
    assert "batch" not in at.session_state


def test_farhana_single_card_survives_a_guest_list_attempt():
    at = run("farhana-app.py")
    at.text_input(key="guest_name").set_value("Mr. Rahim Uddin")
    button(at, "Generate Card").click()
    at.run()
    button(at, "Generate All Cards").click()
    at.run()
    assert not at.exception
    assert at.session_state["card"]["guest"] == "Mr. Rahim Uddin"
    assert len(at.get("imgs")) == 1
