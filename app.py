from functools import wraps
from io import BytesIO
import os
from pathlib import Path
import secrets
import uuid
from zipfile import ZIP_DEFLATED, ZipFile

from flask import Flask, abort, flash, redirect, render_template, request, send_file, session, url_for
from markupsafe import Markup, escape
from werkzeug.exceptions import HTTPException

from config import CATEGORIES, DATA_DIR, IMAGE_DIR, NEWSPAPER_MAX_PAGES, OUTPUT_DIR, STAGES, STATES, UPLOAD_DIR, now
from modules.ai import configured
from modules.images import upload_image
from modules.pipeline import PROGRESS, copy_hash, execute_stage, generate_all, required_languages, validate_translation
from modules.scraper.sources import load_sources, save_sources, validate_source
from modules.store import (STORE_LOCK, edit_edition, eligible_stories, get_edition, invalidate,
                           normalize_story, previous_week, read_json, stage_done, validate_period, write_json)

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY") or secrets.token_hex(32)
app.config.update(MAX_CONTENT_LENGTH=12 * 1024 * 1024, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")


def period():
    default_start, default_end = previous_week()
    values = request.form if request.method == "POST" else request.args
    return validate_period(values.get("start", default_start), values.get("end", default_end))


def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


@app.before_request
def protect_forms():
    if request.method == "POST":
        submitted = request.form.get("csrf_token", "")
        expected = session.get("csrf_token", "")
        if not submitted or not expected or not secrets.compare_digest(submitted, expected):
            abort(400, "The form expired. Reload the page and try again.")


@app.context_processor
def common_context():
    try:
        start, end = period()
    except (ValueError, HTTPException):
        start, end = previous_week()

    def form_fields():
        return Markup('<input type="hidden" name="csrf_token" value="{}">'
                      '<input type="hidden" name="start" value="{}">'
                      '<input type="hidden" name="end" value="{}">').format(escape(csrf_token()), start, end)
    return {"states": STATES, "stages": STAGES, "categories": CATEGORIES,
            "start": start, "end": end, "csrf_token": csrf_token, "form_fields": form_fields,
            "max_pages": NEWSPAPER_MAX_PAGES}


def story_by_id(edition, story_id):
    story = next((item for item in edition["stories"] if item["id"] == story_id), None)
    if story is None:
        abort(404, "Story not found in this coverage period.")
    return story


def edition_code(code):
    if code not in STATES:
        abort(404, "Unknown state edition.")
    return code


def form_story_fields():
    title, body = request.form.get("title", "").strip(), request.form.get("body", "").strip()
    category, state = request.form.get("category", "national"), request.form.get("state", "ALL")
    if not title or not body:
        raise ValueError("Headline and article content are required.")
    if category not in CATEGORIES or (category == "local" and state not in STATES):
        raise ValueError("Choose a valid category and a state for local news.")
    published = request.form.get("published_date", "").strip()
    if published:
        published, _ = validate_period(published, published)
    reference = request.form.get("url", "").strip()
    if reference and not reference.startswith(("http://", "https://")):
        raise ValueError("Source links must start with http:// or https://.")
    try:
        priority = int(request.form.get("priority", "0"))
    except ValueError as exc:
        raise ValueError("Priority must be a number from 0 to 9.") from exc
    if priority not in range(10):
        raise ValueError("Priority must be from 0 to 9.")
    return {"title": title, "body": body, "category": category,
            "state": state if category == "local" else "ALL", "published_date": published or None,
            "source_name": request.form.get("source_name", "").strip() or "Manual submission",
            "url": reference, "image_caption": request.form.get("image_caption", "").strip(),
            "image_credit": request.form.get("image_credit", "").strip(), "priority": priority}


def post_action(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        start, end = period()
        try:
            return view(*args, **kwargs)
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("dashboard", start=start, end=end))
    return wrapped


@app.get("/")
def dashboard():
    start, end = period()
    _, edition = get_edition(start, end)
    counts = {"scraped": 0, "manual": 0, "review": 0, "included": len(eligible_stories(edition))}
    for story in edition["stories"]:
        counts["manual" if story["content_origin"] == "manual" else "scraped"] += 1
        counts["review"] += story["editorial_status"] == "review"
    return render_template("dashboard.html", edition=edition, counts=counts, ai_configured=configured())


@app.post("/edition/select")
@post_action
def select_edition():
    start, end = period()
    with edit_edition(start, end):  # creates the JSON edition record on first access
        pass
    return redirect(url_for("dashboard", start=start, end=end))


@app.post("/stage/<stage>")
@post_action
def run_stage(stage):
    if stage not in dict(STAGES):
        abort(404, "Unknown stage.")
    start, end = period()
    with edit_edition(start, end) as (path, edition):
        message = execute_stage(edition, stage, save=lambda: write_json(path, edition))
    flash(message, "success")
    return redirect(url_for("dashboard", start=start, end=end))


@app.post("/generate")
@app.post("/generate/<code>")
@post_action
def generate_newspapers(code=None):
    codes = [edition_code(code)] if code else list(STATES)
    start, end = period()
    with edit_edition(start, end) as (path, edition):
        # A requested regeneration always refreshes the PDF, not scraping or AI copy.
        invalidate(edition, "generate", codes)
        message = generate_all(edition, codes, save=lambda: write_json(path, edition))
    flash(message, "success")
    return redirect(url_for("dashboard", start=start, end=end))


@app.route("/sources", methods=["GET", "POST"])
def source_manager():
    start, end = period()
    with STORE_LOCK:
        sources = load_sources()
        if request.method == "POST":
            try:
                source = validate_source(request.form.get("name", ""), request.form.get("url", ""),
                                         request.form.get("category", "national"), request.form.get("state", "ALL"),
                                         request.form.get("source_type", "rss"))
                source_id = request.form.get("source_id")
                existing = next((item for item in sources if item["id"] == source_id), None)
                if source_id and existing is None:
                    abort(404, "Source not found.")
                if any(item.get("url", "").rstrip("/") == source["url"].rstrip("/")
                       and item["id"] != source_id for item in sources):
                    raise ValueError("This source URL is already configured.")
                if existing:
                    source["id"], source["active"] = existing["id"], existing["active"]
                    existing.update(source)
                else:
                    sources.append(source)
                save_sources(sources)
                flash("Source saved.", "success")
            except ValueError as exc:
                flash(str(exc), "error")
            return redirect(url_for("source_manager", start=start, end=end))
        editing = next((source for source in sources if source["id"] == request.args.get("edit")), None)
    return render_template("sources.html", sources=sources, editing=editing)


@app.post("/sources/<source_id>/<action>")
@post_action
def change_source(source_id, action):
    if action not in {"toggle", "delete"}:
        abort(404)
    with STORE_LOCK:
        sources = load_sources()
        source = next((item for item in sources if item["id"] == source_id), None)
        if source is None:
            abort(404, "Source not found.")
        if action == "toggle":
            source["active"] = not source["active"]
        else:
            sources.remove(source)
        save_sources(sources)
    flash("Source updated." if action == "toggle" else "Source deleted.", "success")
    start, end = period()
    return redirect(url_for("source_manager", start=start, end=end))


@app.get("/fetch-results")
def fetch_results():
    _, edition = get_edition(*period())
    return render_template("fetch_results.html", edition=edition, results=edition.get("fetch_results"))


@app.get("/news")
def news_library():
    _, edition = get_edition(*period())
    stories = edition["stories"]
    filters = {key: request.args.get(key, "") for key in ("q", "category", "state", "status")}
    if filters["q"]:
        query = filters["q"].casefold()
        stories = [story for story in stories if query in f"{story['title']} {story['body']}".casefold()]
    for key in ("category", "state"):
        if filters[key]:
            stories = [story for story in stories if story[key] == filters[key]]
    if filters["status"]:
        stories = [story for story in stories if story["editorial_status"] == filters["status"]]
    return render_template("news.html", edition=edition, stories=stories, filters=filters)


@app.route("/manual/add", methods=["GET", "POST"])
@post_action
def add_manual_item():
    start, end = period()
    if request.method == "GET":
        return render_template("story.html", story=None)
    fields = form_story_fields()
    if not fields["published_date"]:
        raise ValueError("Confirm a publication date for manual content.")
    with edit_edition(start, end) as (_, edition):
        item = normalize_story({**fields, "id": uuid.uuid4().hex, "content_origin": "manual", "source": "manual"})
        summary = request.form.get("summary", "").strip()
        if summary:
            item.update(summary=summary, processed_title=fields["title"], processed_body=fields["body"], copy_edited=True)
        image = request.files.get("image")
        if image and image.filename:
            item["image"] = upload_image(image)
        edition["stories"].append(item)
        invalidate(edition, "validate")
    flash("Manual story added. Run validation before publication.", "success")
    return redirect(url_for("news_library", start=start, end=end))


@app.route("/news/<story_id>", methods=["GET", "POST"])
@post_action
def edit_story(story_id):
    start, end = period()
    if request.method == "GET":
        _, edition = get_edition(start, end)
        return render_template("story.html", story=story_by_id(edition, story_id))
    fields = form_story_fields()
    status = request.form.get("editorial_status", "included")
    if status not in {"included", "review", "excluded"}:
        raise ValueError("Choose included, review or excluded.")
    with edit_edition(start, end) as (_, edition):
        story = story_by_id(edition, story_id)
        old_title = story.get("processed_title") or story["title"]
        old_body = story.get("processed_body") or story["body"]
        summary = request.form.get("summary", "").strip()
        copy_changed = (fields["title"], fields["body"], summary) != (old_title, old_body, story.get("summary", ""))
        classification_changed = (story["category"], story["state"]) != (fields["category"], fields["state"])
        if not copy_changed:
            fields.pop("title")
            fields.pop("body")
        story.update(fields, editorial_status=status, review_hold=status == "review")
        if classification_changed or request.form.get("confirm_classification"):
            story["classification_edited"] = True
            story.pop("classification_review", None)
        if copy_changed:
            story.update(processed_title=fields["title"], processed_body=fields["body"], summary=summary,
                         copy_edited=True)
        if story.get("url"):
            reference = {"name": story["source_name"], "url": story["url"]}
            if reference not in story["references"]:
                story["references"].append(reference)
        image = request.files.get("image")
        if image and image.filename:
            story["image"] = upload_image(image)
        elif request.form.get("remove_image"):
            story.update(image=None, image_url=None, cached_image=None)
        invalidate(edition, "validate")
    flash("Story saved. Original source text and manual edits are preserved.", "success")
    return redirect(url_for("edit_story", story_id=story_id, start=start, end=end))


@app.route("/translations")
def translations():
    _, edition = get_edition(*period())
    language = request.args.get("language", "kn")
    languages = {info["language_code"]: info["language"] for info in STATES.values()}
    if language not in languages:
        abort(404, "Unknown language.")
    stories = [story for story in eligible_stories(edition) if language in required_languages(story)]
    return render_template("translations.html", stories=stories, language=language, languages=languages)


@app.route("/translations/<story_id>/<language>", methods=["GET", "POST"])
@post_action
def edit_translation(story_id, language):
    start, end = period()
    _, edition = get_edition(start, end)
    story = story_by_id(edition, story_id)
    if language not in required_languages(story):
        abort(404, "This language does not belong to the story's editions.")
    languages = {info["language_code"]: info["language"] for info in STATES.values()}
    if request.method == "GET":
        return render_template("translation_edit.html", story=story, language=language,
                               language_name=languages[language], translation=story["translations"].get(language, {}))
    values = {key: request.form.get(key, "").strip() for key in ("title", "body", "summary", "image_caption")}
    validate_translation(values, language)
    with edit_edition(start, end) as (_, edition):
        story = story_by_id(edition, story_id)
        story["translations"][language] = {**values, "edited": True, "needs_review": False,
                                            "source_hash": copy_hash(story)}
        codes = [code for code in STATES if STATES[code]["language_code"] == language
                 and (story["category"] != "local" or story["state"] == code)]
        invalidate(edition, "translate", codes)
    flash("Translation saved. Run Translate to confirm all required stories are ready.", "success")
    return redirect(url_for("edit_translation", story_id=story_id, language=language, start=start, end=end))


@app.route("/templates", methods=["GET", "POST"])
@post_action
def template_selection():
    from modules.newspaper import TEMPLATES
    start, end = period()
    if request.method == "GET":
        _, edition = get_edition(start, end)
        return render_template("template_selection.html", edition=edition, designs=TEMPLATES)
    settings = {}
    banner_title = request.form.get("banner_title", "SA News").strip()[:120]
    banner_note = request.form.get("banner_note", "").strip()[:240]
    if not banner_title:
        raise ValueError("The banner needs a title.")
    banner_file = request.files.get("banner_image")
    banner_image = upload_image(banner_file) if banner_file and banner_file.filename else None
    for code in STATES:
        template = request.form.get(f"template_{code}", "classic")
        masthead = request.form.get(f"masthead_{code}", "").strip()
        if template not in TEMPLATES or not masthead or len(masthead) > 150:
            raise ValueError("Choose a valid design and a masthead of 1 to 150 characters for each edition.")
        settings[code] = {"template": template, "masthead": masthead,
                          "banner_title": banner_title, "banner_note": banner_note}
    with edit_edition(start, end) as (_, edition):
        for code in STATES:
            item = edition["editions"][code]
            if banner_file and banner_file.filename:
                settings[code]["banner_image"] = banner_image
            elif request.form.get("remove_banner"):
                settings[code]["banner_image"] = None
            changed = any(item[key] != value for key, value in settings[code].items())
            item.update(settings[code])
            if changed:
                invalidate(edition, "generate", [code])
    flash("Newspaper designs saved.", "success")
    return redirect(url_for("template_selection", start=start, end=end))


@app.get("/preview/<code>")
def preview_newspaper(code):
    from modules.newspaper import render_newspaper
    edition_code(code)
    _, edition = get_edition(*period())
    if not stage_done(edition, "arrange", [code]):
        raise ValueError(f"Run Arrange content for {code} before previewing.")
    return render_newspaper(edition, code)


def output_file(edition, code):
    item = edition["editions"][code]
    name = item.get("file")
    if item["status"] != "Generated" or not name or Path(name).name != name:
        raise ValueError(f"Generate the {code} newspaper first.")
    path = OUTPUT_DIR / name
    if not path.is_file():
        raise ValueError("Temporary PDF is missing. Regenerate this edition.")
    return path


@app.get("/downloads")
def downloads():
    _, edition = get_edition(*period())
    return render_template("downloads.html", edition=edition)


@app.get("/downloads/<code>")
def download_newspaper(code):
    edition_code(code)
    _, edition = get_edition(*period())
    return send_file(output_file(edition, code), mimetype="application/pdf",
                     as_attachment=request.args.get("inline") != "1")


@app.get("/pdf/<code>")
def pdf_preview(code):
    edition_code(code)
    _, edition = get_edition(*period())
    output_file(edition, code)
    return render_template("pdf_preview.html", code=code)


@app.get("/downloads-all")
def download_all():
    _, edition = get_edition(*period())
    files = [output_file(edition, code) for code in STATES]
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, path.name)
    buffer.seek(0)
    return send_file(buffer, mimetype="application/zip", as_attachment=True,
                     download_name=f"newspapers_{edition['period_start']}_{edition['period_end']}.zip")


