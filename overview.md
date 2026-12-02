# Weekly E-Newspaper Project

## 1. Overview

Build a Flask web application that automatically generates five weekly e-newspapers:

| State | Code | Language |
|---|---|---|
| Karnataka | KA | Kannada |
| Kerala | KL | Malayalam |
| Tamil Nadu | TN | Tamil |
| Telangana | TS | Telugu |
| Andhra Pradesh | AP | Telugu |

Each newspaper contains:
- **Local news:** News relevant only to that state.
- **National news:** Same stories across all five editions.
- **International news:** Same stories across all five editions.

National and international stories are collected and processed once, then translated into each edition's language. Local news is state-specific.

The entire process must be automated, from news scraping to final PDF generation. The user controls everything through a dashboard and can also add content manually.

## 2. Weekly coverage period

The newspaper is published every Monday and covers the immediately preceding Monday through Sunday.

Example:
- Publication date: Monday, 16 November
- Coverage period: 9–15 November

Requirements:
- Default to the previous completed Monday–Sunday period.
- Use `Asia/Kolkata` timezone.
- Allow the user to select any date range.
- The user can fetch news or generate newspapers on any day.
- Only stories published within the selected date range may be included.
- Use the article's publication date, not its scrape date.
- Stories with missing or unclear publication dates should be held for review, not automatically included.

## 3. Dashboard

The dashboard is the main control panel.

It should show:
- Selected coverage period and date selector.
- **Fetch News** action.
- **Generate All Newspapers** action.
- Individual controls for each pipeline stage.
- Collected news counts and processing status.
- Status of all five editions.
- Links to review/edit content, manage sources, select templates and download PDFs.

The user must be able to run any stage independently. Do not force the user to run the entire pipeline every time.

### Pipeline stages

1. Fetch news.
2. Validate dates and remove duplicates.
3. Classify news as local, national or international.
4. Process and structure content.
5. Translate into the required languages.
6. Arrange stories and images.
7. Generate newspaper PDFs.

If a required earlier stage has not been run, show what is missing. Do not silently mark a stage successful when it has not run.

### Generate All

Run the required stages in order and generate all five newspapers. Reuse existing results where possible instead of repeating scraping and processing unnecessarily.

The user must also be able to generate or regenerate an individual state's newspaper.

## 4. News source management and scraping

News scraping is a core module of the application. It must not depend on the user manually supplying news.

Create a source management page where the user can:
- Add, edit and delete sources.
- Enable or disable sources.
- Set source name and website/feed URL.
- Set source type: RSS or website.
- Set its default category: local, national or international.
- Assign a state for local sources.
- View fetch errors and results.

### Scraping

Use:
- `feedparser` for RSS/Atom feeds.
- `requests` and `BeautifulSoup` for website scraping.
- `trafilatura` for extracting article text.
- Playwright only when a site requires JavaScript.

The scraper should:
- Fetch enabled sources.
- Extract headline, article text, publication date, URL, source name and image where available.
- Apply the selected date range.
- Continue if an individual source fails.
- Record errors for failed sources.
- Merge results from repeated fetches without adding duplicate articles.
- Retain source links and attribution.

Do not bypass paywalls, logins or access controls.

### Article data

Store the following for each story:
- Unique ID.
- Original headline and article text.
- Source name and URL.
- Publication date.
- Scrape date.
- Category and state.
- Image URL or local image filename.
- Processed headline and content.
- Translations.
- Editorial status.

Keep the original article content so it can be reviewed later.

### Duplicate detection

Avoid duplicates:
- Across repeated fetches.
- Across different publishers covering the same story.

Use canonical URLs and title/content similarity. When multiple sources cover the same event, retain their source references.

## 5. News classification

Every story must be classified into one of three categories:

**Local**
- Relevant to one of the five states.
- Assigned to the correct state.
- Must not appear in other states' local sections.

**National**
- Relevant to India nationally.
- Shared across all five editions.

**International**
- Relevant to international events.
- Shared across all five editions.

Source configuration can provide an initial category, but classification must consider the actual article content. Allow manual correction of category and state.

## 6. Content processing

Clean and prepare collected and manually submitted content for the newspaper.

Processing includes:
- Remove irrelevant website text and formatting.
- Clean and structure article content.
- Create concise headlines and summaries.
- Prepare newspaper-ready copy.
- Remove duplicate coverage.
- Preserve names, locations, dates, numbers and important facts.
- Retain source attribution.

Do not invent facts, quotations or dates. Keep the original content available for reference.

Allow the user to edit headlines, summaries and article text before publication.

## 7. Manual content

The user must be able to add content manually at any time.

Fields:
- Headline.
- Article content.
- Category: local, national or international.
- State, when local.
- Optional image.
- Optional image caption and credit.
- Optional source/reference.

Manual content must enter the same pipeline as scraped news:
- Cleaning and structuring.
- Translation.
- Editorial arrangement.
- Newspaper generation.

Do not overwrite manual edits during subsequent processing.

National and international manual content should be shared across all editions. Local manual content should appear only in its assigned state edition.

## 8. Translation

