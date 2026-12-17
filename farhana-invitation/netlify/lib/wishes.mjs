/*
 * The wishes backend: guests send a dua or wish, the bride's family reads them.
 *
 *   POST   /api/wishes          save a wish (from the invitation's form; JSON or a plain form post)
 *   GET    /api/wishes          every wish, newest first, with counts   (family passcode)
 *   DELETE /api/wishes?id=...   remove one wish, e.g. spam              (family passcode)
 *
 * The family passcode is sent as "Authorization: Bearer <passcode>" and compared with
 * the WISHES_PASSCODE environment variable. Without that variable, nothing can be read.
 *
 * This module has no Netlify imports, so it runs against any store with the
 * @netlify/blobs methods it uses (get, setJSON, list, delete). See
 * netlify/functions/wishes.mjs for the real one and tests/wishes.test.mjs for a fake.
 */
import { createHash, randomBytes, timingSafeEqual } from "node:crypto";

export const LIMITS = { name: 80, message: 1200, invite: 120, body: 16_000 };
export const POSTS_PER_HOUR = 12; // per visitor: plenty for a guest, little for a spammer
export const FAILED_PASSCODES_PER_HOUR = 10; // per visitor
const EARLIEST = Date.UTC(2026, 0, 1); // imported wishes can't claim to be older than this

const WISH_ID = /^\d{4}-\d\d-\d\dT\d\d-\d\d-\d\d-\d{3}Z-[0-9a-f]{8}$/;

/* ---------- small helpers ---------- */
function json(status, body, headers = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", ...headers },
  });
}

const escapeHtml = (s) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

