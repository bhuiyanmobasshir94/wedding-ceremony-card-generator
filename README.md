# wedding-ceremony-card-generator

Streamlit apps that make personalized wedding invitation cards.

| App | What it makes |
| --- | --- |
| `groom-app.py`, `bride-app.py` | The original groom's and bride's side cards |
| `shyamal-app.py` | Shyamal & Tropa's cards (two templates) |
| `shyamal-invitation-app.py` | Shyamal & Tropa's web invitation (`shyamal-invitation/`) |
| `farhana-app.py` | Farhana Farin's wedding reception cards (bride's side) |
| `farhana-invitation/` | Farhana's web invitation, live at <https://farhana-farin.netlify.app> |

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

## Farhana's web invitation

`farhana-invitation/` is one self-contained page (plain HTML/CSS/JS, no build step) in the card's
watercolour theme, live at <https://farhana-farin.netlify.app>.

- **The opening:** a sealed doorway in a still ivory-and-gold arch frame. Tap the seal and it
  gives a little; the doors swing inward in one movement while the seal parts along the seam, and
  the view moves through the doorway onto the card. About 4 seconds, with a Skip button. A soft
  chime is made in the browser (no audio files), with a mute button that the browser remembers.
- **Then:** Surah Ar-Rum 30:21 word by word under a mihrab, a countdown in eight-pointed stars,
  the reception at dusk (crescent moon, three lanterns guests can light, calendar buttons, map),
  both families, a lamp lit in loving memory of the bride's late father and younger brother, the
  dua for newlyweds with "Say Ameen", a form to send a dua or wish, RSVP call buttons and Share.
- **One motion system:** the curves and lengths at the top of the stylesheet drive every
  animation: doors, petals, reveals, countdown, sparkles.
- **Personal links:** add `?to=` and a name, e.g.
  `https://farhana-farin.netlify.app/?to=Mr.%20Rahim%20Uddin`, and the page greets that guest by
  name. Without it, it says "Dear Family & Friends". Share always passes on the plain link.
- **Editing:** dates, venue, map search, RSVP numbers and the memorial text are in the `CONFIG`
  block near the bottom of `index.html` (set `memorial.enabled: false` to remove that section).
- **Old links:** there used to be a second version at `/v2/`. `_redirects` sends those links,
  including personal `?to=` links, to the invitation at the root.
- **Redeploying:** drag the `farhana-invitation` folder onto the project's Deploys page on Netlify,
  or run `npx netlify-cli deploy --prod --dir farhana-invitation --site farhana-farin`.
- **Duas & wishes:** the form uses Netlify Forms (form detection is on for the project). Messages
  appear under Forms → `wishes` on Netlify, with the guest's name, whether they'll come, and the
  name from their personal link. Netlify's spam filter is automatic, so check the Spam list now
  and then for genuine messages. Turn on email notifications under Forms → Submission
  notifications.
- **"Powered by Netlify" badge:** new free-plan projects show it. Turn it off under
  Project configuration → General → Powered by Netlify badge, if the plan allows it. The page
  leaves room for it at the bottom either way.

## Tests

```bash
pip install -r requirements-dev.txt
pytest                 # everything (about a minute)
pytest -m "not e2e"    # skip the browser tests
```

The browser tests start the app with `streamlit run` and use Playwright with Chrome if it's
installed (otherwise run `playwright install chromium`). They're skipped if Playwright isn't
available.

To run the invitation's tests against the live site instead of a local copy:

```bash
INVITATION_URL=https://farhana-farin.netlify.app/ pytest tests/test_farhana_invitation.py
```

(The tests catch the dua form's request in the browser, so they never post a real message. Run
against the live site, they also check that old `/v2/` links redirect to the invitation.)
