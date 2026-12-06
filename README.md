# Contract Hub

Self-hosted hub for a single contract: timesheet and timer, PAYG pay tracking, tasks, notes and meeting notes, contacts, links, files, search and backups. Python/Flask + SQLite.

## Image

Every push to `main` builds `ghcr.io/ydorb-design/contract-hub` (linux/amd64) with GitHub Actions and tags it `latest` and `sha-<commit>`.

## Running

Use `compose.yaml` with the values from `env-template.txt`. Data lives in the `/data` volume.

## Starter content

Contract-specific starter content is deliberately not in this repo or the image. Either put `starter.json` in the data folder before first run (it auto-imports into an empty hub), or upload it from **Settings > Starter content**.
