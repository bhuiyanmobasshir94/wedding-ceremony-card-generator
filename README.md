# wedding-ceremony-card-generator

Streamlit apps that make personalized wedding invitation cards.

| App | What it makes |
| --- | --- |
| `groom-app.py`, `bride-app.py` | The original groom's and bride's side cards |
| `shyamal-app.py` | Shyamal & Tropa's cards (two templates) |
| `shyamal-invitation-app.py` | Shyamal & Tropa's web invitation (`shyamal-invitation/`) |
| `farhana-app.py` | Farhana Farin's wedding reception cards (bride's side) |
| `farhana-invitation/` | Farhana's web invitation, live at <https://farhana-farin.netlify.app>, with a tiny backend for the duas & wishes |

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

`farhana-invitation/` is the Netlify project for the invitation, live at
<https://farhana-farin.netlify.app>:

| Path | What it is |
|---|---|
| `site/index.html` | The invitation: one self-contained page (plain HTML/CSS/JS) in the card's watercolour theme |
| `site/family/index.html` | The family's private page for reading the duas & wishes |
| `netlify/functions/wishes.mjs` | The backend at `/api/wishes`, storing wishes in Netlify Blobs |
| `netlify/lib/wishes.mjs` | The backend's logic (no Netlify imports, so it's easy to test) |
| `tests/wishes.test.mjs` | The backend's tests (`npm test`, or `node --test tests/*.test.mjs`) |
| `netlify.toml`, `package.json` | Publishes `site/`, bundles the function with `@netlify/blobs` |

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
  block near the bottom of `site/index.html` (set `memorial.enabled: false` to remove that section).
- **Old links:** there used to be a second version at `/v2/`. `_redirects` sends those links,
  including personal `?to=` links, to the invitation at the root.
- **Redeploying:** from inside `farhana-invitation/`, run
  `npx netlify-cli deploy --prod --site farhana-farin`. Netlify installs `@netlify/blobs` and
  bundles the function. (Dragging the folder onto Netlify's Deploys page would publish the pages
  but not the backend.)
- **Duas & wishes:** the form posts to `/api/wishes`, which keeps each wish in Netlify Blobs (a
  store called `wishes`) with the guest's name, their words, whether they'll come, the name from
  their personal link and the time. It works without JavaScript too. A hidden field catches bots,
  and one visitor can send at most 12 wishes an hour.
- **The family's page:** <https://farhana-farin.netlify.app/family/> lists every wish, newest first,
  with counts and filters (joining / can't come). Family members can remove spam, download a
  spreadsheet (CSV), and copy a private family link that opens the page without typing the
  passcode. The page remembers the passcode on that device until someone taps Lock. Nothing on
  the invitation links to it, and it's never indexed or cached.
- **The passcode** is the `WISHES_PASSCODE` environment variable on the Netlify project (Project
  configuration → Environment variables). Change it there and redeploy, and every saved passcode
  and family link stops working. Without it, nobody can read the wishes. After 10 wrong tries in
  an hour, that visitor has to wait. The backend can also take an earlier wish with its original
  time, if the request carries the passcode (that's how the first three test wishes from the old
  Netlify Forms setup were brought across).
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
INVITATION_URL=https://farhana-farin.netlify.app/ pytest tests/test_farhana_invitation.py tests/test_farhana_family_page.py
```

(The browser tests answer `/api/wishes` themselves, so they never post, read or remove a real
wish. Run against the live site, they also check that old `/v2/` links redirect to the
invitation.) `tests/test_farhana_wishes_backend.py` runs the backend's own Node tests if Node.js
is installed.
