"""Adapters for public event calendars."""
import json
import re
from datetime import date, datetime, timedelta
from hashlib import sha256
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")


def today():
    return datetime.now(NY).date()


def category(text, default=""):
    labels = (
        ("Comedy", r"comedy|stand.up|improv"),
        ("Kids & family", r"famil|children|youth|kids|storytime"),
        ("Food & markets", r"food|market|pop.up kitchen|cooking"),
        ("Music & nightlife", r"music|concert|jazz|nightlife|dj\b"),
        ("Arts & culture", r"arts?|film|cinema|exhibit|gallery|culture|theat|performance|dance"),
        ("Sports", r"fitness|exercise|sports|basketball|pickleball|yoga|running"),
        ("Community", r"community|volunteer|parade|civic"),
        ("Outdoors & nature", r"nature|outdoor|garden|bird|hiking"),
    )
    return next((label for label, pattern in labels if re.search(pattern, text, re.I)), default)


def listing(source, title, day, time="", venue="", topic="", free=False, url="", start="", end=""):
    if not title or not day:
        return None
    try:
        date.fromisoformat(day)
    except ValueError:
        return None
    url = urljoin(source["url"], url)
    if urlsplit(url).scheme not in ("http", "https"):
        url = source["url"]
    key = sha256(f"{url}|{title}|{day}|{time}".encode()).hexdigest()[:24]
    label = topic or source.get("category", "")
    return {
        "id": f'{source["id"]}-{key}', "title": title, "date": day, "time": time,
        "venue": venue, "categories": [label] if label else [], "free": free, "url": url,
        "source": source["id"], "start": start, "end": end,
    }


def clock(value):
    return value.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")


def parse_clock(value):
    cleaned = re.sub(r"\s+", "", value).upper()
    for fmt in ("%I:%M%p", "%I%p"):
        try:
            return datetime.strptime(cleaned, fmt).strftime("%H:%M")
        except ValueError:
            continue
    return ""


def local_timestamp(value):
    stamp = datetime.fromisoformat(value)
    return stamp.astimezone(NY) if stamp.tzinfo else stamp.replace(tzinfo=NY)


def timed_listing(source, title, first, last, venue, topic, free, url, all_day=False):
    day = first.date().isoformat()
    if all_day:
        return listing(source, title, day, "All day", venue, topic, free, url)
    time = clock(first) + (f"–{clock(last)}" if last and first != last else "")
    return listing(source, title, day, time, venue, topic, free, url,
                   first.isoformat(), last.isoformat() if last and last > first else "")


def tribe(source, body, plain):
    for event in json.loads(body)["events"]:
        if event.get("hide_from_listings") or not event.get("start_date"):
            continue
        first = local_timestamp(event["start_date"])
        last = local_timestamp(event["end_date"]) if event.get("end_date") else None
        venue = event.get("venue")
        names = " ".join(entry["name"] for entry in event.get("categories", []))
        title = plain(event["title"])
        cost = plain(event.get("cost") or "")
        row = timed_listing(
            source, title, first, last, plain(venue.get("venue", "")) if isinstance(venue, dict) else "",
            category(names + " " + title, source["category"]),
            cost.strip().lower() in ("free", "$0", "0", "$0.00"),
            event.get("url", ""), event.get("all_day", False),
        )
        if row:
            description = plain(event.get("description") or "")
            address = ", ".join(str(venue.get(key) or "") for key in ("address", "city", "province", "zip")) if isinstance(venue, dict) else ""
            row.update(address=address, description=description, price_terms=cost,
                       price_state="free" if row["free"] else "unknown",
                       rsvp=bool(re.search(r"rsvp required|registration (?:is )?required", description, re.I)))
            yield row


