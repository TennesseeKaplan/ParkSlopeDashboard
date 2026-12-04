"""Serve the dashboard and cache public neighborhood listings."""
import json
import re
import sys
import time
from html import unescape
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.request import Request, urlopen

ROOT = Path(__file__).parent
SOURCE = "https://parksloper.com"
CACHE_SECONDS = 1800
cache = None
expires_at = 0
lock = Lock()


def plain(markup):
    return unescape(re.sub(r"<[^>]*>", "", markup)).strip()


def parse_events(page):
    events = {}
    for row in re.findall(r"<li\b[^>]*>(.*?)</li>", page, re.S):
        link = re.search(r'href="(/events/[^"]+?(\d{4}-\d{2}-\d{2})-[a-f0-9]+)"[^>]*>(.*?)</a>', row, re.S)
        if not link:
            continue
        path, date, title = link.groups()
        start = re.search(r'<span class="col-span-2[^"]*">(.*?)</span>', row, re.S)
        venue = re.search(r'<p class="mt-1 text-xs text-zinc-500">(.*?)</p>', row, re.S)
        categories = re.findall(r'font-medium text-zinc-600">([^<]+)', row)
        events[path] = {
            "id": path.rsplit("/", 1)[-1],
            "title": plain(title),
            "date": date,
            "time": plain(start[1]) if start else "",
            "venue": plain(venue[1]).split(",")[0].split(" · ")[0] if venue and not plain(venue[1]).startswith("Also ") else "",
            "categories": [plain(value) for value in categories],
            "free": bool(re.search(r">Free</span>", row)),
            "url": SOURCE + path,
        }
    if not events:
        raise ValueError("No event rows found")
    return list(events.values())


def get_events():
    global cache, expires_at
    with lock:
        if time.monotonic() < expires_at and cache is not None:
            return cache
        try:
            request = Request(SOURCE + "/events", headers={"User-Agent": "ParkSlopeDashboard/1.0"})
            with urlopen(request, timeout=6) as response:
                events = parse_events(response.read().decode("utf-8"))
            cache = {"status": "live", "events": events}
            expires_at = time.monotonic() + CACHE_SECONDS
        except (OSError, ValueError):
            if cache is None:
                cache = {"events": json.loads((ROOT / "events.json").read_text())}
            cache["status"] = "cached"
            expires_at = time.monotonic() + 60
        return cache


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT / "public", **kwargs)

    def do_GET(self):
        if self.path != "/api/events":
            return super().do_GET()
        body = json.dumps(get_events()).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "snapshot":
        result = get_events()
        if result["status"] != "live":
            raise SystemExit("Could not refresh snapshot")
        (ROOT / "events.json").write_text(json.dumps(result["events"], indent=2) + "\n")
    else:
        ThreadingHTTPServer(("0.0.0.0", int(sys.argv[1]) if len(sys.argv) > 1 else 3000), Handler).serve_forever()
