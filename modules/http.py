"""Bounded public HTTP fetches for configured news sources and images."""
import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import requests

USER_AGENT = "WeeklyENewspaperBot/1.0"


def public_url(url):
    parts = urlsplit(url.strip())
    if parts.scheme not in {"https", "http"} or not parts.hostname or parts.username or parts.password:
        raise ValueError("Use a public HTTP or HTTPS URL without login credentials.")
    try:
        addresses = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))
    except (OSError, ValueError) as exc:
        raise ValueError("Cannot resolve the source hostname.") from exc
    if not addresses or any(not ipaddress.ip_address(item[4][0].split("%")[0]).is_global for item in addresses):
        raise ValueError("Private, loopback and reserved network URLs are not allowed.")
    return url.strip()


def fetch_url(url, max_bytes=5 * 1024 * 1024):
    for _ in range(6):
        url = public_url(url)
        with requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=(8, 20),
                          allow_redirects=False, stream=True) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers["Location"])
                continue
            response.raise_for_status()
            chunks, size = [], 0
            for chunk in response.iter_content(65536):
                size += len(chunk)
                if size > max_bytes:
                    raise ValueError("Remote content exceeds the download size limit.")
                chunks.append(chunk)
            response._content = b"".join(chunks)
            response._content_consumed = True
            if response.encoding == "ISO-8859-1" and "charset=" not in response.headers.get("Content-Type", "").lower():
                response.encoding = response.apparent_encoding or "utf-8"
            return response
    raise ValueError("Too many redirects.")
