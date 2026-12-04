"""Read venue sources added through the dashboard's GitHub form."""
import json
import re
from pathlib import Path
from urllib.parse import urlsplit


def public_url(value):
    url = urlsplit(value)
    return (url.scheme == "https" and url.hostname and "." in url.hostname
            and not url.username and not url.password and url.port in (None, 443))


def read_added_sources(root):
    for path in sorted((root / "venue_sources").glob("*.json")):
        try:
            data = json.loads(path.read_text())
            name = data["name"].strip()
            url = data["url"].strip()
            scope = data["scope"]
            if not (1 <= len(name) <= 100 and 1 <= len(url) <= 2048 and public_url(url)
                    and scope in ("local", "nyc") and re.fullmatch(r"[a-z0-9-]{1,90}", path.stem)):
                raise ValueError("invalid name, URL, calendar, or filename")
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            print(f"Skipping {path.name}: {error}")
            continue
        yield {"id": "venue-" + path.stem, "name": name, "url": url, "scope": scope,
               "format": "auto", "category": "Community"}