@app.get("/images/<kind>/<filename>")
def story_image(kind, filename):
    folders = {"upload": UPLOAD_DIR, "cached": IMAGE_DIR}
    if kind not in folders or Path(filename).name != filename or not filename.endswith(".jpg"):
        abort(404)
    path = folders[kind] / filename
    if not path.is_file():
        abort(404)
    return send_file(path, mimetype="image/jpeg")


@app.post("/reset-temporary")
@post_action
def reset_temporary():
    with STORE_LOCK:
        for folder in (UPLOAD_DIR, IMAGE_DIR, OUTPUT_DIR):
            for path in folder.iterdir():
                if path.is_file() and path.name != ".gitkeep":
                    path.unlink()
        for path in DATA_DIR.glob("edition_*.json"):
            record = read_json(path, {})
            _, edition = get_edition(record.get("period_start"), record.get("period_end"))
            invalidate(edition, "arrange")
            write_json(path, edition)
    flash("Temporary images and PDFs cleared. Edition JSON and article text were kept.", "success")
    return redirect(url_for("dashboard", start=period()[0], end=period()[1]))


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/progress")
def progress():
    return dict(PROGRESS)


@app.errorhandler(ValueError)
def invalid_input(error):
    return render_template("error.html", message=str(error)), 400


@app.errorhandler(HTTPException)
def http_error(error):
    return render_template("error.html", message=error.description), error.code


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=os.getenv("FLASK_DEBUG") == "1")
