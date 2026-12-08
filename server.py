"""Serve the dashboard and cache public neighborhood listings."""
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

from added_sources import read_added_sources
from direct_events import load_direct
from event_review import LEGACY_RELIGIOUS, LOCAL, compare_calendars, public_event, review_board
from feeds import PARSERS, cathedral_sundays, dated_paragraphs, ical, jsonld, parish_bulletin, squarespace, today, tribe

ROOT = Path(__file__).parent
SOURCE = "https://parksloper.com"
CACHE_SECONDS = 1800
cache = {}
locks = {"local": Lock(), "nyc": Lock()}
SOURCE_INDEX = json.loads((ROOT / "source_index.json").read_text())
SOURCES = [*json.loads((ROOT / "sources.json").read_text()), *read_added_sources(ROOT),
           *(source for source in SOURCE_INDEX if source["format"] not in {"link", "existing"})]
DIRECT_FORMATS = {"meetup", "exhibition_440", "museum_schema", "museum_cards", "theater_59", "theater_irish", "theater_mitu",
                  "whitney_schema", "galleryplayers_tickets", "lamama", "bronx_museum", "gallery_ortega", "bpl", "petes_writing"}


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
            "source": "sloper",
        }
    if not events:
        raise ValueError("No event rows found")
    return list(events.values())


def fetch_source(url, *, binary=False):
    request = Request(url, headers={"User-Agent": "ParkSlopeDashboard/1.0"})
    with urlopen(request, timeout=8) as response:
        body = response.read(12_000_001)
        encoding = response.headers.get_content_charset("utf-8")
    if len(body) > 12_000_000:
        raise ValueError("Source exceeds listing size limit")
    return body if binary else body.decode(encoding, errors="replace")


def auto_events(source, page):
    if page.lstrip().startswith("BEGIN:VCALENDAR"):
        return list(filter(None, ical(source, page, plain)))
    try:
        data = json.loads(page)
    except ValueError:
        data = None
    if isinstance(data, dict) and isinstance(data.get("events"), list):
        return list(filter(None, tribe(source, page, plain)))
    if isinstance(data, dict) and ("upcoming" in data or "past" in data):
        return list(filter(None, squarespace(source, page, plain)))
    if isinstance(data, dict) and isinstance(data.get("mainContent"), str):
        page = data["mainContent"]
    return list(filter(None, jsonld(source, page, plain))) or list(filter(None, dated_paragraphs(source, page, plain)))


def load_parish_bulletin(source, page):
    links = re.findall(r'href="(/s/[^"]+\.pdf)"', page, re.I)
    if not links:
        raise ValueError("No parish bulletin PDF found")
    url = urljoin(source["url"], links[0])
    pdf = fetch_source(url, binary=True)
    text = subprocess.run(["pdftotext", "-layout", "-", "-"], input=pdf, capture_output=True,
                          timeout=12, check=True).stdout.decode("utf-8")
    events = list(filter(None, parish_bulletin(source, text, url)))
    if not events:
        raise ValueError("No dated events found in the parish bulletin")
    return events


def load_sports_schedules(source):
    base = "https://site.api.espn.com/apis/site/v2/sports/" + source["league"]
    urls = [f"{base}/teams/{team}/schedule" for team in source["teams"]]
    if source.get("postseason"):
        urls += [url + "?seasontype=3" for url in urls]
    events = {}
    succeeded = False
    with ThreadPoolExecutor(max_workers=len(urls)) as pool:
        pending = [pool.submit(fetch_source, url) for url in urls]
        for request in pending:
            try:
                rows = list(PARSERS["espn_schedule"](source, request.result(), plain))
            except (OSError, ValueError, KeyError) as error:
                print(f"{source['id']}: {error}", file=sys.stderr)
                continue
            succeeded = True
            events.update((event["id"], event) for event in rows)
    if not succeeded:
        raise ValueError("No team schedules available")
    return list(events.values())


def load_source(source):
    if source["format"] in DIRECT_FORMATS:
        return load_direct(source, fetch_source, plain)
    if source["format"] == "espn_schedule":
        return load_sports_schedules(source)
    url = source.get("feed", source["url"])
    page = fetch_source(url)
    if source["format"] == "parish_bulletin":
        return load_parish_bulletin(source, page)
    if source["format"] == "auto":
        events = auto_events(source, page)
        if not events and ("squarespace.com" in page or "squarespace-cdn.com" in page):
            parts = urlsplit(url)
            query = parse_qs(parts.query)
            query["format"] = ["json"]
            events = auto_events(source, fetch_source(parts._replace(query=urlencode(query, doseq=True)).geturl()))
        if not events:
            raise ValueError("No supported dated listings found")
        return events
    if source["format"] == "sloper":
        return parse_events(page)
    return [event for event in PARSERS[source["format"]](source, page, plain) if event]


