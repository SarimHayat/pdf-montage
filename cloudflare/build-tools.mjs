// Runs before every `wrangler deploy` / `wrangler dev` (see "build" in wrangler.jsonc).
// Reads the tool list from app/static/index.html and writes src/tools.json, which the Worker uses to
// answer each tool's own address (/merge-pdf…) with the right title and description, and for the sitemap.
// Only tools that work on Cloudflare are listed: the browser tools, plus Chat with PDF (the Worker runs it).
import { readFileSync, writeFileSync } from "node:fs";

const html = readFileSync(new URL("../app/static/index.html", import.meta.url), "utf8");
// Each tool starts like: { key: "merge", group: "Organize", name: "Merge PDF", title: "Merge PDFs", …flags…
// and has a blurb: "…" somewhere before the next tool.
const re = /\{\s*key:\s*"([^"]+)",\s*group:\s*"([^"]+)",\s*name:\s*"([^"]+)",\s*title:\s*"([^"]+)"([^\n]*)/g;
// Must match slugOf() in index.html.
const slugOf = (name) => name.toLowerCase().replace(/&/g, " and ").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

const heads = [...html.matchAll(re)], tools = [];
for (const [i, m] of heads.entries()) {
  const [, key, group, name, title, flags] = m;
  const body = html.slice(m.index, i + 1 < heads.length ? heads[i + 1].index : m.index + 3000);
  const b = /\bblurb:\s*("(?:[^"\\]|\\.)*")/.exec(body);
  if (!b) throw new Error(`No blurb found for the "${key}" tool.`);
  const blurbLit = b[1];
  const server = /\bserver:\s*true/.test(flags), chat = /\bchat:\s*true/.test(flags);
  if (server && !chat) continue; // needs the Python server
  tools.push({ key, slug: slugOf(name), name, title, group, blurb: JSON.parse(blurbLit), local: !server });
}
if (tools.length < 20) throw new Error(`Found only ${tools.length} tools in index.html; has the tool list format changed?`);
const slugs = new Set(tools.map((t) => t.slug));
if (slugs.size !== tools.length) throw new Error("Two tools have the same address (slug).");

writeFileSync(new URL("./src/tools.json", import.meta.url), JSON.stringify(tools, null, 1) + "\n");
console.log(`tools.json: ${tools.length} tools`);
