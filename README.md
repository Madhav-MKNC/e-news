# SA News

SA News publishes five weekly state e-newspapers from public news feeds: Karnataka (Kannada), Kerala (Malayalam), Tamil Nadu (Tamil), Telangana and Andhra Pradesh (Telugu). Each edition is a two-page SA News layout with a red masthead, a lead story, three columns, an advertising banner and an about box.

## Run locally

From the repository directory, use existing system Python and packages. No virtual environment or reinstall is needed.

```powershell
python app.py
```

Open `http://127.0.0.1:5000`. Keep the existing root `.env` (UTF-8 or UTF-16 both load). Set a stable random `SECRET_KEY` for deployment; local runs generate one if absent.

Twelve public RSS sources are pre-configured in `data/sources.json`: The Hindu (national, international and all five states), The Indian Express (India, World), NDTV (India, World) and BBC World. Add, edit, disable or delete them in **Sources**. Each fetch extracts at most 20 new articles per source. Each edition prints at most 6 local, 5 national and 3 international stories, highest priority and newest first, and never exceeds 2 pages.

Already installed globally: `openai==1.65.2`, `trafilatura==2.3.1`, `playwright==1.52.0`.
If an import fails, address only the confirmed missing dependency. Do not blindly install `requirements.txt`: it currently contains duplicate and conflicting pins.

### AI setup

`modules/ai.py` supports four APIs. Select one by editing `ACTIVE_API` at the top of the file: `"agentrouter"` (default), `"groq"`, `"openrouter"` or `"nararouter"`. All keys come from `.env`.

The AgentRouter path uses:

```text
LLM_API_URL=https://agentrouter.org
LLM_API_KEY=...
LLM_MODEL=deepseek-v4.1-flash
```

The base URL is normalized to `/v1`. AgentRouter requests send a Claude Code style `User-Agent`, which that provider requires; other APIs ignore it. Groq, OpenRouter and NaraRouter use the key names and models already listed in the provider table inside `ai.py`. Classification, cleaning and translation use the selected API; manual edits are never overwritten.

### Only when missing

- Fonts for newspaper previews/PDFs: `python setup_fonts.py`. It downloads four Noto Sans fonts and SIL Open Font Licenses from Google Fonts into `static/fonts/`.
- A PDF browser: the app uses Playwright's Chromium if installed, otherwise the installed Google Chrome or Microsoft Edge. `python -m playwright install chromium` is only needed when none is present.

Skip both commands when those assets already exist. Fonts and images are local during rendering.

## Workflow

1. Select coverage dates. The default is the previous completed Monday through Sunday in `Asia/Kolkata`.
2. Add enabled RSS/Atom feeds or public article-list websites in **Sources**. Website collection checks up to 30 article links per fetch. JavaScript-only sources should use an RSS feed instead.
3. Run **Fetch news**, then review **Fetch results** and **News library**. Missing or conflicting publication dates are held for review. Updated timestamps alone do not establish publication dates.
4. Run **Validate dates and duplicates**, **Classify news** and **Clean and structure**, or edit stories and add manual content.
5. Run **Translate editions** and review native-language copy. Shared national/international stories use four translations, with Telugu reused for TS and AP. Local copy belongs only to its assigned state.
6. Choose the Classic A3 or Compact A4 layout, set each masthead, and edit the banner/ad title, note and image on **Templates & ads**. Without a banner image, a styled SA News house ad is printed.
7. Arrange, preview and generate individual newspapers, or select **Generate all newspapers**. Download PDFs separately or all five as a ZIP. Change `NEWSPAPER_MAX_PAGES` in `config.py` when longer editions are needed.

Stages run synchronously through Flask. Earlier-stage requirements are explicit. Completed AI results are cached per story and input content. Editorial changes invalidate dependent stages, not original source text. A failed stage retains completed work for retry. AI requests send article excerpts, classify a bounded candidate pool and translate long articles in chunks to stay within provider request limits.

Scraping respects HTTP access failures and does not bypass logins or paywalls. Similarity deduplication retains duplicate original records and merges source references into included coverage. Uploaded and collected images are normalized to local JPEGs; publish only images you have permission to use. Optional image failures are recorded without blocking text publication.

## Storage and deployment

- `data/sources.json`: source configuration and latest fetch results.
- `data/edition_<start>_<end>.json`: each coverage period, stories, translations, stage results and edition settings.
- `storage/uploads/`, `storage/images/`, `storage/output/`: uploaded/cached images and generated HTML/PDF files.

JSON writes use UTF-8 and atomic file replacement. Run **one server worker** because edits and synchronous stages share an in-process lock.

Render uses a separate Linux environment; local global packages do not carry over. Its dependency build is blocked until the conflicting pins in `requirements.txt` are reconciled. The Linux runtime needs the app dependencies, `openai` and `gunicorn`. Provision a browser with `python -m playwright install --with-deps chromium` when Chrome is unavailable, and fonts with `python setup_fonts.py`.

Render start command, once dependencies and assets are available:

```bash
gunicorn --workers 1 --threads 4 --timeout 300 app:app
```

Set `SECRET_KEY`, `LLM_API_URL`, `LLM_API_KEY` and `LLM_MODEL` in Render. No database, queue, S3 or persistent disk is used.
Render's local filesystem is ephemeral: files may disappear after restart or deployment. Download PDFs when needed. Long synchronous requests can still exceed Render's request limits; use individual stages or editions when necessary.

## Checks

```bash
python -m compileall -q app.py config.py setup_fonts.py modules
```

No test suite, lint configuration or frontend build is configured.
