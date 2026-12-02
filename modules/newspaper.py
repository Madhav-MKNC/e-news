"""Standalone native-language HTML previews and paginated Chromium PDFs."""
import base64
from html import escape
import os
from pathlib import Path
import tempfile

from jinja2 import Environment, FileSystemLoader, select_autoescape
from playwright.sync_api import Error as PlaywrightError, sync_playwright

from config import BASE, FONT_DIR, IMAGE_DIR, NEWSPAPER_MAX_PAGES, OUTPUT_DIR, STATES, UPLOAD_DIR, now
from modules.store import eligible_stories

TEMPLATES = {
    "classic": {"name": "Classic", "description": "A3 broadsheet with a red SA News masthead, lead story and three columns.", "columns": 3},
    "compact": {"name": "Compact", "description": "A4 newspaper with a compact masthead and two columns.", "columns": 2},
}
LABELS = {
    "kn": {
        "local": "ರಾಜ್ಯ ಸುದ್ದಿ", "national": "ರಾಷ್ಟ್ರೀಯ ಸುದ್ದಿ", "international": "ಅಂತರರಾಷ್ಟ್ರೀಯ ಸುದ್ದಿ",
        "sources": "ಮೂಲಗಳು", "credit": "ಚಿತ್ರ ಕೃಪೆ", "coverage": "ವಾರದ ಅವಧಿ",
        "tagline": "ಜನರ ಧ್ವನಿ, ನಂಬಿಕೆಯ ಸುದ್ದಿ",
        "about_short": "ರಾಜ್ಯದ ಪ್ರಮುಖ ಸುದ್ದಿಗಳು ಒಂದೇ ವಾರಪತ್ರಿಕೆಯಲ್ಲಿ.",
        "cities_line": "ಬೆಂಗಳೂರು · ಮೈಸೂರು · ಮಂಗಳೂರು · ಹುಬ್ಬಳ್ಳಿ · ಬೆಳಗಾವಿ · ಕಲಬುರಗಿ",
        "edition_note": "ಈ ವಾರದ ಸುದ್ದಿ ಸಂಗ್ರಹ", "banner_contact": "ಜಾಹೀರಾತಿಗೆ: ads@sanews.in",
        "advertisement": "ಜಾಹೀರಾತು", "more_note": "ಹೆಚ್ಚಿನ ಸುದ್ದಿಗಳು ಮುಂದಿನ ಆವೃತ್ತಿಯಲ್ಲಿ",
        "about_title": "SA News ಬಗ್ಗೆ",
        "about_body": "SA News ನಿಮ್ಮ ರಾಜ್ಯದ ವಿಶ್ವಾಸಾರ್ಹ ವಾರಪತ್ರಿಕೆ. ಸ್ಥಳೀಯ, ರಾಷ್ಟ್ರೀಯ ಮತ್ತು ಅಂತಾರಾಷ್ಟ್ರೀಯ ಸುದ್ದಿಗಳು ಒಂದೇ ಸ್ಥಳದಲ್ಲಿ.",
        "week": "ವಾರದ ಅವಧಿ",
    },
    "ml": {
        "local": "പ്രാദേശിക വാർത്തകൾ", "national": "ദേശീയ വാർത്തകൾ", "international": "അന്താരാഷ്ട്ര വാർത്തകൾ",
        "sources": "ഉറവിടങ്ങൾ", "credit": "ചിത്രം", "coverage": "വാർത്താ കാലയളവ്",
        "tagline": "ജനങ്ങളുടെ ശബ്ദം, വിശ്വസ്തമായ വാർത്ത",
        "about_short": "സംസ്ഥാനത്തെ പ്രധാന വാർത്തകൾ ഒരു വാരപ്പത്രത്തിൽ.",
        "cities_line": "തിരുവനന്തപുരം · കൊച്ചി · കോഴിക്കോട് · തൃശൂർ · കണ്ണൂർ · കൊല്ലം",
        "edition_note": "ഈ ആഴ്ചയിലെ വാർത്താ സമാഹാരം", "banner_contact": "പരസ്യത്തിന്: ads@sanews.in",
        "advertisement": "പരസ്യം", "more_note": "കൂടുതൽ വാർത്തകൾ അടുത്ത ലക്കത്തിൽ",
        "about_title": "SA News കുറിച്ച്",
        "about_body": "SA News നിങ്ങളുടെ സംസ്ഥാനത്തിന്റെ വിശ്വസ്ത വാരപ്പത്രം. പ്രാദേശിക, ദേശീയ, അന്തർദേശീയ വാർത്തകൾ ഒരിടത്ത്.",
        "week": "വാർത്താ കാലയളവ്",
    },
    "ta": {
        "local": "மாநிலச் செய்திகள்", "national": "தேசியச் செய்திகள்", "international": "உலகச் செய்திகள்",
        "sources": "ஆதாரங்கள்", "credit": "படம்", "coverage": "செய்திக் காலம்",
        "tagline": "மக்கள் குரல், நம்பகமான செய்திகள்",
        "about_short": "மாநிலத்தின் முக்கிய செய்திகள் ஒரே வார இதழில்.",
        "cities_line": "சென்னை · கோயம்புத்தூர் · மதுரை · திருச்சி · சேலம் · திருநெல்வேலி",
        "edition_note": "இந்த வார செய்தித் தொகுப்பு", "banner_contact": "விளம்பரத்திற்கு: ads@sanews.in",
        "advertisement": "விளம்பரம்", "more_note": "மேலும் செய்திகள் அடுத்த இதழில்",
        "about_title": "SA News பற்றி",
        "about_body": "SA News உங்கள் மாநிலத்தின் நம்பகமான வார இதழ். உள்ளூர், தேசிய மற்றும் சர்வதேச செய்திகள் ஒரே இடத்தில்.",
        "week": "செய்திக் காலம்",
    },
    "te": {
        "local": "స్థానిక వార్తలు", "national": "జాతీయ వార్తలు", "international": "అంతర్జాతీయ వార్తలు",
        "sources": "మూలాలు", "credit": "చిత్ర సౌజన్యం", "coverage": "వార్తల కాలం",
        "tagline": "ప్రజల గొంతుక, నమ్మకమైన వార్తలు",
        "about_short": "రాష్ట్రానికి ముఖ్యమైన వార్తలు ఒకే వారపత్రికలో.",
        "cities_line": "హైదరాబాద్ · విజయవాడ · విశాఖపట్నం · వరంగల్ · గుంటూరు · తిరుపతి",
        "edition_note": "ఈ వారం వార్తల సారాంశం", "banner_contact": "ప్రకటనలకు: ads@sanews.in",
        "advertisement": "ప్రకటన", "more_note": "మరిన్ని వార్తలు తదుపరి సంచికలో",
        "about_title": "SA News గురించి",
        "about_body": "SA News మీ రాష్ట్రానికి నమ్మకమైన వారపత్రిక. స్థానిక, జాతీయ, అంతర్జాతీయ వార్తలు ఒకే చోట.",
        "week": "వార్తల కాలం",
    },
}
LOCAL_STATES = {"KA": "ಕರ್ನಾಟಕ", "KL": "കേരളം", "TN": "தமிழ்நாடு", "TS": "తెలంగాణ", "AP": "ఆంధ్రప్రదేశ్"}
JINJA = Environment(loader=FileSystemLoader(BASE / "templates"), autoescape=select_autoescape(["html"]))


