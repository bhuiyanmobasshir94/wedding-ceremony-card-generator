// The wishes backend, against an in-memory store with the @netlify/blobs methods it uses.
// Run: node --test tests/*.test.mjs   (from farhana-invitation/; no packages needed)
import assert from "node:assert/strict";
import { test } from "node:test";
import { FAILED_PASSCODES_PER_HOUR, POSTS_PER_HOUR, clean, handle } from "../netlify/lib/wishes.mjs";

class MemoryStore {
  constructor() {
    this.data = new Map();
  }
  async get(key, { type } = {}) {
    if (!this.data.has(key)) return null;
    const v = this.data.get(key);
    return type === "json" ? JSON.parse(v) : v;
  }
  async setJSON(key, value) {
    this.data.set(key, JSON.stringify(value));
  }
  async list({ prefix = "" } = {}) {
    return { blobs: [...this.data.keys()].filter((k) => k.startsWith(prefix)).map((key) => ({ key, etag: "x" })), directories: [] };
  }
  async delete(key) {
    this.data.delete(key);
  }
  wishes() {
    return [...this.data.keys()].filter((k) => k.startsWith("wish/"));
  }
}

const URL_ = "https://farhana-farin.netlify.app/api/wishes";
const PASS = "rose-amber-lantern-2026";
const NOW = Date.UTC(2026, 11, 17, 8, 0, 0);
let n = 0;
const env = (extra = {}) => ({ passcode: PASS, ip: "203.0.113.7", now: NOW, newId: () => (++n).toString(16).padStart(8, "0"), ...extra });

const form = (fields, headers = {}) =>
  new Request(URL_, {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded", accept: "application/json", ...headers },
    body: new URLSearchParams(fields).toString(),
  });
const family = (method = "GET", query = "", pass = PASS) =>
  new Request(URL_ + query, { method, headers: { authorization: `Bearer ${pass}`, accept: "application/json" } });

const GUEST = { name: "Mr. Rahim Uddin", message: "May Allah bless you both.", attending: "yes", invite_link_name: "Mr. Rahim Uddin", "bot-field": "" };

test("a guest's wish is saved and the family can read it", async () => {
  const store = new MemoryStore();
  const res = await handle(form(GUEST), { store, ...env() });
  assert.equal(res.status, 201);
  const body = await res.json();
  assert.equal(body.ok, true);
  assert.match(body.id, /^2026-12-17T08-00-00-000Z-[0-9a-f]{8}$/);

  const read = await handle(family(), { store, ...env() });
  assert.equal(read.status, 200);
  assert.equal(read.headers.get("cache-control"), "no-store");
  const { wishes, counts } = await read.json();
  assert.deepEqual(counts, { total: 1, yes: 1, no: 0, unsure: 0 });
  assert.deepEqual(wishes, [
    { id: body.id, at: "2026-12-17T08:00:00.000Z", name: "Mr. Rahim Uddin", message: "May Allah bless you both.", attending: "yes", invite: "Mr. Rahim Uddin" },
  ]);
});

test("the invitation's own answers are understood", async () => {
  const store = new MemoryStore();
  for (const attending of ["Yes, In shaa Allah", "Sadly, I can’t", "no", ""]) {
    await handle(form({ ...GUEST, attending }), { store, ...env() });
  }
  const { counts } = await (await handle(family(), { store, ...env() })).json();
  assert.deepEqual(counts, { total: 4, yes: 1, no: 2, unsure: 1 });
});

test("JSON works as well as a form post", async () => {
  const store = new MemoryStore();
  const req = new Request(URL_, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(GUEST) });
  assert.equal((await handle(req, { store, ...env() })).status, 201);
  assert.equal(store.wishes().length, 1);
});

test("newest wishes come first", async () => {
  const store = new MemoryStore();
  await handle(form({ ...GUEST, name: "First" }), { store, ...env({ now: NOW }) });
  await handle(form({ ...GUEST, name: "Second" }), { store, ...env({ now: NOW + 60_000 }) });
  const { wishes } = await (await handle(family(), { store, ...env() })).json();
  assert.deepEqual(wishes.map((w) => w.name), ["Second", "First"]);
});

