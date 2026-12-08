"""Venue, admission, and publication rules for the in-person boards."""
import re
import unicodedata
from collections import Counter
from datetime import timedelta
from urllib.parse import urlsplit

from feeds import parse_clock, today

LEGACY_RELIGIOUS = {"st-joseph-gv", "archny-young-catholics", "st-patricks-young-adults"}
AGGREGATED = {"sloper", "gowanus", "east-village", "lic", "nyc-picks", "the-skint", "nyc-for-free"}
LOCAL = {"Park Slope", "South Slope", "Gowanus"}
NEIGHBORHOODS = {
    "Park Slope": r"\bpark slope\b|\b440 (?:6th|sixth) av|\bold stone house\b",
    "South Slope": r"\bsouth (?:park )?slope\b|\bgallery players\b|\b199 14th st",
    "Gowanus": r"\bgowanus\b|\broyal palms shuffleboard club\b|\bmitu580\b|\b580 sackett\b|\bforever brewing\b|\bwild east brewing\b",
    "Prospect Heights": r"\bprospect heights\b|\bbrooklyn museum\b",
    "Windsor Terrace": r"\bwindsor terrace\b",
    "Williamsburg": r"\bwilliamsburg\b|\bbrooklyn art haus\b|\bpete.s candy store\b",
    "Brooklyn Heights": r"\bbrooklyn heights\b",
    "Ditmas Park": r"\bditmas park\b|\bbad therapy\b",
    "Bushwick": r"\bbushwick\b",
    "Clinton Hill": r"\bclinton hill\b",
    "Long Island City": r"\blong island city\b",
    "Astoria": r"\bastoria\b|\bqed\b",
    "Forest Hills": r"\bforest hills\b|\bazal coffee\b",
    "East Village": r"\beast village\b|\bla mama\b",
    "Harlem": r"\bharlem\b|adam clayton powell|\bthe africa center\b",
    "Midtown East": r"\b59e59\b",
    "Washington Heights": r"\bmet cloisters\b",
    "Flushing": r"\bciti field\b",
    "Concourse": r"\byankee stadium\b",
    "Upper East Side": r"\bupper east side\b|\bthe met fifth avenue\b|\bneue galerie\b|\bamerican irish historical society\b",
    "Upper West Side": r"\bupper west side\b|\blincoln center\b|\bmuseum of natural history\b",
    "Chelsea": r"\bchelsea\b|\birish rep(?:ertory)?\b|\bscott mclucas\b",
    "Midtown": r"\bmidtown\b|\b455 5th ave\b|\bmadison square garden\b",
    "Greenwich Village": r"\bgreenwich village\b",
    "Downtown Brooklyn": r"\bdowntown brooklyn\b|\bbarclays center\b",
}
BOROUGHS = re.compile(r"\b(manhattan|brooklyn|queens|(?:the )?bronx|staten island|new york)\b", re.I)
NYC_ZIP = re.compile(r"\b(?:10[01]\d{2}|103\d{2}|104\d{2}|11[0-4]\d{2}|116\d{2})\b")
EXCLUDED = {
    "Adult entertainment": r"gentlemen[’']?s club|strip club|sugardaddy[’']?s|\bstripp(?:er|ing)\b|sexually explicit|graphic sexual|erotic (?:show|performance)|\bburlesque\b|\bsex show\b|overtly sexual|vulgar (?:comedy|content)",
    "Explicit spectacle": r"graphic (?:gore|violence)|extreme gore|gruesome spectacle|grotesque spectacle|blood[- ]soaked spectacle",
    "Affinity-group programming": r"(?:women|woman|female|lgbtq\w*|queer|trans)\s*[-'’ ]*(?:only|centered|centred|writers?[’']?\s+(?:group|circle|mixer))|\bwomen[’']s\s+(?:writing|group|meetup|mixer|circle|workshop|network)|\b(?:queer|lgbtq\w*\+?|trans)\s+(?:writing group|writers?\b|group|mixer|meetup|affinity|social|happy hour|community night)|(?:specifically |exclusively )?for (?:lgbtq\w*|queer|trans) (?:people|writers|adults|participants)|(?:open |exclusively )?for women only",
    "Political organizing or advocacy": r"\b(?:protest|political rally|protest rally|campaign rally|partisan organizing|electoral organizing|canvass(?:ing)? for|racial justice (?:rally|organizing|workshop|training)|anti-racism (?:training|workshop)|democratic socialists|left-wing (?:advocacy|organizing))\b",
}
WRITING = re.compile(r"\b(?:writing (?:group|circle|sprint|workshop|session|happy hour|meetup|meet-up|office hours)|free[ -]?write|write[ -]?in|shut ?up\s*(?:&|and)\s*write|manuscript (?:critique|feedback|workshop)|peer feedback|co[- ]writing|(?:poetry|fiction|nonfiction|memoir|screenwriting|playwriting) workshop|writers?[’']? (?:drinks|mixer|happy hour|social)|literary mixer|meet (?:other|fellow) writers|feedback on your (?:writing|manuscript)|work on your (?:writing|manuscript))\b", re.I)
CONDITIONS = re.compile(r"\b(?:with (?:paid |museum )?admission|included (?:in|with) (?:paid |museum )?admission|(?:museum |general )?admission (?:is )?required|members?[ -]only|(?:free|complimentary) (?:admission )?for (?:members?|(?:nyc |new york )?residents)|residents[ -]only|(?:a )?(?:minimum |one[ -]drink |two[ -]drink )purchase (?:is )?required|(?:one|two)[ -]drink (?:minimum|required)|required purchase|(?:minimum|required) donation|donation (?:is )?required|(?:pay|what) you wish with a minimum)\b", re.I)
FREE = re.compile(r"\b(?:free (?:admission|entry|to attend|for everyone|for all|with (?:rsvp|registration)|and open to (?:all|the public))|admission (?:is )?free|no (?:required )?(?:admission )?(?:fee|charge)|no purchase necessary|(?:a )?(?:voluntary|optional) donation|(?:suggested|recommended) donation[s]?\b.{0,60}\b(?:optional|not required|\$0))\b", re.I)
PAID = re.compile(r"(?:\b(?:admission|tickets?|registration|cost|price)\s*(?:from|start(?:s|ing)? at|are|is|:)?\s*\$[1-9]\d*|^\$[1-9]\d*(?:\.\d{2})?(?:\b|$))", re.I)


