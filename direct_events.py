"""First-party program adapters used by the source registry."""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from html import unescape
from urllib.parse import urljoin, urlsplit

from feeds import category, jsonld, listing, local_timestamp, timed_listing, today


def compact(markup, plain):
    return " ".join(plain(re.sub(r"</(?:p|div|br|h[1-6])\s*>|<br\s*/?>", " ", markup, flags=re.I)).split())


def result(row, **details):
    if row:
        row.update(details)
    return row


def meetup(source, body, plain):
    script = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', body, re.S)
    if not script:
        raise ValueError("Meetup calendar data missing")
    objects = json.loads(script[1])["props"]["pageProps"]["__APOLLO_STATE__"]
    if not any(item.startswith("Group:") for item in objects):
        raise ValueError("Meetup organizer group missing")
    for key, event in objects.items():
        if not key.startswith("Event:") or event.get("status") != "ACTIVE":
            continue
        venue = objects.get((event.get("venue") or {}).get("__ref"), {})
        group = objects.get((event.get("group") or {}).get("__ref"), {})
        if not (event.get("dateTime") and event.get("eventUrl") and event.get("title")):
            continue
        start = local_timestamp(event["dateTime"])
        end = local_timestamp(event["endTime"]) if event.get("endTime") else None
        desc = event.get("description") or ""
        place = venue.get("name", "")
        address = ", ".join(str(venue.get(field) or "") for field in ("address", "city", "state")).strip(", ")
        official_rsvp = re.search(r"https://www\.shutupwrite\.com/series/[\w-]+", desc)
        fee = event.get("feeSettings") or {}
        amount = fee.get("amount")
        price = f"${amount}" if isinstance(amount, (int, float)) else ""
        yield result(timed_listing(source, event["title"], start, end, place, "", False, event["eventUrl"]),
                     address=address, description=desc, organizer=group.get("name") or source["name"],
                     online=event.get("isOnline") or not place, official=True, rsvp=True,
                     series=source["id"] + ":" + place + ":" + event["title"],
                     ticket_url=official_rsvp[0] if official_rsvp else event["eventUrl"],
                     price_terms=price)


def exhibition_440(source, body, plain, url):
    text = compact(body, plain)
    title = re.search(r'<h1[^>]*class="[^"]*entry-title[^"]*"[^>]*>(.*?)</h1>', body, re.S)
    dates = re.search(r"([A-Z][a-z]+ \d{1,2})\s*[-–—]\s*([A-Z][a-z]+ \d{1,2}),\s*(20\d{2})", text)
    if not (title and dates):
        return
    last = datetime.strptime(f"{dates[2]} {dates[3]}", "%B %d %Y").date()
    first = datetime.strptime(f"{dates[1]} {dates[3]}", "%B %d %Y").date()
    if first > last:
        first = first.replace(year=first.year - 1)
    paragraphs = [compact(markup, plain) for markup in re.findall(r"<p[^>]*>(.*?)</p>", body, re.S)]
    description = " ".join(p for p in paragraphs if len(p) >= 55 and re.search(r"exhibition|show|artists|work", p, re.I))
    yield result(listing(source, compact(title[1], plain), first.isoformat(), "On view", "440 Gallery",
                         "Arts & culture", url=url),
                 address="440 6th Avenue, Brooklyn", description=description, official=True,
                 kind="exhibition", end_date=last.isoformat())


def _meta(body, name, plain):
    for tag in re.findall(r"<meta\b[^>]*>", body):
        fields = dict(re.findall(r'([\w:-]+)="([^"]*)"', tag))
        if fields.get("name", fields.get("property")) == name:
            return plain(fields.get("content", ""))
    return ""


def theater_59(source, body, plain, url):
    title_match = re.search(r"<h1[^>]*>(.*?)</h1>", body, re.S)
    if not title_match:
        return
    title = compact(title_match[1], plain)
    description = _meta(body, "description", plain) or _meta(body, "og:description", plain)
    details = [compact(item, plain) for item in re.findall(r"<p\b[^>]*>(.*?)</p>", body, re.S)]
    advisories = " ".join(item for item in details if re.search(r"content (?:warning|advisory)|graphic|nudity|explicit", item, re.I))
    for row in re.findall(r'<div class="performance-date">(.*?)</li>', body, re.S):
        label = re.search(r'<span class="time">(.*?)</span>', row, re.S)
        if not label:
            continue
        try:
            stamp = local_timestamp(datetime.strptime(compact(label[1], plain), "%b %d, %Y %I:%M %p").isoformat())
        except ValueError:
            continue
        ticket = re.search(r'href="([^"]+)"', row)
        availability = re.search(r"\b(?:sold out|cancelled|canceled|limited availability)\b", plain(row), re.I)
        yield result(timed_listing(source, title, stamp, None, "59E59 Theaters", "Arts & culture", False, url),
                     description=description + " " + " ".join(details), advisories=advisories, kind="performance",
                     series=url, ticket_url=urljoin(url, ticket[1]) if ticket else "",
                     availability=availability[0] if availability else "",
                     cancelled=bool(availability and availability[0].lower() in {"canceled", "cancelled"}))


