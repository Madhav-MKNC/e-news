"""Download the four OFL-licensed Noto fonts used by Chromium PDF rendering."""
from pathlib import Path
import json
from urllib.request import Request, urlopen

BASE = Path(__file__).resolve().parent
FONTS = {
    "kn": "notosanskannada",
    "ml": "notosansmalayalam",
    "ta": "notosanstamil",
    "te": "notosanstelugu",
}


def download(url):
    request = Request(url, headers={"User-Agent": "WeeklyENewspaperSetup/1.0"})
    with urlopen(request, timeout=60) as response:
        content = response.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        raise RuntimeError("Font download exceeds 5 MB.")
    return content


def install_fonts():
    folder = BASE / "static" / "fonts"
    folder.mkdir(parents=True, exist_ok=True)
    for code, family in FONTS.items():
        font_path, license_path = folder / f"{code}.ttf", folder / f"{code}-OFL.txt"
        if font_path.is_file() and license_path.is_file():
            continue
        files = json.loads(download(f"https://api.github.com/repos/google/fonts/contents/ofl/{family}"))
        font = next((item for item in files if item["name"].endswith(".ttf")), None)
        if font is None:
            raise RuntimeError(f"No font file found for {family}.")
        for item, path in ((font, font_path), (next(item for item in files if item["name"] == "OFL.txt"), license_path)):
            content = download(item["download_url"])
            if path.suffix == ".ttf" and content[:4] not in {b"\x00\x01\x00\x00", b"OTTO"}:
                raise RuntimeError(f"Invalid font download for {family}.")
            temporary = path.with_suffix(path.suffix + ".tmp")
            temporary.write_bytes(content)
            temporary.replace(path)
        print(f"Installed {family}")


if __name__ == "__main__":
    install_fonts()