def collect_events(scope):
    with locks[scope]:
        prior, expires_at = cache.get(scope, ({}, 0))
        if time.monotonic() < expires_at:
            return prior
        sources = [source for source in SOURCES if source["scope"] == scope]
        by_source = {}
        statuses = {}
        with ThreadPoolExecutor(max_workers=8) as pool:
            pending = {source["id"]: pool.submit(load_source, source)
                       for source in sources if source["format"] not in ("link", "cathedral_sundays")}
            for source in sources:
                key = source["id"]
                if key not in pending:
                    statuses[key] = "link"
                    continue
                try:
                    by_source[key] = pending[key].result()
                    current = today().isoformat()
                    upcoming = any(max(row["date"], row.get("end_date", "")) >= current for row in by_source[key])
                    statuses[key] = "live" if upcoming else "empty"
                except Exception as error:
                    print(f"{key}: {error}", file=sys.stderr)
                    if key in prior.get("by_source", {}):
                        by_source[key] = prior["by_source"][key]
                    elif key == "sloper":
                        by_source[key] = json.loads((ROOT / "events.json").read_text())
                        for event in by_source[key]:
                            event["source"] = "sloper"
                    statuses[key] = "cached" if key in by_source else "link" if source["format"] == "auto" else "offline"
        for source in sources:
            if source["format"] == "cathedral_sundays":
                by_source[source["id"]] = list(cathedral_sundays(source, [
                    event for rows in by_source.values() for event in rows
                ]))
                statuses[source["id"]] = "live"
        result = {
            "status": "live" if any(status in ("live", "empty") for status in statuses.values()) else "cached" if any(by_source.values()) else "error",
            "sources": [{"id": source["id"], "name": source["name"], "url": source["url"],
                         "status": statuses[source["id"]], "searchable": source.get("searchable", False),
                         "fetched": len(by_source.get(source["id"], []))} for source in sources],
            "by_source": by_source,
        }
        retry = 60 if any(value in ("cached", "offline") for value in statuses.values()) else CACHE_SECONDS
        cache[scope] = (result, time.monotonic() + retry)
        return result


def build_boards():
    with ThreadPoolExecutor(max_workers=2) as pool:
        local, nyc = pool.map(collect_events, ("local", "nyc"))
    raw = [row for feed in (local, nyc) for rows in feed["by_source"].values() for row in rows]
    board, reviewed = review_board(raw, SOURCES)
    source_status = {entry["id"]: entry for feed in (local, nyc) for entry in feed["sources"]}
    source_scope = {entry["id"]: entry["scope"] for entry in SOURCES}
    inventory = [
        {**source, "latest_import": source_status.get(source["id"], {"status": "not-enabled"})}
        for source in SOURCE_INDEX
    ]
    output = {}
    for scope, feed in (("local", local), ("nyc", nyc)):
        entries = [row for row in board if
                   (row["neighborhood"] in LOCAL if scope == "local" else row["in_city"])
                   or row["source"] in LEGACY_RELIGIOUS and source_scope[row["source"]] == scope]
        used = {source_id for row in entries for source_id in row["sourceIds"]}
        output[scope] = {
            "status": feed["status"],
            "events": [public_event(entry) for entry in entries],
            "sources": [entry for key, entry in source_status.items() if key in used or source_scope[key] == scope],
        }
    return output, inventory, compare_calendars(reviewed), reviewed


def get_events(scope):
    return build_boards()[0][scope]


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT / "public", **kwargs)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/api/source-index":
            return self.send_json({"sources": build_boards()[1]})
        if url.path != "/api/events":
            return super().do_GET()
        scope = parse_qs(url.query).get("scope", ["local"])[0]
        if scope not in locks:
            return self.send_error(400, "Unknown calendar")
        result = get_events(scope)
        return self.send_json(result)

    def send_json(self, payload):
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "snapshot":
        events = load_source(next(source for source in SOURCES if source["id"] == "sloper"))
        (ROOT / "events.json").write_text(json.dumps(events, indent=2) + "\n")
    elif len(sys.argv) == 3 and sys.argv[1] == "audit":
        _, inventory, comparison, reviewed = build_boards()
        destination = Path(sys.argv[2]).resolve()
        if destination.is_relative_to(ROOT.resolve()):
            raise SystemExit("Write the review outside the repository.")
        fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            json.dump({"inventory": inventory, "comparison": comparison, "reviewed": reviewed}, output)
    else:
        ThreadingHTTPServer(("0.0.0.0", int(sys.argv[1]) if len(sys.argv) > 1 else 3000), Handler).serve_forever()