def normalized(value):
    chars = unicodedata.normalize("NFKD", value.casefold())
    return re.sub(r"[^a-z0-9]", "", chars)


def location(event):
    raw = ", ".join(str(event.get(field) or "") for field in ("venue", "address", "neighborhood", "borough"))
    if re.search(r"\b(?:hoboken|newark|jersey city|east rutherford|elmont|long island, ny)\b|\bNJ\b", raw, re.I):
        return "", False
    for name in ("South Slope", "Gowanus", "Park Slope", *(key for key in NEIGHBORHOODS if key not in LOCAL)):
        if re.search(NEIGHBORHOODS[name], raw, re.I):
            return name, True
    borough = BOROUGHS.search(raw)
    if borough:
        return borough[0].title(), True
    if NYC_ZIP.search(raw):
        return "", True
    return "", False


def event_types(event):
    categories = [label for label in event.get("categories", []) if label != "Writers"]
    title = event["title"]
    text = " ".join([title, event.get("description", ""), event.get("audience", "")])
    if WRITING.search(text):
        categories.append("Writers")
    if event.get("kind") == "performance" or re.search(r"\b(?:one-act play|off-broadway|stage play|theater production|theatre production|puppet show)\b", title, re.I):
        categories.extend(["Theater", "Arts & culture"])
    if not categories and re.search(r"\b(?:gallery|exhibition|artist talk|film screening|opening reception|museum|(?:public|poetry|literary) reading|author (?:talk|appearance|signing)|book launch|book club)\b", title, re.I):
        categories.append("Arts & culture")
    return list(dict.fromkeys(categories))


def admission(event):
    terms = event.get("price_terms", "").strip()
    if not event.get("official"):
        return "unknown", ""
    evidence = " ".join([terms, event["title"], event.get("description", "")])
    conditional = CONDITIONS.search(evidence)
    if conditional:
        context = re.split(r"(?<=[.!?])\s+|\n", evidence)
        return "conditional", (terms or next((line for line in context if conditional[0].lower() in line.lower()), conditional[0]))[:220]
    state = event.get("price_state")
    if state in {"paid", "conditional"}:
        return state, terms
    if PAID.search(terms) or PAID.search(event["title"]):
        return "paid", terms or event["title"]
    if state == "free" or FREE.search(evidence) or re.fullmatch(r"free|\$0(?:\.00)?", terms, re.I):
        return "free", terms
    return "unknown", terms


def eligibility(event, source, is_nyc):
    subject = " ".join(str(event.get(field) or "") for field in ("title", "venue", "organizer", "audience", "description", "advisories"))
    text = event.get("description", "")
    if event.get("online") or re.search(r"\b(?:zoom link to be provided|this (?:event|talk|program|workshop) (?:is|will be) (?:held )?online|join us for the online|exclusively online)\b", text, re.I) or re.search(r"\b(?:online only|virtual only|zoom only|online event|virtual workshop|online workshop|online write[- ]in)\b", event["title"] + " " + event.get("venue", ""), re.I):
        return "ineligible", "Online-only event"
    if event.get("cancelled"):
        return "ineligible", "Cancelled or postponed"
    for reason, pattern in EXCLUDED.items():
        if re.search(pattern, subject, re.I):
            return "ineligible", reason
    if source.get("id") in LEGACY_RELIGIOUS:
        return "eligible", ""
    if not is_nyc:
        return "unknown", "NYC venue or neighborhood unverified"
    if source.get("format") == "espn_schedule" or event.get("reviewed"):
        return "eligible", ""
    if event.get("detail_required") or not event.get("official") or len(event.get("description", "").strip()) < 45:
        return "unknown", "Full organizer description or advisories unavailable"
    return "eligible", ""


