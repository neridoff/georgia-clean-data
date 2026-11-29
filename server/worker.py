#!/usr/bin/env python3
# Runs every 15 minutes from cron on the server: reads the current carbon
# intensity for zone GE into history.json and archive.json (one reading per hour, filed under
# the hour the API says the value belongs to; the latest value for an hour
# wins) and pushes the change to GitHub.
#
# Same job as fetch.js, which GitHub Actions used to run: its schedule
# skipped most runs from 2026-11-11 on.
#
# The API key comes from ELECTRICITYMAPS_TOKEN in the .env file next to the
# repository clone (mode 600, never committed). Setup: server/README.md.

import json
import os
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

ZONE = "GE"
KEEP_HOURS = 60 * 24  # 60 days, like fetch.js
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = os.path.join(REPO, "history.json")
ARCHIVE = os.path.join(REPO, "archive.json")  # every reading, never trimmed: for statistics
ENV = os.path.join(os.path.dirname(REPO), ".env")


def git(*args):
    subprocess.run(["git", "-C", REPO, *args], check=True, capture_output=True, text=True)


def iso(d):
    # Same shape as JavaScript's toISOString(): 2026-11-29T07:00:00.000Z
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{d.microsecond // 1000:03d}Z"


def parse(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def hour_key(d):
    return iso(d.replace(minute=0, second=0, microsecond=0))


def token():
    with open(ENV) as f:
        for line in f:
            name, _, value = line.strip().partition("=")
            if name == "ELECTRICITYMAPS_TOKEN" and value:
                return value
    raise SystemExit(f"ELECTRICITYMAPS_TOKEN is not set in {ENV}")


def number(x):
    # 74.0 → 74, so the file matches what JSON.stringify wrote before
    return int(x) if float(x).is_integer() else x


def load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def save(path, points):
    with open(path, "w") as f:
        f.write(json.dumps(points, indent=1, ensure_ascii=False) + "\n")


def main():
    git("pull", "--rebase", "--quiet")

    req = urllib.request.Request(
        f"https://api.electricitymaps.com/v3/home-assistant?zone={ZONE}",
        headers={"auth-token": token(), "User-Agent": "georgia-clean-worker"},
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        data = json.load(res)
    d = data.get("data") or {}
    if data.get("status") != "ok" or not isinstance(d.get("carbonIntensity"), (int, float)):
        raise SystemExit(f"Unexpected answer: {json.dumps(data)[:200]}")

    now = datetime.now(timezone.utc)
    fossil = d.get("fossilFuelPercentage")
    reading = {
        # data.datetime: the hour the value belongs to. Early in an hour the
        # API still returns the previous one.
        "time": hour_key(parse(d["datetime"]) if d.get("datetime") else now),
        "fetchedAt": iso(now),
        "intensity": number(d["carbonIntensity"]),
        "carbonFree": number(round(100 - fossil, 1)) if isinstance(fossil, (int, float)) else None,
    }

    history = load(FILE)
    # The archive starts as a copy of history.json and then only grows.
    archive = load(ARCHIVE) if os.path.exists(ARCHIVE) else list(history)
    cutoff = now - timedelta(hours=KEEP_HOURS)
    history = [p for p in history if p["time"] != reading["time"] and parse(p["time"]) >= cutoff]
    archive = [p for p in archive if p["time"] != reading["time"]]
    for points in (history, archive):
        points.append(reading)
        points.sort(key=lambda p: p["time"])
    save(FILE, history)
    save(ARCHIVE, archive)

    git("add", "history.json", "archive.json")
    if subprocess.run(["git", "-C", REPO, "diff", "--cached", "--quiet"]).returncode:
        git("commit", "--quiet", "-m", f"Reading {reading['time'][:13]}:00Z")
        try:
            git("push", "--quiet")
        except subprocess.CalledProcessError:
            git("pull", "--rebase", "--quiet")
            git("push", "--quiet")
    print(f"{iso(now)} {reading['time']}: {reading['intensity']} g/kWh, "
          f"{reading['carbonFree']}% carbon-free ({len(history)} hours, {len(archive)} archived)")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        sys.exit(f"{iso(datetime.now(timezone.utc))} git {' '.join(e.cmd[3:])} failed: {e.stderr.strip()}")
    except Exception as e:
        sys.exit(f"{iso(datetime.now(timezone.utc))} {type(e).__name__}: {e}")