def theater_irish(source, body, plain, url):
    title = re.search(r"<h1[^>]*>(.*?)</h1>", body, re.S)
    instances = re.search(r":instances='(.*?)'", body, re.S)
    venue = re.search(r'class="event-details__venue"[^>]*>(.*?)</(?:p|div)>', body, re.S)
    description = re.search(r'class="event-description[^"]*"[^>]*>(.*?)</section>', body, re.S)
    if not (title and instances and description):
        return
    place = compact(venue[1], plain) if venue else ""
    text = compact(description[1].split('<div class="event-')[0], plain)
    for row in json.loads(unescape(instances[1])):
        price = row.get("lowestPrice")
        terms = f"From ${price}" if price is not None else ""
        available = "Sold out" if row.get("available") == 0 else "On sale" if row.get("isOnSale") else "Off sale"
        start = local_timestamp(row["start"])
        yield result(timed_listing(source, compact(title[1], plain), start, None, place, "Arts & culture", False, url),
                     description=text, address=(place + ", New York, NY") if place else "", kind="performance", series=url,
                     ticket_url=url, availability=available, cancelled=bool(row.get("cancelled")),
                     price_state="paid" if price and float(price) > 0 else "unknown", price_terms=terms)


def museum_cards(source, body, plain):
    for row in re.findall(r'<article class="card"[^>]*>(.*?)</article>', body, re.S):
        title = re.search(r'<h2[^>]*>\s*<a href="([^"]+)">(.*?)</a>', row, re.S)
        label = re.search(r'<span class="date">(.*?)</span>', row, re.S)
        if not (title and label):
            continue
        match = re.search(r"([A-Z][a-z]+,\s+[A-Za-z]+ \d{1,2}),\s*(\d{1,2}:\d{2}\s*[ap]m)", compact(label[1], plain), re.I)
        if not match:
            continue
        current = today()
        for year in (current.year, current.year + 1):
            try:
                naive = datetime.strptime(f"{match[1]} {year} {match[2]}", "%A, %B %d %Y %I:%M%p")
            except ValueError:
                continue
            if current - timedelta(days=7) <= naive.date() <= current + timedelta(days=150) and naive.strftime("%A").lower() == match[1].split(",")[0].lower():
                break
        else:
            continue
        summary = re.search(r'class="card-summary"[^>]*>(.*?)</div>', row, re.S)
        text = compact(summary[1], plain) if summary else ""
        start = local_timestamp(naive.isoformat())
        yield result(timed_listing(source, compact(title[2], plain), start, None, source["name"], "Arts & culture",
                                   False, unescape(title[1])), description=text, detail_required=True,
                     address="1220 Fifth Avenue, Manhattan")


def _same_host_links(body, base, path):
    host = urlsplit(base).hostname
    urls = (urljoin(base, unescape(value)) for value in re.findall(r"""href=["']([^"']+)["']""", body))
    return list(dict.fromkeys(url for url in urls if urlsplit(url).hostname == host
                              and re.fullmatch(path, urlsplit(url).path)))


