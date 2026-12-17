// /api/wishes on Netlify: the wishes backend (netlify/lib/wishes.mjs) with Netlify Blobs as its store.
import { getStore } from "@netlify/blobs";
import { handle } from "../lib/wishes.mjs";

export default async (req, context) =>
  handle(req, {
    store: getStore({ name: "wishes", consistency: "strong" }),
    passcode: (globalThis.Netlify?.env.get("WISHES_PASSCODE") ?? process.env.WISHES_PASSCODE ?? "").trim(),
    ip: context.ip || "",
  });

export const config = { path: "/api/wishes" };
