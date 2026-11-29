# Server worker

`worker.py` collects the readings instead of GitHub Actions, whose schedule
skipped most runs from 2026-11-11 on. It runs every 15 minutes from cron on
the `ostatok` server (user `deploy`) and pushes `history.json` here.

- `history.json`: the last 60 days, read by the widgets.
- `archive.json`: every reading since 2026-10-30, never trimmed (~1 MB a
  year), for statistics. Same format.

Layout on the server:

```
/opt/georgia-clean/
  repo/        clone of this repository (pulls itself before each run)
  .env         ELECTRICITYMAPS_TOKEN=…   (mode 600, never committed)
  worker.log   one line per run
```

Repository access: a deploy key with write access to this repository only,
`~/.ssh/georgia_clean_deploy` (GitHub → Settings → Deploy keys → "ostatok worker").

Cron (`crontab -l` as `deploy`):

```
2,17,32,47 * * * * flock -n /opt/georgia-clean/.lock python3 /opt/georgia-clean/repo/server/worker.py >> /opt/georgia-clean/worker.log 2>&1
```

Check it: `tail /opt/georgia-clean/worker.log`. Run once by hand:
`python3 /opt/georgia-clean/repo/server/worker.py`.

`fetch.js` and the workflow stay as a manual fallback: Actions → Hourly
reading → Run workflow.