def load_direct(source, fetch, plain):
    adapter = source["format"]
    url = source.get("feed", source["url"])
    body = fetch(url)
    if adapter in {"whitney_schema", "galleryplayers_tickets", "lamama", "bronx_museum"}:
        parser = {"whitney_schema": linked_schema, "galleryplayers_tickets": linked_schema,
                  "lamama": lamama, "bronx_museum": bronx_museum}[adapter]
        rows = list(filter(None, parser(source, body, fetch, plain)))
        if not rows:
            raise ValueError("No usable details from official event pages")
        return rows
    if adapter == "bpl":
        return list(filter(None, bpl(source, body, fetch, plain)))
    if adapter == "petes_writing":
        return list(filter(None, petes_writing(source, body, plain)))
    if adapter == "gallery_ortega":
        return list(filter(None, gallery_ortega(source, body, plain)))
    if adapter == "theater_mitu":
        return list(filter(None, theater_mitu(source, body, fetch, plain)))
    if adapter == "meetup":
        return list(filter(None, meetup(source, body, plain)))
    if adapter == "exhibition_440":
        return list(filter(None, exhibition_440(source, body, plain, url)))
    if adapter == "museum_schema":
        if 'application/ld+json' not in body or len(body) < 1000:
            raise ValueError("Museum calendar did not return structured data")
        rows = list(filter(None, jsonld(source, body, plain)))
        if not rows:
            raise ValueError("Museum event schema not found")
        return rows
    if adapter == "museum_cards":
        rows = list(filter(None, museum_cards(source, body, plain)))
        for row in rows:
            try:
                detail = fetch(row["url"])
                content = re.search(r'class="[^"]*field--name-body[^"]*"[^>]*>(.*?)</(?:article|main)>', detail, re.S)
                if content:
                    row["description"] = compact(content[1], plain)[:7000]
                    row["detail_required"] = False
            except (OSError, ValueError):
                continue
        return rows
    handler, path = {
        "theater_59": (theater_59, r"/show/[^/]+/?"),
        "theater_irish": (theater_irish, r"/whats-on/[^/]+/?"),
    }[adapter]
    links = _same_host_links(body, url, path)[:18]
    if not links:
        raise ValueError("No links to official production pages")
    def read(link):
        try:
            return list(filter(None, handler(source, fetch(link), plain, link)))
        except (OSError, ValueError):
            return []
    with ThreadPoolExecutor(max_workers=6) as pool:
        rows = [row for production in pool.map(read, links) for row in production]
    if not rows:
        raise ValueError("No performance schedule found in production pages")
    return rows


def theater_mitu(source, body, fetch, plain):
    links = re.findall(r'<a[^>]*href="(https://utrfest\.org/program/[^"]+)"[^>]*>.*?</a>(.*?<h2[^>]*>.*?</h2>)', body, re.S)
    for url, announcement in links:
        year = re.search(r"\b(20\d{2})\b", compact(announcement, plain))
        if not year:
            continue
        try:
            detail = fetch(url)
        except OSError:
            continue
        title = re.search(r"<h1[^>]*>(.*?)</h1>", detail, re.S)
        schedule = re.search(r">SCHEDULE</h3>\s*<p>(.*?)</p>", detail, re.S)
        venue = re.search(r">VENUE</h3>\s*<p>(.*?)</p>", detail, re.S)
        if not (title and schedule and venue):
            continue
        name = compact(title[1], plain)
        address = compact(venue[1], plain)
        place = re.search(r"<strong[^>]*>(.*?)</strong>", venue[1], re.S)
        synopsis = detail[title.end():].split(">CREDITS</h3>")[0]
        warnings = re.search(r"Content Warnings(.*?)>SOCIAL</h3>", detail[title.end():], re.S | re.I)
        ticket = re.search(r'href="(https://[^"]+ticketspice\.com/[^"]+)"', detail)
        for label in re.split(r"<br\s*/?>", schedule[1]):
            match = re.search(r"([A-Z][a-z]+), ([A-Z][a-z]+ \d{1,2}) at (\d{1,2}:\d{2}\s*[ap]m)", compact(label, plain), re.I)
            if not match:
                continue
            start = local_timestamp(datetime.strptime(f"{match[2]} {year[1]} {match[3]}", "%B %d %Y %I:%M%p").isoformat())
            if start.strftime("%A").lower() != match[1].lower():
                continue
            yield result(timed_listing(source, name, start, None, compact(place[1], plain) if place else address,
                                       "Arts & culture", False, url),
                         address=address, description=compact(synopsis, plain),
                         advisories=compact(warnings[1], plain) if warnings else "", series=url,
                         kind="performance", ticket_url=ticket[1] if ticket else url)


def linked_schema(source, body, fetch, plain):
    if source["format"] == "galleryplayers_tickets":
        path = r"/events/galleryplayers/\d+/?"
    else:
        path = r"/events/[^/]+/?"
    base = source.get("feed", source["url"])
    links = _same_host_links(body, base, path)[:30]
    if not links:
        raise ValueError("No official event detail links")
    with ThreadPoolExecutor(max_workers=8) as pool:
        for url, detail in zip(links, pool.map(lambda url: optional_fetch(fetch, url), links)):
            for event in jsonld(source, detail, plain):
                if not event:
                    continue
                if source["format"] == "galleryplayers_tickets":
                    event.update(kind="performance", series=url, url=url)
                yield event


