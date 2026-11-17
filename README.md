# Weekly E-Newspaper

A Flask starter scaffold for managing five weekly state newspaper editions.

## Editions
- KA — Kannada
- KL — Malayalam
- TN — Tamil
- TS — Telugu
- AP — Telugu

## Run locally

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000

## Current functionality
- Dashboard and selectable coverage period
- Previous Monday–Sunday default date range
- Per-stage action endpoints
- Per-edition status placeholders
- Manual content entry with optional image
- JSON edition files
- Temporary upload/output folders and clear action
- Health endpoint

## Not implemented yet
Scraping, source management, date validation, article classification, deduplication,
AI content processing, translation, editorial arrangement, templates, PDF export,
and a true Generate All orchestrator.

The stage buttons deliberately report "Not implemented" until the corresponding
module exists. They do not falsely mark work as complete.

## Storage notes
`data/` holds JSON edition state. `storage/` holds temporary files.
On Render, the filesystem is ephemeral unless a persistent disk is configured.
Do not treat local files as durable backups.