def bkcm(source, body, plain):
    for url, tile in re.findall(r'<a class="event-tile" href="([^"]+)"[^>]*>(.*?)</a>', body, re.S):
        name = re.search(r'<h2[^>]*>(.*?)</h2>', tile, re.S)
        lines = re.findall(r'<p class="event-tile__paragraph[^"]*">(.*?)</p>', tile, re.S)
        if not name or not lines:
            continue
        try:
            day = datetime.strptime(plain(lines[0]), "%B %d, %Y").date().isoformat()
        except ValueError:
            continue
        time = plain(lines[1]) if len(lines) > 1 else ""
        yield listing(source, plain(name[1]), day, time, source["name"], url=plain(url))


def neighborhood(source, body, plain):
    for row in re.split(r'<li><div class="group flex items-start', body)[1:]:
        link = re.search(r'href="(/e/\d+)"[^>]*>(.*?)</a>', row, re.S)
        dates = re.search(r'<div>([A-Z][a-z]{2} \d{1,2})</div><div class="text-ink-faint">(.*?)</div>', row, re.S)
        if not link or not dates:
            continue
        # The page shows upcoming dates without a year.
        for year in (today().year - 1, today().year, today().year + 1):
            try:
                day = datetime.strptime(f"{dates[1]} {year}", "%b %d %Y").date()
            except ValueError:
                continue
            if today() - timedelta(days=14) <= day <= today() + timedelta(days=185):
                break
        else:
            continue
        venue = re.search(r'<span class="font-sans text-ui text-ink-soft">(.*?)</span>', row, re.S)
        title = plain(link[2])
        place = plain(venue[1]) if venue else ""
        row_markup = row
        row = listing(source, title, day.isoformat(), plain(dates[2]), place,
                      category(title + " " + place), url=link[1])
        outgoing = re.search(r'<a href="([^"]+)"[^>]+data-track-event="outbound_click"', row_markup)
        if row:
            row["outbound_url"] = plain(outgoing[1]) if outgoing else ""
            yield row


def month(source, body, plain):
    days = re.split(r'<a aria-label="view [^"]+ in the agenda"[^>]*href="/\?date=(\d{4}-\d{2}-\d{2})"[^>]*>', body)
    for day, markup in zip(days[1::2], days[2::2]):
        markup = markup.split('more →</a>')[0]
        for time, path, title in re.findall(r'<span class="font-mono text-\[9\.5px\][^"]*">(.*?)</span>\s*(?:<span[^>]*>.*?</span>\s*)?<a[^>]*href="(/e/\d+)"[^>]*>(.*?)</a>', markup, re.S):
            yield listing(source, plain(title), day, plain(time), url=path)


def parks(source, body, plain):
    ns = {"event": "http://www.nycgovparks.org/eventsrss_ns/"}
    for item in ElementTree.fromstring(body).findall("./channel/item"):
        field = lambda name: item.findtext(name, "", ns)
        title = plain(field("title"))
        venue = plain(field("event:location") or field("event:parknames"))
        day = field("event:startdate")
        time = field("event:starttime")
        start_time = parse_clock(time)
        end_day = field("event:enddate") or day
        end_time = parse_clock(field("event:endtime"))
        start = local_timestamp(f"{day}T{start_time}").isoformat() if day and start_time else ""
        end = local_timestamp(f"{end_day}T{end_time}").isoformat() if end_day and end_time else ""
        row = listing(source, title, day, time, venue, category(field("event:categories"), "Outdoors & nature"),
                      free="free" in field("event:categories").lower().split(" | "),
                      url=field("link").replace("http://", "https://", 1), start=start, end=end if end > start else "")
        if row:
            row["description"] = plain(field("description"))
            row["address"] = "New York, NY" if venue else ""
            row["rsvp"] = bool(field("registration_url"))
            row["ticket_url"] = field("registration_url")
            if row["free"]:
                row["price_state"] = "free"
            yield row