def optional_fetch(fetch, url):
    try:
        return fetch(url)
    except (OSError, ValueError):
        return ""


def lamama(source, body, fetch, plain):
    blocks = re.split(r'<div data-elementor-type="loop-item"', body)
    for block in blocks[1:]:
        title = re.search(r'<h4[^>]*>(.*?)</h4>', block, re.S)
        url = re.search(r'href="(https://lamama\.org/[^"]+)"[^>]*>\s*<img', block)
        dates = [compact(value, plain) for value in re.findall(
            r'elementor-post-info__item--type-custom">(.*?)</span>', block, re.S)]
        if not title or not url or len(dates) < 2:
            continue
        match = re.fullmatch(r"([A-Za-z]+ \d{1,2})(?:,\s*(20\d{2}))?", dates[1])
        if not match:
            continue  # A run range alone does not confirm individual performances.
        detail = optional_fetch(fetch, url[1])
        h1 = list(re.finditer(r"<h1\b[^>]*>.*?</h1>", detail, re.S))
        if not h1:
            continue
        content = detail[h1[-1].end():].split("</main>")[0]
        text = compact(content, plain)
        # Only publish if the detail confirms a physical venue.
        venue = re.search(r"\b(The Downstairs|Ellen Stewart Theatre|The Club|Community Arts Space|La MaMa Galleria)\b", text, re.I)
        if not venue:
            continue
        desc = _meta(detail, "og:description", plain)
        current = today()
        try:
            day = datetime.strptime(f"{match[1]} {match[2] or current.year}", "%B %d %Y").date()
        except ValueError:
            continue
        if not current - timedelta(days=8) <= day <= current + timedelta(days=150):
            continue
        local_section = text.find(match[1])
        clock = re.search(r"\b(\d{1,2}(?::\d{2})?)\s*([ap]m)\b", text[local_section:local_section + 100], re.I) if local_section >= 0 else None
        ticket = re.search(r'href="(https://ci\.ovationtix\.com/[^"]+)"', block)
        row = listing(source, compact(title[1], plain), day.isoformat(), clock[0] if clock else "",
                      "La MaMa · " + venue[1], "Arts & culture", url=url[1])
        yield result(row, description=desc, advisories=text[:5000], kind="performance", series=url[1],
                     ticket_url=ticket[1] if ticket else url[1])


def bronx_museum(source, body, fetch, plain):
    for block in re.findall(r'<article class="event-card"[^>]*>(.*?)</article>', body, re.S):
        title = re.search(r'class="event-title[^"]*"[^>]*>(.*?)</h2>', block, re.S)
        href = re.search(r'class="event-link" href="([^"]+)"', block)
        date_match = re.search(r'class="event-date"[^>]*>(.*?)</div>', block, re.S)
        if not (title and href and date_match) or re.search(r"\bclosed\b", plain(title[1]), re.I):
            continue
        stamp = re.match(r"([A-Z][a-z]{2} \d{1,2}, \d{4})(.*)", compact(date_match[1], plain))
        if not stamp:
            continue
        day = datetime.strptime(stamp[1], "%b %d, %Y").date()
        detail = optional_fetch(fetch, href[1])
        section = re.search(r"<main\b[^>]*>(.*?)</main>", detail, re.S)
        desc = compact(section[1], plain) if section else ""
        if not desc:
            continue
        time = stamp[2].strip()
        kind = "exhibition" if "/exhibition/" in href[1] else "event"
        range_end = re.search(r"(?:through|–|—| -)\s*([A-Z][a-z]{2,8} \d{1,2}, \d{4})", time)
        end_date = ""
        if kind == "exhibition" and range_end:
            for pattern in ("%b %d, %Y", "%B %d, %Y"):
                try:
                    end_date = datetime.strptime(range_end[1], pattern).date().isoformat()
                    break
                except ValueError:
                    continue
        if kind == "exhibition" and not end_date:
            continue
        yield result(listing(source, compact(title[1], plain), day.isoformat(), time,
                             "The Bronx Museum", "Arts & culture", url=href[1]),
                     description=desc, kind=kind, end_date=end_date, address="1040 Grand Concourse, The Bronx")