test("text is kept as plain, tidy text (Bengali and Arabic intact)", async () => {
  assert.equal(clean("  Mr.\t Rahim \n Uddin "), "Mr. Rahim Uddin");
  assert.equal(clean("line one  \r\n\r\n\r\n\r\n  line two", { multiline: true }), "line one\n\nline two");
  assert.equal(clean("a\u202Eb\u0000c"), "abc");
  const bangla = "আল্লাহ তোমাদের বরকত দিন"; // includes a virama; ZWJ-sensitive script
  assert.equal(clean(bangla + "\u200D"), bangla + "\u200D");
  assert.equal(clean("بَارَكَ اللَّهُ لَكُمَا"), "بَارَكَ اللَّهُ لَكُمَا");
  assert.equal(clean(42), "");

  const store = new MemoryStore();
  await handle(form({ ...GUEST, name: "<img src=x onerror=alert(1)>" }), { store, ...env() });
  const { wishes } = await (await handle(family(), { store, ...env() })).json();
  assert.equal(wishes[0].name, "<img src=x onerror=alert(1)>"); // stored as text; the page shows it as text
});

test("a name and a message are needed, within the form's limits", async () => {
  const store = new MemoryStore();
  for (const fields of [{ ...GUEST, name: "   " }, { ...GUEST, message: "" }, { message: "hi" }]) {
    const res = await handle(form(fields), { store, ...env() });
    assert.equal(res.status, 400);
    assert.equal((await res.json()).error, "Please write your name and a few words.");
  }
  assert.equal((await handle(form({ ...GUEST, name: "x".repeat(81) }), { store, ...env() })).status, 400);
  assert.equal((await handle(form({ ...GUEST, message: "x".repeat(1201) }), { store, ...env() })).status, 400);
  assert.equal((await handle(form({ ...GUEST, message: "x".repeat(1200) }), { store, ...env() })).status, 201);
  const big = new Request(URL_, { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" }, body: "message=" + "x".repeat(20_000) });
  assert.equal((await handle(big, { store, ...env() })).status, 413);
  const odd = new Request(URL_, { method: "POST", headers: { "content-type": "text/plain" }, body: "hello" });
  assert.equal((await handle(odd, { store, ...env() })).status, 415);
  const broken = new Request(URL_, { method: "POST", headers: { "content-type": "application/json" }, body: "{" });
  assert.equal((await handle(broken, { store, ...env() })).status, 400);
  assert.equal(store.wishes().length, 1);
});

test("a bot that fills the hidden field is thanked, and nothing is kept", async () => {
  const store = new MemoryStore();
  const res = await handle(form({ ...GUEST, "bot-field": "http://spam.example" }), { store, ...env() });
  assert.equal(res.status, 200);
  assert.equal((await res.json()).ok, true);
  assert.equal(store.wishes().length, 0);
});

test("one visitor can't flood the list", async () => {
  const store = new MemoryStore();
  for (let i = 0; i < POSTS_PER_HOUR; i++) assert.equal((await handle(form(GUEST), { store, ...env() })).status, 201);
  const res = await handle(form(GUEST), { store, ...env() });
  assert.equal(res.status, 429);
  assert.equal((await handle(form(GUEST), { store, ...env({ ip: "198.51.100.9" }) })).status, 201); // someone else is fine
  assert.equal((await handle(form(GUEST), { store, ...env({ now: NOW + 3_600_000 }) })).status, 201); // and so is the next hour
  assert.equal(store.wishes().length, POSTS_PER_HOUR + 2);
  // visitors are counted by a one-way key, never by their address
  assert.ok([...store.data.keys()].every((k) => !k.includes("203.0.113.7")));
});

test("without the right passcode the wishes stay private", async () => {
  const store = new MemoryStore();
  await handle(form(GUEST), { store, ...env() });
  const anon = new Request(URL_, { method: "GET" });
  for (const req of [anon, family("GET", "", "wrong"), family("GET", "", PASS + "x"), family("DELETE", "?id=x", "wrong")]) {
    const res = await handle(req, { store, ...env() });
    assert.equal(res.status, 401);
    const text = await res.text();
    assert.ok(!text.includes("Rahim"), text);
  }
  // with no passcode configured, nobody can read them
  const res = await handle(family("GET", "", ""), { store, ...env({ passcode: "" }) });
  assert.equal(res.status, 503);
});

test("guessing the passcode is cut off after a few tries", async () => {
  const store = new MemoryStore();
  for (let i = 0; i < FAILED_PASSCODES_PER_HOUR; i++) {
    assert.equal((await handle(family("GET", "", "guess" + i), { store, ...env() })).status, 401);
  }
  assert.equal((await handle(family("GET", "", "guess-again"), { store, ...env() })).status, 429);
  assert.equal((await handle(family(), { store, ...env() })).status, 429); // even the right one, for that hour
  assert.equal((await handle(family(), { store, ...env({ ip: "198.51.100.9" }) })).status, 200); // other visitors aren't locked out
});

test("the family can remove a wish", async () => {
  const store = new MemoryStore();
  const { id } = await (await handle(form(GUEST), { store, ...env() })).json();
  await handle(form({ ...GUEST, name: "Keep me" }), { store, ...env() });
  assert.equal((await handle(family("DELETE", "?id=" + encodeURIComponent(id)), { store, ...env() })).status, 200);
  const { wishes } = await (await handle(family(), { store, ...env() })).json();
  assert.deepEqual(wishes.map((w) => w.name), ["Keep me"]);
  for (const bad of ["", "?id=", "?id=../rate/x", "?id=wish%2Fx"]) {
    assert.equal((await handle(family("DELETE", bad), { store, ...env() })).status, 400);
  }
});

test("the family can bring in an earlier wish with its own time; guests can't", async () => {
  const store = new MemoryStore();
  const earlier = { ...GUEST, at: "2026-12-17T06:28:24.903Z" };
  await handle(form(earlier, { authorization: `Bearer ${PASS}` }), { store, ...env() });
  await handle(form({ ...earlier, name: "Guest" }), { store, ...env() });
  await handle(form({ ...earlier, name: "Future", at: "2027-01-01T00:00:00Z" }, { authorization: `Bearer ${PASS}` }), { store, ...env() });
  const { wishes } = await (await handle(family(), { store, ...env() })).json();
  const at = Object.fromEntries(wishes.map((w) => [w.name, w.at]));
  assert.equal(at["Mr. Rahim Uddin"], "2026-12-17T06:28:24.903Z");
  assert.equal(at.Guest, "2026-12-17T08:00:00.000Z");
  assert.equal(at.Future, "2026-12-17T08:00:00.000Z");
});

test("a form sent without JavaScript gets a thank-you page", async () => {
  const store = new MemoryStore();
  const res = await handle(form(GUEST, { accept: "text/html,application/xhtml+xml,*/*;q=0.8" }), { store, ...env() });
  assert.equal(res.status, 201);
  assert.match(res.headers.get("content-type"), /^text\/html/);
  const html = await res.text();
  assert.match(html, /JazakAllahu khairan/);
  assert.match(html, /Mr\. Rahim Uddin, your dua is on its way/);
  const bad = await handle(form({ ...GUEST, name: "<b>x</b>", message: "" }, { accept: "text/html" }), { store, ...env() });
  assert.equal(bad.status, 400);
  assert.match(await bad.text(), /Please write your name/);
  const xss = await handle(form({ ...GUEST, name: "<script>x</script>" }, { accept: "text/html" }), { store, ...env() });
  assert.ok(!(await xss.text()).includes("<script>x"));
});

test("other methods are refused", async () => {
  const res = await handle(new Request(URL_, { method: "PUT" }), { store: new MemoryStore(), ...env() });
  assert.equal(res.status, 405);
  assert.equal(res.headers.get("allow"), "GET, POST, DELETE");
});
