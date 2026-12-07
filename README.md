# Park Slope Local

- **Park Slope** covers Park Slope and nearby Gowanus, with community calendars, venues, arts, markets, and local events.
- **NYC** covers selected events across the city. Search imported listings or open a targeted web search for a cultural institution.
- **Shared calendar** syncs saved events, groups, and notes across devices through Supabase. Anyone can add, edit, archive, or restore a plan without signing in. Export active plans as an `.ics` file for Apple Calendar, Google Calendar, or Outlook.

Both discovery views offer a weekly grid, a list view, highlights, and filters for source, event category, and free admission. Source pages remain the authority for last-minute changes and additional dates.

## Run locally

Use Python 3.10 or newer. No third-party Python packages are required. Install Poppler’s `pdftotext` command to include the St. Joseph’s parish bulletin.

```sh
python3 server.py
```

Open http://localhost:3000. Pass a port number to use another port.

## Add event sources

Add a record in `sources.json` with a unique `id`, a `name`, a public `url`, a `scope` of `local` or `nyc`, and a `format`.

- Use `tribe` with an optional `feed` URL when the venue publishes a WordPress Events Calendar JSON endpoint.
- Use `jsonld` when the public page embeds Schema.org `Event` records with start dates.
- Use `link` when a venue only provides a browseable page. It appears in Event sources and is available for targeted web search in NYC.
- Add a venue-specific parser in `feeds.py` for other supported public formats. Restart the app after changing the source file.

The server caches successful feed refreshes for 30 minutes. It keeps the last successful in-memory copy if a source is temporarily unavailable, with a bundled fallback for The Park Sloper. Use `python3 server.py snapshot` to refresh that fallback. Imported coverage depends on the sources' listing windows and published detail.

## GitHub Pages

The **Publish event calendar** workflow builds and deploys the site on pushes to `main`, every six hours, and on manual runs. Set **Settings → Pages → Build and deployment → Source** to **GitHub Actions** to use this workflow.

`python3 build_pages.py` builds the same static site into `_site/`. The build pulls the public event sources and writes separate JSON files for Park Slope and NYC. Each calendar loads its latest published snapshot. If either calendar has no fresh listings, the workflow keeps the previous deployment. The Python server remains available for local development.

Squarespace venues such as Forever Brewing can use `squarespace` with the public calendar's `?format=json` URL as the feed.

If Pages is still deploying from the root of `main`, `python3 build_pages.py --legacy` refreshes the checked-in entry page and snapshots. Commit the generated `index.html` and `public/data/` to publish that refresh. Scheduled refreshes use the GitHub Actions source.

Sources under `venue_sources/` are picked up automatically, without changing the Python adapters. The importer recognizes structured event pages, Squarespace event feeds, WordPress Events Calendar JSON feeds, explicitly dated iCalendar entries, and some pages with dated paragraphs. Other pages appear as website links. iCalendar recurrence rules are not expanded.

## Shared calendar database

The dashboard connects to the `park_slope_shared_events` table in PersonalProjectsandSuch using its public Supabase project reference and publishable key. Migrations in `supabase/migrations/` grant visitors access to read, add, and update the planner. Archive and restore preserve event rows. The calendar has no sign-in and all saved details are public.

Previous browser-only plans remain in local storage. **Publish local plans** copies them, including their notes and groups, after confirmation. Existing shared entries with the same event ID are kept.
