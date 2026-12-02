# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands and setup

- Run: `python app.py` with existing system Python/packages; open `http://127.0.0.1:5000`. No virtual environment or routine package installs.
- Installed globally: `openai==1.65.2`, `trafilatura==2.3.1`, `playwright==1.52.0`.
- Preserve the user-edited `requirements.txt`; duplicate/conflicting pins make it unsuitable for blind installation. Address only confirmed missing dependencies, with approval.
- Keep the existing root `.env`; no `.env.example` is supplied. `config.py` loads it as UTF-8 or UTF-16. Set `FLASK_DEBUG=1` only for development.
- Optional assets, only when missing: `python setup_fonts.py` for preview/PDF fonts. PDFs use Playwright Chromium, else installed Chrome/Edge; install a browser only if none exists.
- Syntax check: `python -m compileall -q app.py config.py setup_fonts.py modules`.
- Linux deployment: `gunicorn --workers 1 --threads 4 --timeout 300 app:app`. Render does not inherit local packages; conflicting requirements currently block its dependency build.
- No test suite, single-test command, lint configuration or frontend build exists. Do not add test modules.

## AI backend

`modules/ai.py` is the only AI client and supports four APIs, selected by the `ACTIVE_API` line: `"agentrouter"` (OpenAI-compatible `LLM_API_URL` / `LLM_API_KEY` / `LLM_MODEL`), `"groq"` (the `GROQ_API_KEY__*` names), `"openrouter"` (`OPENROUTER_API_KEY__*`) and `"nararouter"` (`NARAROUTER_API_KEY`). Keys come from `.env`. AgentRouter requires a Claude Code style client, so those requests send `User-Agent: claude-cli/...`. `Archive/` is reference material only: read it, never import it into the app.

## Architecture

`overview.md` defines the original product requirements. This build is branded **SA News** and keeps Flask, Jinja2, JSON and local files. No database, ORM, queue, background service, S3, persistent disk or frontend framework.

`app.py` owns HTTP forms, CSRF protection, editors, banner upload and downloads. `config.py` owns paths, states, dates, `NEWSPAPER_MAX_PAGES` and AI/env loading. `modules/store.py` normalizes edition records, atomically saves UTF-8 JSON and invalidates dependent stages. All edits and stages share one in-process lock; use one server worker.

`modules/pipeline.py` runs fetch, validation/deduplication, classification, processing, translation, arrangement and PDF generation synchronously. Stages require valid predecessors and persist partial work. Input hashes reuse AI copy; manual edits must never be overwritten. `SECTION_LIMITS` caps each paper at 6 local, 5 national and 3 international stories; `CLASSIFY_POOL` bounds AI classification and long articles translate in chunks.

`data/sources.json` ships with twelve public RSS sources: The Hindu (national, international, all five states), Indian Express (India, World), NDTV (India, World) and BBC World. `MAX_ARTICLES_PER_SOURCE` bounds extraction per fetch. `modules/scraper/` handles RSS and public website extraction; `modules/http.py` bounds downloads and rejects private network URLs. Publication dates, not scrape/updated dates, determine eligibility; missing/conflicting dates stay in review.

Shared national/international stories translate into four languages; local stories translate only for their state. Telugu is shared by TS/AP.

`modules/images.py` normalizes images. `modules/newspaper.py` renders the SA News layout in `templates/newspaper.html` + `static/newspaper.css`: red masthead, location strip, banner/ad slot, full-width lead story, three columns, section bars, running header and an about box that fills leftover space. Pagination is measured in the browser and stops at `NEWSPAPER_MAX_PAGES` (default 2). Missing fonts, browser or translations must fail clearly. Generated files are temporary; Render retention is not promised.

Admin UI lives in `templates/base.html` + `static/style.css` (sidebar shell, panels, stat tiles, Inter font). Keep it consistent for new screens.
