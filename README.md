# wedding-ceremony-card-generator

Streamlit apps that make personalized wedding invitation cards.

| App | What it makes |
| --- | --- |
| `groom-app.py`, `bride-app.py` | The original groom's and bride's side cards |
| `shyamal-app.py` | Shyamal & Tropa's cards (two templates) |
| `shyamal-invitation-app.py` | Shyamal & Tropa's web invitation (`shyamal-invitation/`) |
| `farhana-app.py` | Farhana Farin's wedding reception cards (bride's side) |

## Farhana's card generator

- **Single guest:** type a name and download the card as a PNG.
- **Guest list (Excel):** upload an `.xlsx` (or `.csv`) file, type the heading of the column
  that holds the guest names, and download every card in one zip. The heading can be on any
  sheet and below a title row; capital letters and extra spaces don't matter. Blank cells are
  ignored, and repeated names, names longer than 80 characters and names that aren't in English
  letters are listed as skipped, with the reason.
- Each zip holds up to 60 PNG cards (about 3 MB each) or 300 JPEG cards (about 0.7 MB each),
  which keeps the app within Streamlit Community Cloud's memory. Split longer lists into
  several files.

Deploy on Streamlit Community Cloud with `farhana-app.py` as the main file and Python 3.12
(Advanced settings).

## Tests

```bash
pip install -r requirements-dev.txt
pytest                 # everything (about a minute)
pytest -m "not e2e"    # skip the browser tests
```

The browser tests start the app with `streamlit run` and use Playwright with Chrome if it's
installed (otherwise run `playwright install chromium`). They're skipped if Playwright isn't
available.
