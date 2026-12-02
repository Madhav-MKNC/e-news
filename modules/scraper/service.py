"""RSS and website collection with publication-date review and source attribution."""
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from html import unescape
import json
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup
import feedparser

from config import TIMEZONE, now
from modules.http import fetch_url
from modules.store import normalize_story, validate_period

TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid"}
MAX_ARTICLES_PER_SOURCE = 20


def _canonical_url(url):
    parts = urlsplit((url or "").strip())
    query = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
             if not key.lower().startswith("utm_") and key.lower() not in TRACKING_PARAMS]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"),
                       urlencode(sorted(query)), ""))


def publication_date(value):
    if not value:
        return None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        return value.isoformat()
    else:
        raw = str(value).strip()
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            try:
                parsed = parsedate_to_datetime(raw)
            except (TypeError, ValueError, OverflowError):
                return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=TIMEZONE)
    return parsed.astimezone(TIMEZONE).date().isoformat()


def _entry_date(entry):
    # An updated timestamp is not proof of the original publication date.
    for key in ("published", "pubDate", "date"):
        result = publication_date(entry.get(key))
        if result:
            return result
    value = entry.get("published_parsed")
    if value:
        try:
            return datetime(*value[:6], tzinfo=timezone.utc).astimezone(TIMEZONE).date().isoformat()
        except (TypeError, ValueError):
            pass
    return None


def _clean_text(value):
    text = BeautifulSoup(unescape(value or ""), "html.parser").get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text).strip()


def _entry_image(entry):
    for item in entry.get("media_content", []) + entry.get("media_thumbnail", []):
        if item.get("url"):
            return item["url"]
    for item in entry.get("links", []):
        if item.get("rel") == "enclosure" and item.get("type", "").startswith("image/"):
            return item.get("href")
    image = BeautifulSoup(entry.get("summary", ""), "html.parser").find("img")
    return image.get("src") if image else None


def _article_metadata(soup):
    dates = []
    for node in soup.select('meta[property="article:published_time"], meta[name="datePublished"], meta[itemprop="datePublished"], time[itemprop="datePublished"]'):
        value = publication_date(node.get("content") or node.get("datetime") or node.get_text())
        if value:
            dates.append(value)

    def collect(value):
        if isinstance(value, list):
            for item in value:
                collect(item)
        elif isinstance(value, dict):
            kind = value.get("@type", [])
            kind = [kind] if isinstance(kind, str) else kind
            if any(item in {"NewsArticle", "Article", "ReportageNewsArticle", "BlogPosting"} for item in kind):
                result = publication_date(value.get("datePublished"))
                if result:
                    dates.append(result)
            if "@graph" in value:
                collect(value["@graph"])
    for node in soup.select('script[type="application/ld+json"]'):
        try:
            collect(json.loads(node.string or node.get_text()))
        except (TypeError, ValueError):
            pass
    dates = set(dates)
    image = soup.select_one('meta[property="og:image"]')
    title = soup.select_one('meta[property="og:title"]') or soup.find("h1") or soup.title
    return {"published_date": next(iter(dates)) if len(dates) == 1 else None,
            "date_unclear": len(dates) > 1,
            "image_url": image.get("content") if image else None,
            "title": (title.get("content") or title.get_text(" ", strip=True)) if title else ""}


def _extract_article(url, fallback="", html=None):
    try:
        import trafilatura
    except ImportError as exc:
        raise ValueError("Article extraction requires trafilatura. Install requirements.txt.") from exc
    if html is None:
        response = fetch_url(url)
        html, url = response.text, response.url
    soup = BeautifulSoup(html, "html.parser")
    metadata = _article_metadata(soup)
    extracted = trafilatura.extract(html, url=url, include_comments=False,
                                    include_tables=False, favor_precision=True)
    if not extracted:
        for node in soup(["script", "style", "nav", "footer", "header", "aside", "form"]):
            node.decompose()
        main = soup.find("article") or soup.find("main")
        extracted = "\n\n".join(node.get_text(" ", strip=True) for node in main.find_all("p")) if main else ""
    metadata["body"] = (extracted or fallback).strip()
    metadata["url"] = _canonical_url(url)
    if metadata["image_url"]:
        metadata["image_url"] = urljoin(url, metadata["image_url"])
    return metadata


def _website_entries(html, base_url):
    soup = BeautifulSoup(html, "html.parser")
    if _article_metadata(soup)["published_date"] and soup.find("h1"):
        return [{"link": base_url, "html": html}]
    nodes = soup.select('article a[href], main h2 a[href], main h3 a[href], h2 a[href], h3 a[href]')
    if not nodes:
        nodes = soup.select('main a[href]')
    urls, entries = set(), []
    for node in nodes:
        url = _canonical_url(urljoin(base_url, node.get("href", "")))
        if urlsplit(url).netloc != urlsplit(base_url).netloc or url == _canonical_url(base_url) or url in urls:
            continue
        if urlsplit(url).path.lower().endswith((".jpg", ".png", ".pdf", ".mp4")):
            continue
        urls.add(url)
        entries.append({"link": url, "title": node.get_text(" ", strip=True)})
        if len(entries) == 30:
            break
    return entries