def match_key(event):
    start = (event.get("start") or "")[11:16] or parse_clock(re.split(r"[–—-]", event.get("time", ""), 1)[0])
    return event["date"], normalized(event["title"]), start


def prepare(event, source):
    event = dict(event)
    event["official"] = event.get("official", source["id"] not in AGGREGATED)
    event["organizer"] = event.get("organizer") or source["name"]
    event["categories"] = event_types(event)
    state, terms = admission(event)
    event.update(price_state=state, price_terms=terms, free=state == "free")
    neighborhood, in_city = location(event)
    decision, reason = eligibility(event, source, in_city)
    event.update(neighborhood=neighborhood, in_city=in_city, decision=decision, review_reason=reason)
    return event


def public_event(row):
    keys = ("id", "title", "date", "time", "venue", "categories", "free", "url", "source", "start", "end",
            "neighborhood", "price_state", "price_terms", "rsvp", "ticket_url", "series", "kind", "end_date",
            "availability", "cancelled", "sourceIds", "organizer")
    return {key: row[key] for key in keys if key in row}


def _index(rows):
    index = {}
    for row in rows:
        key = match_key(row)
        same_title = index.setdefault(key, [])
        venue = normalized(row["venue"])
        duplicate = next((other for other in same_title if venue and venue == normalized(other["venue"])
                          or row["url"] == other["url"]), None)
        if duplicate is None:
            same_title.append(dict(row, sourceIds=[row["source"]]))
            continue
        if row["source"] not in duplicate["sourceIds"]:
            duplicate["sourceIds"].append(row["source"])
        duplicate["categories"] = list(dict.fromkeys(duplicate["categories"] + row["categories"]))
        if duplicate["price_state"] == "unknown" and row["price_state"] != "unknown":
            duplicate.update(price_state=row["price_state"], price_terms=row["price_terms"], free=row["free"])
    return [row for group in index.values() for row in group]


def review_board(raw, sources):
    registry = {source["id"]: source for source in sources}
    candidates = [prepare(row, registry[row["source"]]) for row in raw if row["source"] in registry]
    candidates.sort(key=lambda row: not row["official"])
    board = _index(row for row in candidates if row["decision"] == "eligible")
    board.sort(key=lambda row: (row["date"], match_key(row)[2], row["title"].lower()))
    return board, candidates


def compare_calendars(candidates):
    start, end = today().isoformat(), (today() + timedelta(days=29)).isoformat()
    aggregated = {"gowanus", "east-village", "lic", "nyc-picks"}
    window = [row for row in candidates if start <= row["date"] <= end or
              (row["date"] < start <= row.get("end_date", "") and row.get("kind") == "exhibition")]
    direct = [row for row in window if row["source"] not in AGGREGATED and row["decision"] == "eligible"]
    # A comparator match needs the same occurrence and corroboration for the venue.
    direct_keys = {(match_key(row), normalized(row["venue"])) for row in direct if row["venue"]}
    unique, duplicates, excluded, unverified = [], [], [], []
    breakdown = {}
    def segment(row):
        geography = ("Park Slope + nearby" if row["neighborhood"] in LOCAL else
                     "Other NYC" if row["in_city"] else "Unverified venue")
        matched = [label for label in ("Writers", "Theater", "Arts & culture", "Sports") if label in row["categories"]]
        return geography + " / " + (matched[0] if matched else "Other or unclassified")
    def tally(row, status):
        breakdown.setdefault(segment(row), Counter())[status] += 1
    for row in _index(direct):
        tally(row, "direct")

    for row in _index(candidate for candidate in window if candidate["source"] in aggregated):
        if row["decision"] == "ineligible":
            excluded.append(row)
            tally(row, "ineligible")
        elif (match_key(row), normalized(row["venue"])) in direct_keys:
            duplicates.append(row)
            tally(row, "duplicate")
        elif row["decision"] == "eligible":
            unique.append(row)
            tally(row, "unique")
        else:
            unverified.append(row)
            tally(row, "unverified")
    return {
        "start": start, "end": end, "breakdown": breakdown, "direct": len(_index(sorted(direct, key=lambda row: row["source"]))),
        "confirmed_unique": len(unique), "duplicates": len(duplicates), "ineligible": len(excluded),
        "unverified": len(unverified), "missing_venue": sum(not row["venue"] for row in unverified),
        "missing_verified_price": sum(row["price_state"] == "unknown" for row in unverified),
        "no_official_link": sum(not row.get("outbound_url") and urlsplit(row["url"]).hostname == "allcalendars.nyc" for row in unverified),
        "duplicate_examples": [row["title"] for row in duplicates[:5]],
        "unverified_examples": [row["title"] for row in unverified[:5]],
        "excluded_examples": [row["title"] for row in excluded[:3]],
    }