def _font_data(language):
    path = FONT_DIR / f"{language}.ttf"
    if not path.is_file():
        raise ValueError("Indian-language fonts are missing. Run python setup_fonts.py before preview or PDF generation.")
    return base64.b64encode(path.read_bytes()).decode("ascii")


def _image_data(story):
    for key, folder in (("image", UPLOAD_DIR), ("cached_image", IMAGE_DIR)):
        name = story.get(key)
        if name and Path(name).name == name and Path(name).suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
            path = folder / name
            if path.is_file() and path.stat().st_size <= 8 * 1024 * 1024:
                mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}[path.suffix.lower()]
                return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"
    return None


def _banner_data(settings):
    name = settings.get("banner_image")
    if name and Path(name).name == name:
        path = UPLOAD_DIR / name
        if path.is_file() and path.stat().st_size <= 8 * 1024 * 1024:
            mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}.get(path.suffix.lower())
            if mime:
                return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"
    return None


def _story_view(story, language):
    translation = story.get("translations", {}).get(language, {})
    if not translation.get("title") or not translation.get("body") or translation.get("needs_review"):
        raise ValueError(f"Review the translation of '{story['title']}' before rendering.")
    references = story.get("references") or [{"name": story.get("source_name", ""), "url": story.get("url", "")}]
    references = [{"name": item.get("name", ""), "url": item.get("url", "")
                   if item.get("url", "").startswith(("https://", "http://")) else ""} for item in references]
    return {
        "id": story["id"], "title": translation["title"],
        "paragraphs": [part.strip() for part in translation["body"].split("\n") if part.strip()],
        "summary": translation.get("summary", ""), "image": _image_data(story),
        "caption": translation.get("image_caption", ""), "credit": story.get("image_credit", ""),
        "published_date": story["published_date"], "references": references,
        "category": story["category"],
    }


