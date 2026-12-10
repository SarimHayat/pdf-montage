# PDF Montage

**Free PDF and image tools that work on your device.** 50 tools for merging, splitting, compressing, converting,
signing and editing PDFs. Most of them never upload your files: they run entirely in your browser.

**Live site: [pdf-montage.pdfmontage.workers.dev](https://pdf-montage.pdfmontage.workers.dev)**

![PDF Montage home page](docs/screenshots/home.png)

## Why it is different

Most online PDF sites upload every file to their servers. PDF Montage does the work in the browser instead, so
documents stay on the user's phone or computer. Every tool says plainly where the file goes before anything is added:

- **Stays on this device:** 35 tools, which also work offline once the site has loaded.
- **Sent to our server, deleted right after:** 12 tools that need LibreOffice, Ghostscript or pikepdf.
- **Read by an AI:** 3 tools (summarize, translate, chat), with a clear warning.

## Features

- **50 tools** in seven groups: organize, optimize, convert to and from PDF, image tools, edit and security, AI.
- **Visual editors:** drag to reorder pages, click pages to remove or rotate, live previews for watermarks,
  page numbers and headers, a crop editor, signature placement and redaction.
- **Before/after slider** on the result screen for Compress, Grayscale and Compress image.
- **Installable app (PWA):** works offline, and files can be shared to it from other apps on Android.
- **Chat with PDF** using Google Gemini, with per-visitor and per-day limits.
- **Unicode ⇄ InPage** converter for Urdu text, which mainstream PDF sites don't offer.
- **One screen per step:** a two-column workspace with the main button always in view, and a compact done screen.
- **Light and dark mode**, keyboard shortcuts, search with Ctrl+K, and reduced-motion support.
- **Privacy policy** that lists exactly what each tool does with a file.

## Screenshots

| Workspace | Before and after |
|---|---|
| ![Merge tool with two files](docs/screenshots/tool-workspace.png) | ![Grayscale result with compare slider](docs/screenshots/before-after.png) |
| **Dark mode** | **All tools** |
| ![Compress tool in dark mode](docs/screenshots/dark-mode.png) | ![The tools grid](docs/screenshots/all-tools.png) |

| Phone | Phone result |
|---|---|
| <img src="docs/screenshots/phone-home.png" width="260" alt="Home page on a phone"> | <img src="docs/screenshots/phone-done.png" width="260" alt="Result screen on a phone"> |

## Tech stack

| Part | Built with |
|---|---|
| Front end | Plain HTML, CSS and JavaScript in one page, no framework |
| PDF work in the browser | [pdf-lib](https://pdf-lib.js.org), [PDF.js](https://mozilla.github.io/pdf.js/), JSZip, Tesseract.js (OCR), heic2any |
| Hosting | [Cloudflare Workers](https://workers.cloudflare.com) with static assets, a Durable Object for chat rate limits |
| AI | Google Gemini (Chat with PDF); Anthropic Claude (summarize and translate, on the Python server) |
| Server tools | Python [FastAPI](https://fastapi.tiangolo.com), LibreOffice, Ghostscript, pikepdf, Docker |
| Offline | Service worker and web app manifest |

## Project structure

```
app/
  static/          the website (index.html, privacy.html, service worker, icons, libraries)
  main.py          Python server for the server tools and AI tools
cloudflare/        Cloudflare Worker: serves the site, tool pages, sitemap and Chat with PDF
docs/screenshots/  images for this README
Dockerfile         full server with LibreOffice, Ghostscript and Chromium
run.bat, run.sh    start the site locally
```

## Deploy to Cloudflare

```
cd cloudflare
npm install
npx wrangler secret put GEMINI_API_KEY    # only needed for Chat with PDF
npx wrangler deploy
```

The Worker hosts the website and Chat with PDF. Tools that need the Python server are hidden automatically when
no server is available.

## Run it yourself

- **Windows:** double-click `run.bat`. The first run installs everything (a few minutes), then opens http://localhost:8000.
- **Mac/Linux:** `./run.sh`
- **Docker:** `docker compose up --build` (includes LibreOffice, Ghostscript and Chromium, so every tool works).

Opening `app/static/index.html` directly (without the server) still works for all the browser tools.
The server tools are hidden in that case.

## Which tools need what

The page asks the server (`/api/health`) which tools work and hides the others.

| Tools | Runs in | Needs |
|---|---|---|
| Merge, Split, Organize, Remove, Extract, Rotate, Crop, Page numbers, Compress, Images to PDF, Scan to PDF, PDF to JPG/PNG, JPG to PNG, Resize/Crop image, Edit, Sign, Watermark, Redact, Compare | Browser | nothing |
| Unicode ⇄ InPage, Custom workflow (unless it includes a server step), Fill form, Flatten, Grayscale, PDF to Text, Extract images, Image to JPG, Compress image | Browser | nothing |
| HEIC to JPG (and HEIC photos in every image tool) | Browser | internet on first use in Chrome/Edge/Firefox (downloads heic2any from jsDelivr); Safari needs nothing |
| OCR PDF, JPG to Word | Browser | internet on first use (downloads Tesseract.js and the language data from jsDelivr) |
| Repair, Protect, Unlock, PDF to Word/Excel/PowerPoint | Server | the Python packages in `requirements.txt` |
| Word/PowerPoint/Excel to PDF, Word to JPG | Server | [LibreOffice](https://www.libreoffice.org) |
| PDF to PDF/A | Server | [Ghostscript](https://ghostscript.com) |
| HTML to PDF | Server | Chrome, Chromium or Edge |
| AI Summarizer, Translate PDF | Server + Claude API | Anthropic credentials (below) |
| Chat with PDF | Server + Claude **or** Gemini API | Anthropic credentials, or a `GEMINI_API_KEY` (below) |

### AI tools

They send the PDF to Claude (Anthropic's API) and are billed to your Anthropic account.
Before starting the server, either run `ant auth login` or set an API key:

```
set ANTHROPIC_API_KEY=sk-ant-...      (Windows)
export ANTHROPIC_API_KEY=sk-ant-...   (Mac/Linux)
```

The model defaults to `claude-opus-5-5`; change it with the `AI_MODEL` environment variable.
The summarizer accepts up to 600 pages / 30 MB; the translator up to 300 pages (sent in 10-page parts).

### Chat with PDF on Google Gemini

The browser extracts the PDF's text and sends only the text plus the questions. If Anthropic credentials are set,
Claude answers; otherwise, if `GEMINI_API_KEY` is set (get one at aistudio.google.com), Gemini answers.
`AI_CHAT_PROVIDER=gemini` forces Gemini when both are set.

**Gemini's free tier comes with conditions (Google's API terms, checked December 2026):**
Google may use what's sent to improve its products and human reviewers may read it; the terms say not to send
sensitive, confidential or personal information; and apps serving users in the EEA, UK or Switzerland must use paid
service. Free-tier rate limits are also low. While `GEMINI_TIER` is `free` (the default), the chat page warns users
not to upload private documents. Set `GEMINI_TIER=paid` once billing is enabled on the Google project.

## Settings (environment variables)

| Name | Default | Meaning |
|---|---|---|
| `MAX_UPLOAD_MB` | 50 | Largest upload |
| `CONVERT_TIMEOUT_S` | 90 | Time limit per conversion |
| `MAX_PARALLEL` | 2 | Conversions running at once |
| `SELF_URL` | http://127.0.0.1:8000 | How the HTML to PDF browser reaches this server; change it if you use another port |
| `AI_MODEL` | claude-opus-5-5 | Claude model for the AI tools |
| `GEMINI_API_KEY` | (none) | Turns on Chat with PDF via Gemini |
| `GEMINI_MODEL` | gemini-3.5-flash-lite | Gemini model for the chat (gemini-4-hydrogen allows only ~20 free requests/day) |
| `GEMINI_FALLBACK_MODEL` | gemini-4-hydrogen | Used when the main model is overloaded or out of quota |
| `GEMINI_TIER` | free | `free` shows the privacy warning; set `paid` when billing is on |
| `AI_CHAT_PROVIDER` | (auto) | `claude` or `gemini`, when both are set up |
| `CHAT_PER_HOUR` | 20 | Chat questions per visitor per hour (0 = no limit) |
| `CHAT_PER_DAY` | 500 | Chat questions per day for the whole site (0 = no limit) |
| `TRUSTED_PROXY_HOPS` | 0 | Number of proxies in front of the server (1 on Hugging Face/Render), so each visitor is counted separately |

## Security and privacy

- **Files are never kept.** Server tools process each upload in a private temporary folder that is deleted as soon
  as the result is sent, or straight away if the job fails.
- **HTML to PDF is protected against SSRF:** addresses on private networks are refused. For extra isolation, run the
  server in the included Docker container.
- **AI usage is rate-limited** per visitor and per day, so the free tier can't be abused. Behind a proxy, set
  `TRUSTED_PROXY_HOPS=1` so each visitor is counted separately.
- **API keys are never stored in the code:** they live in Cloudflare secrets and environment variables.

> **Self-hosting note:** on the Python server, the chat limits are kept in memory and reset on restart, and the AI
> Summarizer and Translate PDF are not rate-limited, so add your own limits before opening them to the public.