def gallery_ortega(source, body, plain):
    blocks = re.split(r"<h2\b[^>]*>", body)
    for block in blocks[1:]:
        title, sep, content = block.partition("</h2>")
        if not sep:
            continue
        paragraphs = [compact(text, plain) for text in re.findall(r"<p[^>]*>(.*?)</p>", content, re.S)]
        dates = next((match for text in paragraphs[:4] if (match := re.search(
            r"([A-Z][a-z]+ \d{1,2})\s*[-–—]\s*([A-Z][a-z]+ \d{1,2}),\s*(20\d{2})", text))), None)
        if not dates:
            continue
        end = datetime.strptime(f"{dates[2]} {dates[3]}", "%B %d %Y").date()
        start = datetime.strptime(f"{dates[1]} {dates[3]}", "%B %d %Y").date()
        if start > end:
            start = start.replace(year=start.year - 1)
        description = " ".join(text for text in paragraphs[1:5] if len(text) > 80)
        yield result(listing(source, compact(title, plain), start.isoformat(), "On view", "Ortega y Gasset Projects",
                             "Arts & culture", url=source["url"]),
                     kind="exhibition", end_date=end.isoformat(), description=description,
                     address="363 Third Avenue, Gowanus, Brooklyn")


def bpl(source, body, fetch, plain):
    branches = [source["url"], *source.get("branches", [])]
    urls = set()
    with ThreadPoolExecutor(max_workers=5) as pool:
        pages = [body, *pool.map(lambda url: optional_fetch(fetch, url), branches[1:])]
        for page in pages:
            branch_events = _same_host_links(page, source["url"], r"/calendar/[^/]+-20\d{6}-\d{4}[ap]m")
            urls.update(branch_events[:12])
        links = sorted(urls)
        if not links:
            raise ValueError("Library branch pages did not return dated event links")
        for url, detail in zip(links, pool.map(lambda url: optional_fetch(fetch, url), links)):
            block = re.search(r'<div title="Add to Calendar"[^>]*>(.*?)</div>', detail, re.S)
            if not block:
                continue
            def field(name):
                match = re.search(rf'<span class="{name}"[^>]*>(.*?)</span>', block[1], re.S)
                return compact(unescape(match[1]), plain) if match else ""
            date_format = "%m/%d/%Y %I:%M %p"
            try:
                start = local_timestamp(datetime.strptime(field("start"), date_format).isoformat())
                end = local_timestamp(datetime.strptime(field("end"), date_format).isoformat()) if field("end") else None
            except ValueError:
                continue
            title, place, desc = field("title"), field("location"), field("description")
            street = re.search(r'class="thoroughfare"[^>]*>(.*?)</div>', detail, re.S)
            yield result(timed_listing(source, title, start, end, place, category(title), False, url),
                         description=desc, address=compact(street[1], plain) + ", Brooklyn" if street else "",
                         rsvp=bool(re.search(r"registration (?:is )?required|rsvp required", desc, re.I)),
                         online=bool(re.search(r"\bonline\b|\bvirtual\b", place, re.I)))


def petes_writing(source, body, plain):
    days = re.split(r'styledDate">([A-Za-z]+ \d{1,2})\w* \(([A-Za-z]+)\)</div>', body.split("<script", 1)[0]
                    if "styledDate" in body.split("<script", 1)[0] else body.split("self.__next_f.push", 1)[0])
    if len(days) < 4:
        raise ValueError("Dated Pete's venue cards not found")
    current = today()
    for label, weekday, block in zip(days[1::3], days[2::3], days[3::3]):
        for year in (current.year, current.year + 1):
            try:
                day = datetime.strptime(f"{label} {year}", "%B %d %Y").date()
            except ValueError:
                continue
            if day.strftime("%A") == weekday and current - timedelta(days=7) <= day <= current + timedelta(days=90):
                break
        else:
            continue
        row = re.search(r'styledTitle">\s*(Silent Writing Happy Hour)</h3>\s*</a>\s*<p[^>]*>(.*?)</p>\s*<div[^>]*>(.*?)</div>', block, re.S | re.I)
        if row:
            yield result(listing(source, row[1], day.isoformat(), compact(row[2], plain),
                                 "Pete’s Candy Store", "Writers", url=source["url"]),
                         description=compact(row[3], plain), series=source["id"],
                         address="709 Lorimer Street, Williamsburg, Brooklyn")