def jsonld(source, body, plain):
    def walk(value):
        if isinstance(value, list):
            for item in value:
                yield from walk(item)
        if isinstance(value, dict):
            yield value
            for item in value.values():
                yield from walk(item)

    for markup in re.findall(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', body, re.S | re.I):
        try:
            data = json.loads(markup)
        except ValueError:
            continue
        for node in walk(data):
            types = node.get("@type", [])
            if isinstance(types, str):
                types = [types]
            start = node.get("startDate", "")
            title = node.get("name", "")
            if not isinstance(start, str) or not isinstance(title, str) or not start or not any(
                isinstance(value, str) and value.endswith("Event") for value in types
            ) or str(node.get("eventStatus", "")).endswith(("EventCancelled", "EventPostponed")):
                continue
            place = node.get("location", "")
            venue = place.get("name", "") if isinstance(place, dict) else place if isinstance(place, str) else ""
            try:
                first = local_timestamp(start)
                last = local_timestamp(node["endDate"]) if isinstance(node.get("endDate"), str) else None
            except ValueError:
                continue
            url = node.get("url")
            row = timed_listing(source, plain(title), first, last, plain(venue) if isinstance(venue, str) else "",
                                category(title, source.get("category", "")), node.get("isAccessibleForFree") is True,
                                url if isinstance(url, str) else "", all_day=len(start) == 10)
            if row:
                address = place.get("address", "") if isinstance(place, dict) else ""
                if isinstance(address, dict):
                    address = ", ".join(str(address.get(key) or "") for key in ("streetAddress", "addressLocality", "addressRegion", "postalCode"))
                offers = node.get("offers") or []
                offers = [offers] if isinstance(offers, dict) else offers
                prices = [str(offer["price"]) for offer in offers if isinstance(offer, dict) and offer.get("price") is not None]
                paid = any(re.fullmatch(r"[1-9]\d*(?:\.\d+)?", price) for price in prices)
                free = bool(prices) and all(re.fullmatch(r"0(?:\.0+)?", price) for price in prices)
                desc = plain(node.get("description", "")) if isinstance(node.get("description"), str) else ""
                row.update(description=desc, address=address if isinstance(address, str) else "",
                           online=str(node.get("eventAttendanceMode", "")).endswith("OnlineEventAttendanceMode")
                           or isinstance(place, dict) and place.get("@type") == "VirtualLocation",
                           price_state="paid" if paid else "free" if free or node.get("isAccessibleForFree") is True else "unknown",
                           price_terms=("$" + prices[0]) if prices else "",
                           rsvp=bool(re.search(r"registration (?:is )?required|rsvp required", desc, re.I)),
                           ticket_url=next((offer.get("url", "") for offer in offers if isinstance(offer, dict) and offer.get("url")), ""),
                           availability="Sold out" if offers and all(isinstance(offer, dict) and
                               str(offer.get("availability", "")).endswith("SoldOut") for offer in offers) else "")
                yield row


PARSERS = {"tribe": tribe, "bkcm": bkcm, "neighborhood": neighborhood, "month": month, "parks": parks, "jsonld": jsonld}


def met(source, body, plain):
    decoder = json.JSONDecoder()
    for encoded in re.findall(r'self\.__next_f\.push\((\[.*?\])\)</script>', body, re.S):
        frame = json.loads(encoded)
        if len(frame) < 2 or not isinstance(frame[1], str):
            continue
        content = frame[1]
        for match in re.finditer(r'\{"aceId":', content):
            try:
                event, _ = decoder.raw_decode(content[match.start():])
                first = local_timestamp(event["startDate"])
                last = local_timestamp(event["endDate"]) if event.get("endDate") else None
            except (KeyError, ValueError):
                continue
            row = timed_listing(source, plain(event["title"]), first, last,
                                event.get("buildingName", "The Met"),
                                category(" ".join(event.get("searchCategories") or []), "Arts & culture"),
                                event.get("paid") == "free", event.get("url") or "")
            if row:
                raw_price = " ".join(str(event.get(k) or "") for k in ("ticketPricing", "admission", "price", "ticketPrice", "fee"))
                row.update(description=plain(event.get("description") or event.get("teaser") or event.get("shortDescription") or event.get("teaserText") or ""),
                           address="Manhattan, New York" if "met" in row["venue"].lower() else "",
                           price_terms=raw_price.strip(), rsvp=event.get("ticketRequired") is True,
                           price_state="free" if event.get("paid") == "free" else "paid" if event.get("isPaid") else "unknown")
                yield row


def lincoln(source, body, plain):
    for block in re.split(r'<div class="event-with-image-and-description\b', body)[1:]:
        link = re.search(r'<h2 class="event-title">\s*<a href="([^"]+)">(.*?)</a>', block, re.S)
        date_label = re.search(r'<h4 class="event-date-in-details">\s*([A-Za-z]+ \d+) at ([^<]+)</h4>', block)
        if not link or not date_label:
            continue
        for year in (today().year - 1, today().year, today().year + 1):
            try:
                day = datetime.strptime(f"{date_label[1]} {year}", "%B %d %Y").date()
            except ValueError:
                continue
            if today() - timedelta(days=7) <= day <= today() + timedelta(days=185):
                break
        else:
            continue
        venue = re.search(r'more-venue-info">.*?<a[^>]*>(.*?)</a>', block, re.S)
        yield listing(source, plain(link[2]), day.isoformat(), plain(date_label[2]),
                      plain(venue[1]) if venue else "Lincoln Center", url=link[1])


PARSERS.update({"met": met, "lincoln": lincoln})


def squarespace(source, body, plain):
    data = json.loads(body)
    if not any(isinstance(data.get(key), list) for key in ("upcoming", "past")):
        raise ValueError("No Squarespace event collections found")
    for event in [*data.get("upcoming", []), *data.get("past", [])]:
        start = event.get("startDate")
        end = event.get("endDate")
        if not isinstance(start, (int, float)) or not event.get("fullUrl"):
            continue
        first = datetime.fromtimestamp(start / 1000, NY).replace(microsecond=0)
        last = datetime.fromtimestamp(end / 1000, NY).replace(microsecond=0) if isinstance(end, (int, float)) else None
        title = plain(event.get("title", ""))
        venue = (event.get("location") or {}).get("addressTitle") or source["name"]
        tags = " ".join((event.get("tags") or []) + (event.get("categories") or []))
        row = timed_listing(source, title, first, last, plain(venue), category(tags + " " + title),
                            False, event["fullUrl"])
        if row:
            location = event.get("location") or {}
            row.update(description=plain(event.get("body") or event.get("excerpt") or ""),
                       address=", ".join(value for key in ("addressLine1", "addressLine2")
                                         if (value := location.get(key))),
                       online=bool(re.search(r"\b(?:zoom talk|virtual event|online only)\b", title, re.I)))
            yield row


PARSERS["squarespace"] = squarespace


def dated_paragraphs(source, body, plain):
    """Read calendar pages that use bold weekday/month/day labels."""
    date_pattern = re.compile(
        r"([A-Za-z]+),\s+([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,\s*(\d{4}))?:?",
        re.I,
    )
    time_pattern = re.compile(
        r"(?<!\d)(\d{1,2}(?::\d{2})?)\s*(am|pm)?\s*[-–—]\s*(\d{1,2}(?::\d{2})?)\s*(am|pm)\b",
        re.I,
    )
    current = today()
    for label, content in re.findall(r"<p\b[^>]*>\s*<strong\b[^>]*>(.*?)</strong>(.*?)</p>", body, re.S | re.I):
        match = date_pattern.fullmatch(plain(label))
        if not match:
            continue
        weekday, month, number, explicit_year = match.groups()
        for year in ([int(explicit_year)] if explicit_year else range(current.year - 1, current.year + 2)):
            try:
                day = datetime.strptime(f"{month[:3]} {number} {year}", "%b %d %Y").date()
            except ValueError:
                continue
            if day.strftime("%a").lower() == weekday[:3].lower() and (
                current - timedelta(days=35) <= day <= current + timedelta(days=366 if explicit_year else 120)
            ):
                break
        else:
            continue
        text = plain(content)
        times = time_pattern.search(text)
        title = re.split(r"\.\s+(?:Free|Tickets|RSVP)\b", text, maxsplit=1, flags=re.I)[0]
        free = bool(re.search(r"(?:^|[.!]\s*)Free(?:\s+(?:entry|admission))?(?:[.\s-]|$)", text, re.I))
        if times:
            title = re.sub(r"(?:\bfrom|[-–—])?\s*$", "", text[:times.start()]).strip()
            first_hour, first_meridiem, last_hour, last_meridiem = times.groups()
            last_clock = parse_clock(last_hour + last_meridiem)
            first_clock = parse_clock(first_hour + (first_meridiem or last_meridiem))
            if first_clock and last_clock:
                first = local_timestamp(f"{day}T{first_clock}")
                last = local_timestamp(f"{day}T{last_clock}")
                if not first_meridiem and last < first and first - last > timedelta(hours=6):
                    first -= timedelta(hours=12)
                if last < first:
                    last += timedelta(days=1)
                yield timed_listing(source, title, first, last, source["name"],
                                    category(title, "Community"), free, "")
                continue
        yield listing(source, title, day.isoformat(), venue=source["name"], topic=category(title, "Community"), free=free)


def ical(source, body, plain):
    """Read dated occurrences from an iCalendar feed."""
    unfolded = re.sub(r"\r?\n[ \t]", "", body)
    events = re.findall(r"^BEGIN:VEVENT\r?\n(.*?)^END:VEVENT\b", unfolded, re.M | re.S)

    def get_text(value):
        return re.sub(r"\\([,;\\nN])", lambda match: " " if match[1].lower() == "n" else match[1], value)

    def parse_stamp(value, options):
        if re.fullmatch(r"\d{8}", value):
            return datetime.strptime(value, "%Y%m%d").replace(tzinfo=NY), True
        utc = value.endswith("Z")
        value = value.removesuffix("Z")
        stamp = datetime.strptime(value, "%Y%m%dT%H%M%S")
        zone = "UTC" if utc else next((option[5:].strip('"') for option in options if option.startswith("TZID=")), NY.key)
        return stamp.replace(tzinfo=ZoneInfo(zone)).astimezone(NY), False

    for body in events:
        fields = {}
        for line in body.splitlines():
            key, separator, value = line.partition(":")
            if separator:
                name, *options = key.split(";")
                fields[name] = (value, options)
        if "DTSTART" not in fields or fields.get("STATUS", ("",))[0] == "CANCELLED":
            continue
        try:
            first, all_day = parse_stamp(*fields["DTSTART"])
            last = parse_stamp(*fields["DTEND"])[0] if "DTEND" in fields else None
        except (ValueError, KeyError):
            continue
        title = get_text(fields.get("SUMMARY", ("",))[0])
        place = get_text(fields.get("LOCATION", (source["name"],))[0])
        url = fields.get("URL", ("",))[0]
        if today() - timedelta(days=35) <= first.date() <= today() + timedelta(days=366):
            yield timed_listing(source, title, first, last, place, category(title, "Community"), False, url, all_day)


def skint(source, body, plain):
    """Import individually dated picks from the skint's RSS roundups."""
    from email.utils import parsedate_to_datetime

    weekdays = dict(zip(("mon", "tue", "wed", "thu", "fri", "sat", "sun"), range(7)))
    day_name = r"(?:mon(?:day)?|tue(?:s|sday)?|wed(?:s|nesday)?|thu(?:rs|rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)"
    prefix = re.compile(rf"(?:►\s*)?(?:sponsored:\s*)?({day_name}(?:\s*\+\s*{day_name})*)(?:\s+(.+?))?:\s*$", re.I)
    for item in ElementTree.fromstring(body).findall("./channel/item"):
        header = item.findtext("title", "")
        header_date = re.search(r"\b(\d{1,2})/(\d{1,2})\b", header)
        if not header_date:
            continue
        try:
            published = parsedate_to_datetime(item.findtext("pubDate", "")).date()
            month, day = map(int, header_date.groups())
            anchor = min((date(year, month, day) for year in range(published.year - 1, published.year + 2)),
                         key=lambda value: abs(value - published))
        except (ValueError, TypeError):
            continue
        article = item.findtext("link", source["url"])
        content = item.findtext("{http://purl.org/rss/1.0/modules/content/}encoded", "")
        for row in re.findall(r"<p\b[^>]*>(.*?)</p>", content, re.S | re.I):
            bold = re.search(r"<b\b[^>]*>(.*?)</b>", row, re.S | re.I)
            if not bold:
                continue
            match = prefix.fullmatch(plain(row[:bold.start()]))
            if not match:
                continue
            day_labels, times = match.groups()
            times = (times or "").strip("()")
            if re.match(r"^(?:thru|through|onward)\b", times, re.I):
                continue
            title = plain(bold[1])
            details = plain(row[bold.end():])
            free = bool(re.search(r"(?:[,;:]\s*|^\s*)(?:free(?: admission| entry)?)(?:\s*\(|[.!;>,]|$)", details, re.I))
            clock_match = re.match(r"(\d{1,2}(?::\d{2})?\s*[ap]m)\b", times, re.I)
            for label in re.split(r"\s*\+\s*", day_labels):
                offset = (weekdays[label[:3].lower()] - anchor.weekday()) % 7
                day_value = anchor + timedelta(days=offset)
                first_clock = parse_clock(clock_match[1]) if clock_match else ""
                start = local_timestamp(f"{day_value}T{first_clock}").isoformat() if first_clock else ""
                yield listing(source, title, day_value.isoformat(), times, topic=category(title, "Arts & culture"),
                              free=free, url=article, start=start)


PARSERS["skint"] = skint


def archdiocese(source, body, plain):
    for row in re.findall(r'<article class="event-card"[^>]*>(.*?)</article>', body, re.S):
        link = re.search(r'event-card__title">\s*<a href="([^"]+)">(.*?)</a>', row, re.S)
        label = re.search(r'event-card__date">(.*?)</div>', row, re.S)
        if not link or not label:
            continue
        raw = " ".join(plain(label[1]).split())
        match = re.match(r"([A-Za-z]+ \d{1,2}, \d{4})(?: at (.*))?", raw)
        if not match:
            continue
        title = plain(link[2])
        try:
            day = datetime.strptime(match[1], "%B %d, %Y").date()
        except ValueError:
            continue
        times = match[2] or ""
        first, _, last = times.partition(" - ")
        start_clock, end_clock = parse_clock(first), parse_clock(last)
        if start_clock:
            start = local_timestamp(f"{day}T{start_clock}")
            end = local_timestamp(f"{day}T{end_clock}") if end_clock else None
            yield timed_listing(source, title, start, end, "", "Community", False, plain(link[1]))
        else:
            yield listing(source, title, day.isoformat(), times, url=plain(link[1]))


def parish_bulletin(source, text, bulletin_url, *, reference=None):
    reference = reference or today()
    day = None
    for page in text.split("\f"):
        section = re.search(r"This Week at St\.? Joe[’']s(.*)", page, re.S | re.I)
        if not section:
            continue
        for line in section[1].splitlines():
            line = " ".join(line.split())
            date_line = re.fullmatch(r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\s*,\s*([A-Za-z ]+?)\s*(\d{1,2})\s*(?:st|nd|rd|th)?", line, re.I)
            if date_line:
                weekday, month, number = date_line.groups()
                day = None
                for year in (reference.year - 1, reference.year, reference.year + 1):
                    try:
                        candidate = datetime.strptime(f"{month.replace(' ', '')} {number} {year}", "%B %d %Y").date()
                    except ValueError:
                        continue
                    if candidate.strftime("%A").lower() == weekday.lower() and abs((candidate - reference).days) <= 35:
                        day = candidate
                        break
                continue
            title, separator, time = line.partition("|")
            if not (day and separator and title.strip()):
                continue
            title = re.sub(r"\s+([’'])", r"\1", title.strip())
            time = re.sub(r"\s*:\s*", ":", time.strip())
            start_clock = parse_clock(time)
            start = local_timestamp(f"{day}T{start_clock}").isoformat() if start_clock else ""
            yield listing(source, title, day.isoformat(), time, source["name"], url=bulletin_url, start=start)


def cathedral_sundays(source, listings):
    current = today()
    for offset in range(-7, 183):
        day = current + timedelta(days=offset)
        if day.weekday() != 6 or not (day.day <= 7 or 15 <= day.day <= 21):
            continue
        if any(event["date"] == day.isoformat() and re.search(
            r"st\.? patrick.*young adult.*mass|young adult.*mass.*st\.? patrick",
            event["title"] + " " + event["venue"], re.I,
        ) for event in listings):
            continue
        first = local_timestamp(f"{day}T17:30")
        last = local_timestamp(f"{day}T19:30")
        yield timed_listing(source, "St. Patrick’s Cathedral Young Adult Mass & Social", first, last,
                            "St. Patrick’s Cathedral", "Community", False, "")


PARSERS["archdiocese"] = archdiocese


def nyc_for_free(source, body, plain):
    for row in re.split(r'(?=<div[^>]+role="listitem")', body)[1:]:
        link = re.search(r'<a href="(/events/[^"]+)" class="events_list-card\b', row)
        if not link:
            continue
        attributes = dict(re.findall(r'([\w-]+)="([^"]*)"', row.split(">", 1)[0]))
        title = plain(attributes.get("title", ""))
        venue = plain(attributes.get("address", ""))
        topic = category(attributes.get("category", "") + " " + title)
        free = not re.search(r"\$\s*[1-9]\d*", title)
        occurrences = re.search(r'event-data="occurrences"[^>]*>([^<]*)</div>', row)
        sessions = []
        if occurrences and occurrences[1].strip():
            sessions = re.findall(r"(\d{4}-\d{2}-\d{2})\|([\d:]+)\|([\d:]*)", occurrences[1])
        else:
            start = attributes.get("start-date", "")
            end = attributes.get("end-date", "")
            if end and end != start:
                continue
            try:
                day = datetime.strptime(start, "%B %d, %Y").date().isoformat()
            except ValueError:
                continue
            sessions.append((day, parse_clock(attributes.get("start-time", "")),
                             parse_clock(attributes.get("end-time", ""))))
        for day, start, end in sessions:
            try:
                first = local_timestamp(f"{day}T{start}") if start else None
                last = local_timestamp(f"{day}T{end}") if end else None
            except ValueError:
                continue
            if first:
                yield timed_listing(source, title, first, last if last and last >= first else None,
                                    venue, topic, free, link[1])
            else:
                yield listing(source, title, day, venue=venue, topic=topic, free=free, url=link[1])


PARSERS["nyc_for_free"] = nyc_for_free


def espn_schedule(source, body, plain):
    current = today()
    for game in json.loads(body)["events"]:
        competition = next(iter(game.get("competitions", [])), {})
        status = competition.get("status", {}).get("type", {})
        if status.get("name") in {"STATUS_CANCELED", "STATUS_CANCELLED", "STATUS_POSTPONED"}:
            continue
        try:
            start = local_timestamp(game["date"])
        except (KeyError, ValueError):
            continue
        if not current - timedelta(days=7) <= start.date() <= current + timedelta(days=366):
            continue
        title = plain(game.get("name") or game.get("shortName", ""))
        place = competition.get("venue") or {}
        venue = plain(place.get("fullName", ""))
        url = next((link["href"] for link in game.get("links", []) if "href" in link), "")
        if game.get("timeValid") is False:
            event = listing(source, title, start.date().isoformat(), "Time TBD", venue, "Sports", url=url)
        else:
            event = timed_listing(source, title, start, None, venue, "Sports", False, url)
        if event and game.get("id"):
            event["id"] = f'{source["id"]}-{game["id"]}'
            address = place.get("address") or {}
            event["address"] = ", ".join(str(address.get(key) or "") for key in ("city", "state", "zipCode"))
            yield event


PARSERS["espn_schedule"] = espn_schedule
