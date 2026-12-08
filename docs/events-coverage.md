# Events coverage and verification

The [source inventory](../source_index.json) has each source’s official or discovery URL, category, geography, verification state, and last manual check. **Event sources → Source inventory** in the dashboard opens the current build’s version with each adapter’s latest status and fetched count. An empty result from a recognized calendar is distinct from an unavailable feed. Import totals include fetched dates outside the current week and entries withheld by the publication rules.

## Working direct sources

| Area | Working source URLs |
| --- | --- |
| Neighborhood arts | [440 Gallery events](https://440gallery.com/events), [440 Gallery current exhibition](https://440gallery.com/exhibitions/current), [Ortega y Gasset Projects](https://www.oygprojects.com/) |
| Neighborhood theater | [Theater Mitu](https://theatermitu.org/) and its linked presenter schedules for [JaWa](https://utrfest.org/program/jawa/) and [Milkman Zero](https://utrfest.org/program/milkman-zero/), [Gallery Players box office](https://www.tickettailor.com/events/galleryplayers) |
| NYC theater | [La MaMa Now Playing](https://lamama.org/now-playing/), [59E59 Theaters](https://www.59e59.org/shows/), [Irish Repertory Theatre](https://irishrep.org/) |
| NYC museums | [The Met](https://www.metmuseum.org/events), [Whitney](https://whitney.org/events), [Museum of the City of New York](https://www.mcny.org/events), [The Bronx Museum](https://bronxmuseum.org/events/), [Staten Island Museum](https://www.statenislandmuseum.org/events/) |
| Writing | [Shut Up & Write! NYC](https://www.meetup.com/shutupandwritenyc/events/calendar/), [Brooklyn Public Library Park Slope](https://www.bklynlibrary.org/locations/park-slope) and three additional branch pages, [Pete’s Candy Store calendar](https://www.petescandystore.com/calendar) |

[Park Slope Windsor Terrace Artists](https://www.artspswt.com/exhibits) exposes a working calendar with no upcoming listings in this check. The snapshot also preserves the separate parish and young-adult source configuration in `sources.json`. It has no religious entries in the new source index.

The library and meetup importers use confirmed occurrences. Pete’s calendar confirms individual dates for Silent Writing Happy Hour in Williamsburg. No general-interest writers’ drinks meetup or confirmed free writing event was found in Park Slope, South Slope, or Gowanus during the review.

## Pending and partial coverage

- The Old Stone House exhibition and events pages returned unusable HTML shells. Arts Gowanus’s official programming hub and its presenter links are verified leads. The importer still needs reliable occurrence details for those listings.
- The New York Historical and Brooklyn Museum’s main public-program pages returned HTTP 403. The Historical’s store events page loaded and covers retail events only. Queens Museum returned an HTML shell. The Morgan and Guggenheim remain unverified in this inventory.
- Whitney and La MaMa import only the confirmed occurrences supported by their adapters. MoMA, Frick, Neue Galerie, and AMNH have reachable official program or calendar pages, with import adapters pending. New York Writers Coalition could not be fetched. Gotham Writers and A Community of Writers did not supply a confirmed eligible upcoming NYC meeting in this check.
- The [NYC Open Data museum directory](https://data.cityofnewyork.us/Recreation/MUSEUM/fn6f-htvy) listed 130 places, including nine on Staten Island, eight in the Bronx, and twelve across its Queens locality labels. The [DCLA directory](https://www.nyc.gov/site/dcla/cultural-funding/links-to-cultural-institutions.page) was checked separately. These inventories identify places. Official calendar coverage beyond the named institutions is still incomplete.
- The Museum of Chinese in America timed out on this snapshot. Its existing source is still configured.
- Screening uses documented source text and pattern checks. Missing full details can withhold otherwise relevant events. Venue mapping uses explicitly recognized neighborhoods, venue names, and NYC addresses. Some records only have a borough, and unknown neighborhoods can be omitted. Cards use text. Cancelled entries are retained in private review data and excluded from ordinary results.

## All Calendars NYC comparison

The 30-day window was **December 8, 2026 through January 6, 2027**, New York time. The comparison covered the dashboard’s existing allcalendars.nyc feeds for Gowanus, East Village, Long Island City, and citywide picks. Match candidates were deduplicated by date, normalized title, start time, and same venue or same source URL. A duplicate claim required agreement with a direct source on the venue. Counts are conservative because aliases and unstructured venue strings may prevent matches.

| Scope or outcome | Direct occurrences | All Calendars NYC candidates |
| --- | ---: | ---: |
| Park Slope + nearby | 31 | 32 still unverified |
| Other NYC | 780 | 22 still unverified and 2 matched duplicates |
| Venue geography unverified | 18 | 322 still unverified and 17 ineligible |
| Total | 829 | 395 candidates |

The two duplicates were separate dates of **Low Impact Bodyweight Circuit Training**. The rules automatically confirmed zero unique All Calendars rows for publication. Of the 376 remaining candidates, 87 lacked a venue, 109 had no outbound listing link, and none had verified official admission terms in the imported data. The 17 ineligible candidates included the excluded adult-entertainment venue and affinity programming.

Spot checks show what **discovery coverage** we would lose by removing the source. Organizer pages confirm [DJ Ruggy at Royal Palms](https://www.royalpalmsbrooklyn.com/events-calendar/2026/12/11/dj-ruggy) and [SPATIAL 027 × MESH in Gowanus](https://new-ear.org/2026/11/06/spatial-027-x-mesh-tommy-martinez-x-jazmin-jazzy-romero/), plus [Sertab Erener at Drom](https://dromnyc.com/event/sertab-erener/) and [A Christmas Carol at The Secret Theatre](https://www.secrettheatre.com/shows-events/a-christmas-carol). These are sampled leads checked separately from the automated counts. The official Ortega y Gasset page dates [The Tower](https://www.oygprojects.com/the-tower) to September 12–November 1, conflicting with the December aggregator lead. [5-50 Gallery’s](https://www.5-50gallery.com/) posted **Thieves** run ended November 22. The active report counted 239 eligible NYC sports occurrences from direct schedules, so ESPN already covers that broader feature.

**Recommended role:** keep allcalendars.nyc for discovery and use organizers’ or venues’ pages to confirm candidates. That preserves leads in neighborhoods and categories the direct adapters miss while avoiding stale dates and unverified prices. The four integrations are still configured.

## Reproducing the checks

- `python -m unittest discover -s tests -v` checks written price and Writers classification rules, venue routing, audience and content screening, and source provenance.
- `python build_pages.py --legacy` rebuilds the served data and prints the current comparison. `python server.py audit /tmp/events-review.json` writes a private, local review file with per-record decisions. That file belongs outside the repository.
- Browser checks used the actual dashboard and a controlled fixture. They covered the local Writers + Free only empty state, restoring paid and unknown-price events, a conditional museum admission case, writer-to-writer social eligibility, excluded cards, combined type and date filters, an actual MITU580 performance in Gowanus, grouped performance dates, and mobile overflow.