def render_newspaper(edition, code):
    if code not in STATES:
        raise ValueError("Unknown edition.")
    settings = edition["editions"][code]
    design = settings.get("template", "classic")
    if design not in TEMPLATES:
        raise ValueError("Choose a valid newspaper template.")
    language = STATES[code]["language_code"]
    labels = LABELS[language]
    stories = {story["id"]: story for story in eligible_stories(edition, code)}
    selected = [stories[story_id] for story_id in settings.get("story_ids", []) if story_id in stories]
    if not selected:
        raise ValueError(f"No arranged stories for {code}. Run Arrange content first.")
    for story in selected:
        story["_code"] = code
    ordered = sorted(selected, key=lambda story: ("local", "national", "international").index(story["category"]))
    lead_story = next((story for story in ordered if _image_data(story)), ordered[0])
    views = [_story_view(story, language) for story in ordered]
    lead = next(view for view in views if view["id"] == lead_story["id"])
    sections = {category: [] for category in ("local", "national", "international")}
    for view in views:
        if view["id"] != lead["id"]:
            sections[view["category"]].append(view)
    banner = {
        "title": settings.get("banner_title") or "SA News",
        "note": settings.get("banner_note") or labels["about_short"],
        "image": _banner_data(settings),
    }
    return JINJA.get_template("newspaper.html").render(
        code=code, language=language, state=LOCAL_STATES[code], masthead=settings["masthead"],
        start=edition["period_start"], end=edition["period_end"], design=design,
        columns=TEMPLATES[design]["columns"], lead=lead, sections=sections, labels=labels,
        banner=banner, max_pages=NEWSPAPER_MAX_PAGES,
        css=(BASE / "static" / "newspaper.css").read_text(encoding="utf-8"), font=_font_data(language))


def _save_text(path, text):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        handle.write(text)
        temporary = Path(handle.name)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def generate_pdfs(edition, codes, on_generated=None):
    documents = {code: render_newspaper(edition, code) for code in codes}
    generated = {}
    try:
        with sync_playwright() as playwright:
            browser = None
            # Prefer the bundled Chromium; fall back to installed Chrome without downloading.
            for options in ({}, {"channel": "chrome"}, {"channel": "msedge"}):
                try:
                    options = {**options, "headless": True}
                    browser = playwright.chromium.launch(**options)
                    break
                except PlaywrightError:
                    continue
            if browser is None:
                raise ValueError("No Chromium-based browser available. Install Google Chrome or run python -m playwright install chromium.")
            try:
                for code, html in documents.items():
                    design = edition["editions"][code]["template"]
                    basename = f"newspaper_{code}_{edition['period_start']}_{edition['period_end']}"
                    preview, pdf = OUTPUT_DIR / f"{basename}.html", OUTPUT_DIR / f"{basename}.pdf"
                    temporary = pdf.with_suffix(".tmp.pdf")
                    page = browser.new_page()
                    try:
                        # All font and image assets are inline. Never fetch third-party resources during rendering.
                        page.route("**/*", lambda route: route.abort())
                        page.set_content(html, wait_until="load", timeout=60000)
                        page.emulate_media(media="print")
                        page.evaluate("async () => { await document.fonts.ready; await Promise.all(Array.from(document.images, image => image.decode().catch(() => {}))); }")
                        page.evaluate("window.paginateNewspaper()")
                        footer = ('<div style="font-size:8px;width:100%;text-align:center;color:#444">'
                                  f'{escape(code)} | {escape(edition["period_start"])} - {escape(edition["period_end"])}'
                                  ' | <span class="pageNumber"></span> / <span class="totalPages"></span></div>')
                        page.pdf(path=str(temporary), format="A3" if design == "classic" else "A4",
                                 print_background=True, display_header_footer=True, header_template="<span></span>",
                                 footer_template=footer, margin={"top": "10mm", "bottom": "13mm", "left": "10mm", "right": "10mm"})
                        os.replace(temporary, pdf)
                        _save_text(preview, html)
                        metadata = {"file": pdf.name, "preview_file": preview.name, "status": "Generated", "generated_at": now().isoformat()}
                        generated[code] = metadata
                        if on_generated:
                            on_generated(code, metadata)
                    except PlaywrightError as exc:
                        detail = str(exc).split("\n")[0]
                        raise ValueError(f"PDF rendering failed for {code}: {detail}") from exc
                    finally:
                        temporary.unlink(missing_ok=True)
                        page.close()
            finally:
                browser.close()
    except PlaywrightError as exc:
        raise ValueError("Chromium PDF rendering failed. Install Google Chrome or run python -m playwright install chromium, then retry. Saved editions are retained.") from exc
    return generated