Translate selected stories into each newspaper's language.

| Edition | Language |
|---|---|
| KA | Kannada |
| KL | Malayalam |
| TN | Tamil |
| TS | Telugu |
| AP | Telugu |

Requirements:
- Translate national and international stories into all four languages.
- Translate local stories only for their assigned edition.
- Use natural newspaper-style language.
- Preserve names, places, dates, numbers and meaning.
- Allow the user to edit translated content.
- Keep original and translated text available for comparison.

Use a configurable AI API. Store API keys in environment variables, not in source code.

## 9. Templates and PDF generation

Provide multiple newspaper templates. The user can select a template for each edition.

Templates should support:
- Newspaper name and masthead.
- State and coverage dates.
- Local, national and international sections.
- Headlines and article content.
- Images, captions and credits.
- Multiple columns and pages.
- Page numbers.

The layout should automatically arrange content based on the selected template.

Generate five separate PDFs:
- KA — Kannada.
- KL — Malayalam.
- TN — Tamil.
- TS — Telugu.
- AP — Telugu.

Indian-language fonts must render correctly. Provide a preview before download and allow individual editions to be regenerated.

Use HTML/CSS for layouts and an appropriate HTML-to-PDF renderer.

## 10. Technology

| Component | Technology |
|---|---|
| Backend | Python + Flask |
| Frontend | Jinja2 + Bootstrap |
| Scraping | Requests, BeautifulSoup, feedparser, trafilatura |
| JavaScript websites | Playwright, only when needed |
| Data storage | JSON files |
| File storage | Local filesystem |
| AI processing | Configurable LLM API |
| PDF generation | HTML/CSS to PDF |

### Explicitly do not use

- PostgreSQL or any database.
- SQLAlchemy.
- Celery.
- Redis.
- S3.
- Separate background-job infrastructure.
- React or another frontend framework.

Run stages directly through Flask. Show a loading state while a task runs and display its result when complete. Keep in mind that long requests may hit Render's timeout limits.

## 11. Project structure

Use a simple modular structure. The exact structure can be adjusted if needed.

```text
project/
├── app.py
├── config.py
├── requirements.txt
├── README.md
│
├── modules/
│   ├── sources/
│   ├── scraper/
│   ├── classification/
│   ├── processing/
│   ├── translation/
│   ├── editorial/
│   ├── images/
│   └── pdf/
│
├── routes/
│   ├── dashboard.py
│   ├── sources.py
│   ├── news.py
│   ├── content.py
│   ├── pipeline.py
│   └── downloads.py
│
├── services/
│   ├── edition_service.py
│   └── json_store.py
│
├── data/
│   ├── sources.json
│   └── editions/
│
├── templates/
├── static/
└── storage/
    ├── uploads/
    ├── images/
    └── output/
```

### JSON storage

- Store source configuration in `data/sources.json`.
- Store each coverage period in its own edition JSON file.
- Use UTF-8 and `ensure_ascii=False` for Indian-language text.
- Save files safely so an interrupted write does not corrupt the previous data.
- Keep uploaded images and generated PDFs in local storage.

## 12. Render and file storage

Use the local filesystem only. Do not configure S3 or a persistent disk.

Render's filesystem is ephemeral. Files may disappear after a restart or deployment. This is acceptable for this project: the user downloads generated PDFs when needed and does not require long-term file storage.

Keep this limitation clear in the application. Do not promise a specific retention period.

## 13. Required user screens

1. **Dashboard:** Select coverage period, run stages and see edition status.
2. **Source Manager:** Add, edit, enable, disable and delete news sources.
3. **Fetch Results:** See collected stories and source errors.
4. **News Library:** Browse and filter stories.
5. **Story Editor:** Edit headlines, content, category, state and images.
6. **Manual Content:** Add custom stories and optional images.
7. **Translation:** Review and edit translated stories.
8. **Template Selection:** Choose the newspaper design.
9. **Newspaper Preview:** Preview each state edition.
10. **Downloads:** Download individual PDFs or all five editions.

Keep the interface clean and straightforward. Do not add unnecessary dashboards, charts or configuration features.

## 14. Implementation order

Build the application in this order:

1. Flask foundation, dashboard, date selection and JSON storage.
2. News source manager and scraping.
3. Date validation and duplicate detection.
4. Local/national/international classification.
5. Content cleaning and structuring.
6. Manual content and image integration.
7. Translation into the four languages.
8. Template selection and PDF generation.
9. Full pipeline orchestration and final dashboard integration.

Each stage must work before moving to the next. Do not leave placeholder buttons or simulated success messages.

## 15. Definition of done

The user can:

1. Open the dashboard on any day.
2. Select a Monday–Sunday coverage period.
3. Fetch news automatically from configured sources.
4. Review collected news and correct its classification.
5. Add manual stories and optional images.
6. Run individual processing stages or the complete pipeline.
7. Edit headlines, article content and translations.
8. Select a template.
9. Generate five language-correct newspapers.
10. Preview and download each PDF.

The complete workflow must use Flask, JSON and local filesystem storage, without a database or background-job infrastructure.
