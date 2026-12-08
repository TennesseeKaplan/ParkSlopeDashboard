"""Serve the dashboard and cache public neighborhood listings."""
import json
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
from feeds import PARSERS, cathedral_sundays, dated_paragraphs, ical, jsonld, parish_bulletin, parse_clock, squarespace, tribe

ROOT = Path(__file__).parent
SOURCE = "https://parksloper.com"
CACHE_SECONDS = 1800
cache = {}
locks = {"local": Lock(), "nyc": Lock()}
SOURCES = [*json.loads((ROOT / "sources.json").read_text()), *read_added_sources(ROOT)]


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


def deduplicate(listings):
    events = {}
    for event in listings:
        title = re.sub(r"[^a-z0-9]", "", event["title"].lower())
        start = event.get("start", "")[11:16] or parse_clock(re.split(r"[–—-]", event["time"], 1)[0])
        venue = re.sub(r"[^a-z0-9]", "", event["venue"].lower())
        key = (event["date"], title, start, venue if not start else "")
        if key not in events:
            events[key] = event
            event["sourceIds"] = [event["source"]]
        elif event["source"] not in events[key]["sourceIds"]:
            previous = events[key]
            previous["sourceIds"].append(event["source"])
            previous["free"] = previous["free"] or event["free"]
            previous["categories"] = list(dict.fromkeys(previous["categories"] + event["categories"]))
            for field in ("venue", "start", "end"):
                if event.get(field) and not previous.get(field):
                    previous[field] = event[field]
    return [event for (date, _, start, _), event in sorted(events.items(), key=lambda item: (item[0][0], item[0][2]))]


def dashboard_listings(listings):
    excluded_urls = {
        event["url"] for event in listings
        if re.sub(r"[^a-z0-9]", "", event["venue"].lower()) == "sugardaddysgentlemensclub"
        or re.search(r"sugardaddy[’']s nyc", event["title"], re.I)
    }
    return [event for event in listings if event["url"] not in excluded_urls]


def get_events(scope):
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
                    statuses[key] = "live"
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
        # Copy rows because merging enriches the display record and must preserve each source's originals.
        listings = [event.copy() for rows in by_source.values() for event in rows]
        result = {
            "status": "live" if "live" in statuses.values() else "cached" if listings else "error",
            "events": deduplicate(dashboard_listings(listings)),
            "sources": [{"id": source["id"], "name": source["name"], "url": source["url"],
                         "status": statuses[source["id"]], "searchable": source.get("searchable", False)} for source in sources],
            "by_source": by_source,
        }
        retry = 60 if any(value in ("cached", "offline") for value in statuses.values()) else CACHE_SECONDS
        cache[scope] = (result, time.monotonic() + retry)
        return result


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT / "public", **kwargs)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path != "/api/events":
            return super().do_GET()
        scope = parse_qs(url.query).get("scope", ["local"])[0]
        if scope not in locks:
            return self.send_error(400, "Unknown calendar")
        result = get_events(scope)
        body = json.dumps({key: value for key, value in result.items() if key != "by_source"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "snapshot":
        events = load_source(next(source for source in SOURCES if source["id"] == "sloper"))
        (ROOT / "events.json").write_text(json.dumps(events, indent=2) + "\n")
    else:
        ThreadingHTTPServer(("0.0.0.0", int(sys.argv[1]) if len(sys.argv) > 1 else 3000), Handler).serve_forever()