// For a form posted without JavaScript: a small page in the invitation's colours.
function page(status, title, text) {
  const html = `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><title>${escapeHtml(title)} · Farhana &amp; Ishbat</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;box-sizing:border-box;background:#fbf0ec;color:#3b3131;font:17px/1.6 Lora,Georgia,serif;text-align:center}
h1{margin:0 0 8px;font:400 40px/1.2 "Great Vibes",cursive;color:#78283c}a{color:#78283c}</style></head>
<body><main><h1>${escapeHtml(title)}</h1><p>${escapeHtml(text)}</p><p><a href="/">Back to the invitation</a></p></main></body></html>`;
  return new Response(html, { status, headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" } });
}

// Plain text: no control characters or direction overrides, tidy spaces, NFC.
// Zero-width joiners stay, because Bengali and Arabic need them.
export function clean(value, { multiline = false } = {}) {
  if (typeof value !== "string") return "";
  let s = value.normalize("NFC").replace(/\r\n?/g, "\n");
  s = s.replace(/[\u0000-\u0009\u000B-\u001F\u007F\u202A-\u202E\u2066-\u2069]/g, (c) => (c === "\t" ? " " : ""));
  if (multiline) {
    s = s.replace(/[^\S\n]+/g, " ").replace(/ *\n */g, "\n").replace(/\n{3,}/g, "\n\n");
  } else {
    s = s.replace(/\s+/g, " ");
  }
  return s.trim();
}

export function attendingFrom(value) {
  const v = clean(value).toLowerCase();
  if (v === "yes" || v.startsWith("yes")) return "yes";
  if (v === "no" || v.startsWith("sadly") || v.startsWith("no")) return "no";
  return "";
}

const sha256 = (s) => createHash("sha256").update(s).digest();
const visitorKey = (ip) => sha256(`farhana-ishbat:${ip}`).toString("hex").slice(0, 20);

function passcodeFrom(req) {
  const header = req.headers.get("authorization") || "";
  const m = header.match(/^Bearer\s+(.+)$/i);
  return m ? m[1].trim() : "";
}

function passcodeMatches(given, passcode) {
  if (!given || !passcode) return false;
  return timingSafeEqual(sha256(given), sha256(passcode)); // equal-length digests: no timing hint
}

// Counts per visitor per hour, kept beside the wishes under rate/.
async function count(store, kind, ip, now) {
  if (!ip) return 0;
  const n = await store.get(`rate/${kind}/${Math.floor(now / 3_600_000)}/${visitorKey(ip)}`, { type: "json" });
  return typeof n === "number" ? n : 0;
}
async function bump(store, kind, ip, now) {
  if (!ip) return 0;
  const key = `rate/${kind}/${Math.floor(now / 3_600_000)}/${visitorKey(ip)}`;
  const n = (await count(store, kind, ip, now)) + 1;
  await store.setJSON(key, n);
  return n;
}

async function readFields(req) {
  const length = Number(req.headers.get("content-length") || 0);
  if (length > LIMITS.body) return { error: [413, "That message is too long."] };
  const type = (req.headers.get("content-type") || "").toLowerCase();
  const text = await req.text();
  if (text.length > LIMITS.body) return { error: [413, "That message is too long."] };
  try {
    if (type.includes("application/json")) {
      const data = JSON.parse(text || "{}");
      return { fields: data && typeof data === "object" && !Array.isArray(data) ? data : {} };
    }
    if (type.includes("application/x-www-form-urlencoded") || type === "") {
      return { fields: Object.fromEntries(new URLSearchParams(text)) };
    }
  } catch {
    return { error: [400, "That didn't come through properly. Please try again."] };
  }
  return { error: [415, "Please send the form as it is on the invitation."] };
}

/* ---------- the three requests ---------- */
async function addWish(req, { store, passcode, ip, now, newId }) {
  const wantsPage = /text\/html/.test(req.headers.get("accept") || "") && !/application\/json/.test(req.headers.get("accept") || "");
  const reply = (status, ok, text, extra = {}) =>
    wantsPage
      ? page(status, ok ? "JazakAllahu khairan" : "Sorry", text)
      : json(status, ok ? { ok: true, ...extra } : { ok: false, error: text });

  const { fields, error } = await readFields(req);
  if (error) return reply(error[0], false, error[1]);

  // A filled-in hidden field means a bot: thank it and keep nothing.
  if (clean(fields["bot-field"])) return reply(200, true, "Your dua is on its way to Farhana & Ishbat.");

  // The family may add a wish with its original time (e.g. one that came in some other way).
  const family = passcodeMatches(passcodeFrom(req), passcode);
  if (!family && (await bump(store, "post", ip, now)) > POSTS_PER_HOUR) {
    return reply(429, false, "You’ve sent several wishes already. Please try again a little later.");
  }

  const name = clean(fields.name);
  const message = clean(fields.message, { multiline: true });
  const invite = clean(fields.invite_link_name);
  if (!name || !message) return reply(400, false, "Please write your name and a few words.");
  if (name.length > LIMITS.name || message.length > LIMITS.message || invite.length > LIMITS.invite) {
    return reply(400, false, "That message is too long.");
  }

  let at = now;
  if (family && fields.at) {
    const t = Date.parse(fields.at);
    if (Number.isFinite(t) && t >= EARLIEST && t <= now) at = t;
  }
  const iso = new Date(at).toISOString();
  const id = `${iso.replace(/[:.]/g, "-")}-${newId()}`;
  const wish = { id, at: iso, name, message, attending: attendingFrom(fields.attending), invite };
  await store.setJSON(`wish/${id}`, wish);
  return reply(201, true, `${name}, your dua is on its way to Farhana & Ishbat.`, { id });
}

async function familyOnly(req, { store, passcode, ip, now }) {
  if (!passcode) return json(503, { ok: false, error: "The family page isn’t set up yet." });
  if ((await count(store, "passcode", ip, now)) >= FAILED_PASSCODES_PER_HOUR) {
    return json(429, { ok: false, error: "Too many tries. Please wait an hour and try again." });
  }
  if (!passcodeMatches(passcodeFrom(req), passcode)) {
    await bump(store, "passcode", ip, now);
    return json(401, { ok: false, error: "That passcode didn’t work." }, { "www-authenticate": 'Bearer realm="family"' });
  }
  return null;
}

async function listWishes(store) {
  const { blobs } = await store.list({ prefix: "wish/" });
  const wishes = [];
  for (let i = 0; i < blobs.length; i += 25) {
    const batch = await Promise.all(blobs.slice(i, i + 25).map((b) => store.get(b.key, { type: "json" })));
    wishes.push(...batch.filter(Boolean));
  }
  wishes.sort((a, b) => (a.at < b.at ? 1 : a.at > b.at ? -1 : 0));
  const counts = { total: wishes.length, yes: 0, no: 0, unsure: 0 };
  for (const w of wishes) counts[w.attending === "yes" ? "yes" : w.attending === "no" ? "no" : "unsure"]++;
  return json(200, { ok: true, wishes, counts });
}

async function removeWish(req, store) {
  const id = new URL(req.url).searchParams.get("id") || "";
  if (!WISH_ID.test(id)) return json(400, { ok: false, error: "No such wish." });
  await store.delete(`wish/${id}`);
  return json(200, { ok: true });
}

export async function handle(req, { store, passcode = "", ip = "", now = Date.now(), newId = () => randomBytes(4).toString("hex") }) {
  const ctx = { store, passcode, ip, now, newId };
  if (req.method === "POST") return addWish(req, ctx);
  if (req.method === "GET" || req.method === "DELETE") {
    const refused = await familyOnly(req, ctx);
    if (refused) return refused;
    return req.method === "GET" ? listWishes(store) : removeWish(req, store);
  }
  return json(405, { ok: false, error: "Not allowed." }, { allow: "GET, POST, DELETE" });
}
