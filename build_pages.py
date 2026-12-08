"""Build a static Pages site with event snapshots for both calendars."""
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from server import ROOT, build_boards


def build(destination, legacy=False):
    scopes = ("local", "nyc")
    boards, inventory, comparison, _ = build_boards()
    feeds = [boards[scope] for scope in scopes]

    for scope, feed in zip(scopes, feeds):
        if feed["status"] != "live" or not feed["events"]:
            raise SystemExit(f"No fresh {scope} listings. Keeping the previous deployment.")

    public = ROOT / "public"
    if not legacy:
        shutil.copytree(public, destination, dirs_exist_ok=True, ignore=shutil.ignore_patterns("data"))
    index = (public / "index.html").read_text()
    index = index.replace('<html lang="en">', '<html lang="en" data-static-feed="./data/">', 1)
    if legacy:
        index = index.replace('href="./style.css"', 'href="./public/style.css"')
        index = index.replace('src="./app.js"', 'src="./public/app.js"')
        index = index.replace('data-static-feed="./data/"', 'data-static-feed="./public/data/"')
    (destination / "index.html").write_text(index)
    data = (public if legacy else destination) / "data"
    data.mkdir(exist_ok=True)
    timestamp = datetime.now(timezone.utc).isoformat()
    (data / "source-index.json").write_text(json.dumps({"generatedAt": timestamp, "sources": inventory}, ensure_ascii=False, indent=2) + "\n")
    print("All Calendars NYC comparison: " + json.dumps(comparison, ensure_ascii=False))
    for scope, feed in zip(scopes, feeds):
        payload = {key: feed[key] for key in ("status", "events", "sources")}
        payload["generatedAt"] = timestamp
        (data / f"{scope}.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
        print(f"Published {len(feed['events'])} {scope} listings")


if __name__ == "__main__":
    if sys.argv[1:] == ["--legacy"]:
        build(ROOT, legacy=True)
    else:
        build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "_site")
