# Park Slope Local

A weekly neighborhood calendar for Park Slope, Brooklyn. Browse Monday through Sunday, switch between the week grid and a list, search venues and events, or filter by category and free admission. Highlights prioritize upcoming events, free admission, and a mix of categories.

## Run locally

Use Python 3.10 or newer. No packages are required.

```sh
python3 server.py
```

Open http://localhost:3000. Pass a port number to use a different port.

Listings come from [The Park Sloper](https://parksloper.com/events). The server refreshes the feed on demand at most every 30 minutes and shows cached listings if the source is unavailable. Coverage follows the source’s published listing window, and individual listings link back to the source for details and recurring dates. Use `python3 server.py snapshot` to update the bundled fallback.
