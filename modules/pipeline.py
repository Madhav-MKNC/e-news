"""Synchronous stages with persistent results and explicit prerequisites."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from difflib import SequenceMatcher
import re

from bs4 import BeautifulSoup

from config import CATEGORIES, STAGES, STATES, now
from modules.ai import ask_json
from modules.images import cache_image
from modules.scraper import fetch_edition_news
from modules.scraper.service import _canonical_url, publication_date
from modules.scraper.sources import load_sources, save_sources
from modules.store import eligible_stories, fingerprint, invalidate, stage_done

STAGE_KEYS = [key for key, _ in STAGES]
AI_WORKERS = 6
CHUNK_WORKERS = 2
IMAGE_WORKERS = 6
# In-process progress for the dashboard; cleared when a stage ends.
PROGRESS = {"stage": None, "done": 0, "total": 0}


def _track(stage, done=None, total=None):
    PROGRESS["stage"] = stage
    if total is not None:
        PROGRESS["total"] = total
        PROGRESS["done"] = 0
    if done is not None:
        PROGRESS["done"] = done


def _clear_progress():
    PROGRESS.update(stage=None, done=0, total=0)
# Bound each paper to a practical number of stories and AI calls.
SECTION_LIMITS = {"local": 6, "national": 5, "international": 3}
# Free-tier Groq allows 8000 tokens/minute, so send excerpts and limit the classify pool.
CLASSIFY_POOL = {"local": 15, "national": 25, "international": 15}
BODY_INPUT = 6000
LEAD_INPUT = 2000


def _excerpt(text, limit):
    text = (text or "").strip()
    return text[:limit]


def candidate_pool(edition):
    groups = {}
    for story in eligible_stories(edition):
        groups.setdefault((story.get("source_category", "national"), story.get("source_state", "ALL")), []).append(story)
    pool = []
    for (category, _), items in groups.items():
        items.sort(key=lambda story: story.get("published_date", ""), reverse=True)
        pool.extend(items[:CLASSIFY_POOL.get(category, 15)])
    return pool


def select_stories(edition, code):
    stories = eligible_stories(edition, code)
    # Highest priority first, then most recent.
    stories.sort(key=lambda story: story.get("published_date", ""), reverse=True)
    stories.sort(key=lambda story: -int(story.get("priority", 0)))
    selected = []
    for category, limit in SECTION_LIMITS.items():
        selected.extend([story for story in stories if story["category"] == category][:limit])
    return selected


def copy_hash(story):
    return fingerprint({"title": story.get("processed_title") or story["title"],
                        "body": story.get("processed_body") or story["body"],
                        "summary": story.get("summary", ""),
                        "image_caption": story.get("image_caption", "")})


def required_languages(story, codes=None):
    codes = list(codes or STATES)
    if story["category"] == "local":
        return {STATES[story["state"]]["language_code"]} if story["state"] in codes else set()
    return {STATES[code]["language_code"] for code in codes}


def _text(value):
    text = BeautifulSoup(value or "", "html.parser").get_text("\n", strip=True)
    return "\n\n".join(re.sub(r"[ \t]+", " ", part).strip() for part in text.splitlines() if part.strip())


def _result_copy(result, fields):
    if any(not isinstance(result.get(field), str) or not result[field].strip() for field in fields):
        raise ValueError("AI response is missing required headline or content fields. Retry the stage.")
    return {field: _text(result.get(field, "")) for field in ("title", "body", "summary", "image_caption")}


def validate_translation(copy, language):
    ranges = SCRIPT_RANGES
    first, last = ranges[language]
    for key in ("title", "body", "summary"):
        if not isinstance(copy.get(key), str) or not copy[key].strip():
            raise ValueError("Translated headline, summary and article text are required.")
        if not any(first <= ord(char) <= last and char.isalpha() for char in copy[key]):
            raise ValueError(f"Translation {key} must use the target language's native script.")
    return copy


def _same_story(first, second):
    if first["content_origin"] == "manual" or second["content_origin"] == "manual":
        return False
    if first.get("url") and _canonical_url(first["url"]) == _canonical_url(second.get("url", "")):
        return True
    # Keep unrelated stories and different states separate, even with similar headlines.
    if first.get("published_date") != second.get("published_date") or first.get("state") != second.get("state"):
        return False
    normalize = lambda value: re.sub(r"[^\w\s]", "", value.lower()).strip()
    a, b = normalize(first["original_title"]), normalize(second["original_title"])
    if not a or not b:
        return False
    if a == b:
        return True
    words_a, words_b = set(a.split()), set(b.split())
    if min(len(words_a), len(words_b)) < 4:
        return False
    overlap = len(words_a & words_b) / max(1, len(words_a | words_b))
    title_similarity = SequenceMatcher(None, a, b).ratio()
    body_a, body_b = normalize(first["original_body"][:4000]), normalize(second["original_body"][:4000])
    body_similarity = SequenceMatcher(None, body_a, body_b).ratio() if body_a and body_b else 0
    return ((title_similarity >= 0.92 and overlap >= 0.75)
            or (title_similarity >= 0.6 and body_similarity >= 0.88)
            or (overlap >= 0.65 and body_similarity >= 0.8))


def validate_stories(edition):
    kept, review, duplicates, excluded = [], 0, 0, 0
    for story in edition["stories"]:
        if story["editorial_status"] == "excluded":
            excluded += 1
            continue
        published = publication_date(story.get("published_date"))
        story["published_date"] = published
        reason = ""
        if story.get("review_hold"):
            reason = "Held for editorial review. Select included when ready."
        elif story.get("classification_review"):
            reason = "Confirm this story's category and state in Story Editor."
        elif not published:
            reason = "Publication date is missing or unclear. Confirm it in Story Editor."
        elif not edition["period_start"] <= published <= edition["period_end"]:
            reason = "Publication date is outside the selected coverage period."
        elif not story["title"].strip() or not story["body"].strip():
            reason = "Headline and article text are required."
        if reason:
            story.update(editorial_status="review", review_reason=reason)
            review += 1
            continue
        duplicate = next((item for item in kept if _same_story(item, story)), None)
        if duplicate:
            references = duplicate.setdefault("references", [])
            for reference in story.get("references", []):
                if reference not in references:
                    references.append(reference)
            # Keep every original record available for review; exclude duplicate copy only.
            story.update(editorial_status="duplicate", duplicate_of=duplicate["id"],
                         review_reason=f"Duplicate coverage of {duplicate['title']}")
            duplicates += 1
        else:
            story.update(editorial_status="included", review_reason="")
            story.pop("duplicate_of", None)
            kept.append(story)
    return f"{len(kept)} eligible stories; {review} held for review; {duplicates} duplicates; {excluded} excluded."


def _fetch(edition, save):
    sources = load_sources()
    if not any(source.get("active", True) for source in sources):
        raise ValueError("No enabled news sources. Add an RSS feed or website in Source Manager.")
    reference_count = sum(len(story["references"]) for story in edition["stories"])
    stories, stats = fetch_edition_news(sources, edition["period_start"], edition["period_end"], edition["stories"])
    edition["stories"].extend(stories)
    edition["fetch_results"] = stats
    for result in stats["source_results"]:
        source = next(item for item in sources if item["id"] == result["id"])
        source["last_fetch"] = {**result, "at": now().isoformat()}
    save_sources(sources)
    if stories:
        invalidate(edition, "validate")
    elif sum(len(story["references"]) for story in edition["stories"]) > reference_count:
        invalidate(edition, "arrange")
    save()
    if stats["source_results"] and all(result["errors"] and result["found"] == 0 for result in stats["source_results"]):
        raise ValueError("All sources failed. Check Fetch Results or Source Manager for errors.")
    errors = sum(len(result["errors"]) for result in stats["source_results"])
    return f"{stats['articles_added']} new stories; {stats['held_for_review']} held for review; {errors} fetch errors."


def _classify(edition, save):
    stories = candidate_pool(edition)
    if not stories:
        raise ValueError("No eligible stories. Review publication dates and include valid content first.")
    targets = []
    for story in stories:
        if story.get("classification_edited"):
            if story["category"] not in CATEGORIES or (story["category"] == "local" and story["state"] not in STATES):
                raise ValueError(f"Correct the category and state for '{story['title']}'.")
            continue
        identity = fingerprint([story["title"], story["body"], story["source_category"], story["source_state"]])
        if story.get("classification_hash") == identity:
            continue
        targets.append((story, identity))

    def classify(item):
        story, identity = item
        result = ask_json(
            "Classify this news by its actual content, not just the source label. Return "
            '{"category":"local|national|international","state":"KA|KL|TN|TS|AP|ALL","reason":"brief reason"}. '
            "Local means primarily relevant to one listed Indian state. National means India-wide. "
            "International means events outside India. If a local story is about an unlisted state, "
            'return category="local", state="OTHER" so it is held for review. Never invent facts.',
            {"title": story["title"], "body": _excerpt(story["body"], LEAD_INPUT),
             "source_category": story["source_category"], "source_state": story["source_state"]},
        )
        return story, identity, result

    changed, held = 0, 0
    _track("Classifying", total=len(targets))
    with ThreadPoolExecutor(max_workers=AI_WORKERS) as pool:
        futures = [pool.submit(classify, item) for item in targets]
        for future in as_completed(futures):
            story, identity, result = future.result()
            category, state = result.get("category"), result.get("state")
            if category not in CATEGORIES:
                raise ValueError("AI returned an invalid category. Retry classification.")
            if category == "local" and state not in STATES:
                story.update(editorial_status="review", classification_review=True,
                             review_reason="Local story is not assigned to one of the five states.")
                held += 1
            else:
                story.update(category=category, state=state if category == "local" else "ALL")
            story["classification_hash"] = identity
            changed += 1
            _track("Classifying", done=changed + held)
            save()
    return f"{changed} classifications updated; {held} stories held for review. Manual corrections preserved."


def _process(edition, save):
    # Classification can reveal duplicate coverage previously assigned to different sections.
    validate_stories(edition)
    chosen = {}
    for code in STATES:
        for story in select_stories(edition, code):
            chosen[story["id"]] = story
    stories = list(chosen.values())
    if not stories:
        raise ValueError("No classified stories are eligible for processing.")
    processed = 0
    targets = []
    for story in stories:
        identity = fingerprint([story["title"], story["body"]])
        if story.get("copy_edited"):
            story["processed_title"] = _text(story["processed_title"] or story["title"])
            story["processed_body"] = _text(story["processed_body"] or story["body"])
            story["summary"] = _text(story.get("summary") or story["processed_body"].split("\n\n")[0])
            story["processing_hash"] = identity
            continue
        if story.get("processing_hash") == identity and story.get("processed_body"):
            continue
        targets.append((story, identity))

    def process_story(item):
        story, identity = item
        result = ask_json(
            "Prepare factual newspaper copy from only the supplied article. Remove navigation, adverts, repetition and boilerplate. "
            "Write a concise headline, a 1-2 sentence summary and readable short paragraphs in the source language. "
            "Keep the article copy under 350 words. "
            "Keep all important names, locations, dates and numbers. Do not invent or fact-check with unstated knowledge. "
            "No invented quotes. Return JSON with title, summary, body. Preserve source meaning.",
            {"title": _text(story["title"]), "body": _excerpt(_text(story["body"]), BODY_INPUT)},
        )
        return story, identity, _result_copy(result, ("title", "body", "summary"))

    _track("Cleaning stories", total=len(targets))
    with ThreadPoolExecutor(max_workers=AI_WORKERS) as pool:
        futures = [pool.submit(process_story, item) for item in targets]
        for future in as_completed(futures):
            story, identity, copy = future.result()
            story.update(processed_title=copy["title"], processed_body=copy["body"], summary=copy["summary"],
                         processing_hash=identity)
            processed += 1
            _track("Cleaning stories", done=processed)
            save()
    return f"{processed} stories processed. Existing results and manual edits reused."


def _chunks(text, size=1500):
    paragraphs = [part.strip() for part in text.split("\n") if part.strip()]
    chunks, current = [], ""
    for paragraph in paragraphs:
        while len(paragraph) > size:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(paragraph[:size])
            paragraph = paragraph[size:]
        if len(current) + len(paragraph) + 1 > size and current:
            chunks.append(current)
            current = ""
        current = f"{current}\n{paragraph}".strip()
    if current:
        chunks.append(current)
    return chunks


SCRIPT_RANGES = {"kn": (0x0C80, 0x0CFF), "ml": (0x0D00, 0x0D7F),
                 "ta": (0x0B80, 0x0BFF), "te": (0x0C00, 0x0C7F)}


def has_script(text, language):
    first, last = SCRIPT_RANGES[language]
    return any(first <= ord(char) <= last and char.isalpha() for char in text or "")


def _translate_copy(story, language, language_name):
    chunks = _chunks(story["processed_body"]) or [""]
    # One call returns the headline, summary and first body chunk, avoiding an extra round trip.
    first = ask_json(
        f"Translate this factual newspaper copy into natural {language_name} newspaper language. "
        "Keep names, places, dates, numbers and meaning intact. Do not add facts or commentary. "
        "If the input is already in the target language, clean it without changing meaning. "
        "Use the target script, not transliteration. Translate the body part completely. "
        "Return JSON with title, summary, image_caption, body.",
        {"title": story["processed_title"], "summary": _excerpt(story["summary"], 800),
         "image_caption": story.get("image_caption", "")[:300], "body": chunks[0]},
    )
    bodies = []
    if isinstance(first.get("body"), str) and first["body"].strip():
        bodies.append(_text(first["body"]))
    rest = chunks[1:]
    if rest:
        with ThreadPoolExecutor(max_workers=min(CHUNK_WORKERS, len(rest))) as pool:
            bodies.extend(pool.map(lambda chunk: _translate_chunk(chunk, language, language_name), rest))
    if not bodies:
        raise ValueError(f"AI returned no {language_name} article text. Retry the stage.")
    return {"title": _text(first.get("title", "")), "summary": _text(first.get("summary", "")),
            "body": "\n\n".join(bodies), "image_caption": _text(first.get("image_caption", ""))}


def _translate_chunk(chunk, language, language_name):
    for attempt in range(2):
        instruction = (
            f"Translate this part of a newspaper article into natural {language_name}. "
            "Preserve every name, place, date, number and fact. Do not summarise or add commentary. "
            'Return JSON with one key "body" containing the translated text.'
        )
        if attempt:
            instruction += f" The previous answer was not written in the {language_name} script. Reply only in {language_name} script."
        result = ask_json(instruction, {"body": chunk})
        body = _text(result.get("body", "") if isinstance(result.get("body"), str) else "")
        if body and (has_script(body, language) or len(re.findall(r"[A-Za-z]{3,}", chunk)) < 4):
            return body
    raise ValueError(f"AI did not return {language_name} script for part of '{chunk[:60]}'. Retry the stage or edit the translation.")


def _translate(edition, codes, save):
    chosen = {}
    for code in codes:
        for story in select_stories(edition, code):
            chosen.setdefault(story["id"], story)
    stories = list(chosen.values())
    if not stories:
        raise ValueError("No stories are eligible for the selected editions.")
    translated = 0
    languages = {info["language_code"]: info["language"] for info in STATES.values()}
    targets, held = [], []
    for story in stories:
        identity = copy_hash(story)
        for language in sorted(required_languages(story, codes)):
            current = story["translations"].get(language, {})
            if current.get("source_hash") == identity and current.get("title") and current.get("body"):
                continue
            if current.get("edited"):
                current["needs_review"] = True
                held.append(f"Source copy changed for '{story['title']}'. Review and save its edited {languages[language]} translation.")
                continue
            targets.append((story, language, identity))

    def translate(item):
        story, language, identity = item
        copy = validate_translation(_translate_copy(story, language, languages[language]), language)
        return story, language, identity, copy

    _track("Translating", total=len(targets))
    with ThreadPoolExecutor(max_workers=AI_WORKERS) as pool:
        futures = [pool.submit(translate, item) for item in targets]
        for future in as_completed(futures):
            story, language, identity, copy = future.result()
            story["translations"][language] = {**copy, "source_hash": identity, "edited": False, "needs_review": False}
            translated += 1
            _track("Translating", done=translated)
            save()
    if held:
        save()
        raise ValueError(held[0])
    return f"{translated} translations created. Shared Telugu copy reused for TS and AP."


def _arrange(edition, codes, save):
    warnings, arranged = [], 0
    for code in codes:
        stories = select_stories(edition, code)
        if not stories:
            raise ValueError(f"No eligible stories for {code}. Add local or shared news first.")
        language = STATES[code]["language_code"]
        for story in stories:
            translation = story["translations"].get(language, {})
            if translation.get("source_hash") != copy_hash(story) or not translation.get("body"):
                raise ValueError(f"Run translation for {code}; '{story['title']}' has no current {STATES[code]['language']} copy.")
        with ThreadPoolExecutor(max_workers=IMAGE_WORKERS) as pool:
            for warning in pool.map(cache_image, stories):
                if warning:
                    warnings.append(warning)
        edition["editions"][code]["story_ids"] = [story["id"] for story in stories]
        arranged += len(stories)
        save()
    edition["image_warnings"] = warnings
    return f"{arranged} story placements across {len(codes)} editions; {len(warnings)} optional images unavailable."


def execute_stage(edition, stage, codes=None, save=lambda: None):
    if stage not in STAGE_KEYS:
        raise ValueError("Unknown pipeline stage.")
    codes = list(codes or STATES)
    if any(code not in STATES for code in codes):
        raise ValueError("Choose a valid state edition.")
    try:
        if stage not in {"fetch", "validate"}:
            previous = STAGE_KEYS[STAGE_KEYS.index(stage) - 1]
            scope = codes if previous in {"translate", "arrange"} else None
            if not stage_done(edition, previous, scope):
                raise ValueError(f"Run '{dict(STAGES)[previous]}' first for the selected editions.")
        if stage == "validate" and not edition["stories"]:
            raise ValueError("No content to validate. Fetch news or add a manual story first.")
        if stage in {"validate", "classify", "process", "translate", "arrange"}:
            next_stage = STAGE_KEYS[STAGE_KEYS.index(stage) + 1]
            invalidate(edition, next_stage, codes if stage in {"translate", "arrange"} else None)
        if stage == "fetch":
            message = _fetch(edition, save)
        elif stage == "validate":
            message = validate_stories(edition)
        elif stage == "classify":
            message = _classify(edition, save)
        elif stage == "process":
            message = _process(edition, save)
        elif stage == "translate":
            message = _translate(edition, codes, save)
        elif stage == "arrange":
            message = _arrange(edition, codes, save)
        else:
            from modules.newspaper import generate_pdfs
            def generated(code, metadata):
                edition["editions"][code].update(metadata)
                save()
            generated_files = generate_pdfs(edition, codes, generated)
            message = f"{len(generated_files)} newspapers generated."
        edition["stage_status"][stage] = "Completed"
        if stage in {"translate", "arrange", "generate"}:
            scope = set(edition["stage_scope"].get(stage, [])) | set(codes)
            edition["stage_scope"][stage] = sorted(scope)
        edition["logs"].append({"stage": stage, "status": "Completed", "message": message, "at": now().isoformat()})
        save()
        _clear_progress()
        return message
    except Exception as exc:
        edition["stage_status"][stage] = "Failed"
        if stage in {"translate", "arrange", "generate"}:
            remaining = set(edition["stage_scope"].get(stage, [])) - set(codes)
            edition["stage_scope"][stage] = sorted(remaining)
        edition["logs"].append({"stage": stage, "status": "Failed", "message": str(exc), "at": now().isoformat()})
        save()
        _clear_progress()
        raise


def generate_all(edition, codes=None, save=lambda: None):
    codes = list(codes or STATES)
    # Manual-only editions can run without sources; fetch remains available independently.
    if not stage_done(edition, "fetch") and (any(source.get("active", True) for source in load_sources())
                                            or not edition["stories"]):
        execute_stage(edition, "fetch", codes, save)
    for stage in STAGE_KEYS[1:]:
        scope = codes if stage in {"translate", "arrange", "generate"} else None
        if not stage_done(edition, stage, scope):
            execute_stage(edition, stage, codes, save)
    return f"Generated {len(codes)} edition(s); existing valid stage results reused."