def _load_source(source):
    """Return (source, response_url, entries, error). Runs inside a worker thread."""
    try:
        response = fetch_url(source.get("url") or source["feed_url"])
        if source.get("source_type", "rss") == "website":
            entries = _website_entries(response.text, response.url)
            if not entries:
                return source, response.url, [], "No article links found. Use an RSS feed or an article-list page."
        else:
            feed = feedparser.parse(response.content)
            if feed.bozo and not feed.entries:
                return source, response.url, [], "The source did not return a valid RSS/Atom feed."
            entries = feed.entries
        return source, response.url, entries, None
    except Exception as exc:
        return source, "", [], str(exc)


def _extract_job(job):
    try:
        return job, _extract_article(job["url"], job["summary"], job.get("html")), None
    except Exception as exc:
        return job, {"title": job["title"], "body": job["summary"], "published_date": None,
                     "date_unclear": False, "image_url": None, "url": job["url"]}, str(exc)


def fetch_edition_news(sources, start, end, existing_stories):
    """Fetch enabled sources concurrently, merging references without overwriting editorial work."""
    start, end = validate_period(start, end)
    known = {_canonical_url(story.get("url")): story for story in existing_stories if story.get("url")}
    active = [item for item in sources if item.get("active", True)]
    results = {}
    for source in active:
        results[source["id"]] = {"id": source["id"], "source": source["name"], "found": 0, "added": 0,
                                 "duplicates": 0, "held_for_review": 0, "skipped_outside_date": 0,
                                 "skipped_undated": 0, "errors": []}
    jobs, new_stories = [], []
    planned = {}
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(active)))) as pool:
        loaded = list(pool.map(_load_source, active))
    for source, response_url, entries, error in loaded:
        result = results[source["id"]]
        if error:
            result["errors"].append(error)
            continue
        website = source.get("source_type", "rss") == "website"
        for entry in entries:
            result["found"] += 1
            if planned.get(source["id"], 0) >= MAX_ARTICLES_PER_SOURCE:
                break
            url = _canonical_url(urljoin(response_url, entry.get("link", "")))
            if not entry.get("link") or urlsplit(url).scheme not in {"http", "https"}:
                continue
            reference = {"name": source["name"], "url": url}
            existing = known.get(url)
            if existing is not None:
                references = existing.setdefault("references", [])
                if reference not in references:
                    references.append(reference)
                result["duplicates"] += 1
                continue
            published = None if website else _entry_date(entry)
            if published and not start <= published <= end:
                result["skipped_outside_date"] += 1
                continue
            job = {"source": source, "entry": entry, "url": url,
                   "title": _clean_text(entry.get("title", "")),
                   "summary": _clean_text(entry.get("summary", "") or entry.get("description", "")),
                   "published": published, "website": website, "html": entry.get("html"),
                   "references": [reference]}
            jobs.append(job)
            known[url] = job
            planned[source["id"]] = planned.get(source["id"], 0) + 1
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(jobs)))) as pool:
        extracted = list(pool.map(_extract_job, jobs))
    for job, article, error in extracted:
        source, result = job["source"], results[job["source"]["id"]]
        if error:
            result["errors"].append(f"Article extraction failed: {job['url']}: {error}")
        published, actual_date = job["published"], article["published_date"]
        if article["date_unclear"] or (actual_date and published and actual_date != published):
            published = None
        else:
            published = actual_date or published
        if published and not start <= published <= end:
            result["skipped_outside_date"] += 1
            continue
        title = job["title"] or _clean_text(article["title"])
        if not title:
            continue
        reason = "Publication date is missing or conflicting." if not published else ""
        if not article["body"]:
            reason = "Article text could not be extracted. Add content before publication."
        if reason:
            result["held_for_review"] += 1
            result["skipped_undated"] += int(not published)
        story = normalize_story({
            "id": sha256(job["url"].encode("utf-8")).hexdigest()[:20],
            "title": title, "body": article["body"], "published_date": published,
            "url": job["url"], "image_url": article["image_url"] or _entry_image(job["entry"]),
            "source_name": source["name"], "source_url": source.get("url") or source["feed_url"],
            "category": source["category"], "state": source.get("state", "ALL"),
            "source_category": source["category"], "source_state": source.get("state", "ALL"),
            "references": job["references"],
            "content_origin": "scraped", "fetched_at": now().isoformat(),
            "editorial_status": "review" if reason else "pending", "review_reason": reason,
        })
        new_stories.append(story)
        result["added"] += 1
    ordered = [results[source["id"]] for source in active]
    return new_stories, {
        "sources_checked": len(ordered), "articles_found": sum(item["found"] for item in ordered),
        "articles_added": len(new_stories), "duplicates": sum(item["duplicates"] for item in ordered),
        "skipped_outside_date": sum(item["skipped_outside_date"] for item in ordered),
        "held_for_review": sum(item["held_for_review"] for item in ordered),
        "source_results": ordered,
    }
