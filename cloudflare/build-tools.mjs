// Runs before every `wrangler deploy` / `wrangler dev` (see "build" in wrangler.jsonc).
// Reads the tool list from app/static/index.html and writes src/tools.json, which the Worker uses to
// answer each tool's own address (/merge-pdf…) with the right title and description, and for the sitemap.
// Only tools that work on Cloudflare are listed: the browser tools, plus the AI tools (the Worker runs them).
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
  const server = /\bserver:\s*true/.test(flags), ai = /\bai:\s*true/.test(flags);
  if (server && !ai) continue; // needs the Python server (the Worker runs the AI tools)
  tools.push({ key, slug: slugOf(name), name, title, group, blurb: JSON.parse(blurbLit), local: !server });
}
if (tools.length < 20) throw new Error(`Found only ${tools.length} tools in index.html; has the tool list format changed?`);
const slugs = new Set(tools.map((t) => t.slug));
if (slugs.size !== tools.length) throw new Error("Two tools have the same address (slug).");

// Each tool's how-to guide (app/static/guides.json), which the Worker writes into that tool's page.
const guides = JSON.parse(readFileSync(new URL("../app/static/guides.json", import.meta.url), "utf8"));
const keys = new Set(tools.map((t) => t.key));
for (const [key, g] of Object.entries(guides)) {
  const t = tools.find((x) => x.key === key);
  if (!t) { console.warn(`guides.json: "${key}" isn't a tool on Cloudflare; skipped.`); continue; }
  if (!g.howTo || !g.intro || !Array.isArray(g.steps) || !g.steps.length) throw new Error(`guides.json: "${key}" needs howTo, intro and steps.`);
  t.guide = { ...g, related: (g.related || []).filter((k) => keys.has(k)) };
}

writeFileSync(new URL("./src/tools.json", import.meta.url), JSON.stringify(tools, null, 1) + "\n");
console.log(`tools.json: ${tools.length} tools, ${tools.filter((t) => t.guide).length} with a guide`);
