# Telegram Streaming

**Your Telegram channel. Your private cinema.**

A self-hosted media library that turns a Telegram channel into a browsable streaming experience. Discover films and series, resume playback, and download original uploads without storing a second copy of your video collection on the server.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Release](https://img.shields.io/badge/release-V7.1%20RC-555555)
![Docker](https://img.shields.io/badge/Docker-supported-2496ED?logo=docker&logoColor=white)

[Quick start](#quick-start) · [Deployment](#deployment) · [Playback](#library-and-playback) · [Operations](#administration-and-maintenance) · [CI results](https://github.com/JoyBoy6996/selfhost-telegram-videos/actions)

> **V7.1 — Production Stabilization:** single-administrator, private-use deployment. Automated checks have passed; live browser, deployment and recovery verification remain release gates.

## Features

| Area | Capabilities |
| --- | --- |
| Cinema library | Artwork-led dark interface, mobile navigation, grouped films, parts and episodes |
| Discovery | Search, sorting, quality/language/year filters, local favorites and watch history |
| Streaming | Telegram-backed HTTP range requests, bounded bot pool, original downloads |
| Player | Resume, seeking, speed, fullscreen, recovery and native controls |
| Compatibility | Optional local FFmpeg preparation and revocable external-player links |
| Metadata | TMDB, OMDb and manual IMDb matching |
| Administration | Indexing, worker health, RAM, CPU, media throughput and session revocation |
| Deployment | Local environment wizard, Render, Docker and manual SQLite backups |

## Architecture

```mermaid
flowchart LR
    Browser --> Portal[aiohttp portal]
    Portal --> DB[(SQLite)]
    Portal --> Pool[Telegram bot pool]
    Pool --> Channel[Private Telegram channel]
    Portal --> Metadata[TMDB / OMDb]
    CLI[Local setup CLI] --> Env[Private environment]
    Env --> Portal
```

Python, aiohttp, Telethon and SQLite power the backend. The frontend uses HTML, CSS and JavaScript. Original media remains in Telegram; local database storage holds catalogue and application state.

## Quick start

### Prerequisites

- Python 3.12 (recommended)
- Telegram account and API credentials from [my.telegram.org](https://my.telegram.org/)
- A channel and authorized bots created through BotFather

### Install and configure

```sh
git clone https://github.com/JoyBoy6996/selfhost-telegram-videos.git
cd selfhost-telegram-videos
python -m pip install -r requirements.lock
python -m telegram_library.env_setup
```

The local wizard requests Telegram credentials, phone verification, optional 2FA, channel and comma-separated bot tokens. It verifies access and writes `.env` atomically. Private channels may require a new post during bot verification.

> **Important:** Never commit or share the generated `.env` file. It contains sensitive account and bot session credentials.

## Configuration

Use the generated values and refer to [the environment example](.env.example).

| Variable | Purpose |
| --- | --- |
| `WEB_USER`, `WEB_PASSWORD_1`, `WEB_PASSWORD_2` | Website login credentials |
| `SETUP_SECRET` | Stable application secret |
| `TITLE` | Library name |
| `API_ID`, `API_HASH`, `SESSION_STRING` | Telegram user credentials and session |
| `CHANNEL_ID`, `CHANNEL_ACCESS_HASH` | Source channel |
| `BOT_TOKENS`, `BOT_SESSIONS` | Bot pool credentials and sessions |
| `TMDB_ACCESS_TOKEN` | Optional TMDB API Read Access Token (v4, without Bearer prefix) |
| `OMDB_API_KEY` | Optional OMDb API key |
| `IMDB_OVERRIDES` | Optional JSON mapping of message IDs to IMDb IDs |
| `MAX_STREAMS` | Concurrent stream limit, default 2 |
| `DATA_DIR` | Writable application data directory |

The two website passwords are not independent second-factor authentication. Use strong, unique credentials and HTTPS.

## Deployment

### Render

1. Create a web service from this repository or use [render.yaml](render.yaml).
2. Import the generated environment values into Render's Environment settings, not GitHub.
3. Build command: `pip install -r requirements.lock`.
4. Start command: `python -m telegram_library`.
5. Attach persistent storage at `/var/data` and set `DATA_DIR=/var/data` if using the supplied disk configuration.
6. Deploy, then sign in using the three WEB credentials.

Keep SETUP_SECRET stable. No browser Telegram OTP setup is required. If a Telegram session expires, rerun local setup and replace the environment values. Changing channels requires a separate data directory or fresh catalogue database.

### Docker

```sh
docker build -t telegram-library .
docker run --env-file .env -p 127.0.0.1:8080:8080 -v telegram-data:/data -e DATA_DIR=/data telegram-library
```

Use an HTTPS reverse proxy because login cookies require secure transport. The container runs as a non-root user. The environment file is excluded from the build context.

### Local server

```sh
python -m telegram_library
```

The default local address is 127.0.0.1:8080. Configure HTTPS for browser authentication.

## Library and playback

Open a movie to choose among available uploads, parts or episodes. Watch starts the selected file; Download preserves the original. Grouping and filters depend on filename conventions, so consistent titles, release years and episode markers help.

The player provides overlay controls, fullscreen, keyboard navigation and playback settings. Audio and subtitle selection depend on browser support. Version switching selects an uploaded file rather than adaptive bitrate streaming.

### Unsupported codecs

If a movie has no sound or cannot play, use an external player or prepare a compatible copy locally.

Install FFmpeg and FFprobe. Find the original Telegram message ID from the final number in its post link. For example:

```sh
python -m telegram_library.prepare_video "Film.mkv" 42 --audio-only
```

This preserves compatible H.264/yuv420p video and converts unsupported audio tracks to stereo AAC. Compatible stereo AAC is copied. Multiple audio tracks are retained separately. If the video is incompatible, omit --audio-only to allow H.264 conversion. The utility selects the first non-cover video stream and does not preserve subtitle tracks.

Upload the resulting `playback-42.mp4` to the same channel as a file, retaining its filename, then refresh the catalogue. The latest prepared copy is paired with the original message. Original downloads remain available.

No live FFmpeg transcoding runs on Render.

### External player

On the Watch page, expand playback compatibility, create an external link and paste it into VLC's Open Network Stream dialog. Links expire after at most four hours, require the issuing session to remain valid, and can be revoked. Treat them as private bearer credentials; hosting proxies may log URLs. Do not share them.

## Metadata

Set TMDB_ACCESS_TOKEN and/or OMDB_API_KEY to enable metadata. Keys stay server-side. Include release years or IMDb IDs in filenames to improve matching.

Use the movie details correction panel for a manual match, or configure persistent environment overrides, for example:

```json
{"42":"tt0133093"}
```

Check provider connectivity under Library settings. Playback and downloads do not require metadata.

Metadata provided by [TMDB](https://www.themoviedb.org/) and [OMDb](https://www.omdbapi.com/). This product uses the TMDB API but is not endorsed or certified by TMDB. Review provider terms and rate limits before use: [OMDb terms](https://www.omdbapi.com/legal.htm), [OMDb keys](https://www.omdbapi.com/apikey.aspx).

## Administration and maintenance

Open Settings → Admin dashboard ( /admin ) to view catalogue counts, indexing progress, bot worker health, stream counters, cooldowns, storage, uptime, process RAM/CPU, container memory where available, and media throughput. Media byte counters reset on restart and are not billing metrics. Maintenance actions include catalogue refresh and revoking sessions or external links.

The service is designed to check new posts approximately every five minutes and reconcile edits/deletions with periodic full scans. Refresh catalogue requests a full scan manually.

- /healthz — process liveness.
- /readyz — catalogue and bot readiness.
- Back up the data volume while the service is stopped; store the environment file separately and securely.
- Restore only with the matching channel configuration.
- Rotate exposed credentials and revoke sessions when needed.
- Application access logging is disabled to reduce bearer URL leakage; upstream proxy logs may still contain them.

### Database backups

Stop database writers before creating a coordinated snapshot. From a trusted shell with access to the data directory:

```sh
python -m telegram_library.backup /var/data /secure/backups/library-backup
```

The destination must not exist. The utility verifies both SQLite snapshots; it does not copy media or environment secrets. Keep backups private and store the environment separately in encrypted storage.

See [deployment and recovery instructions](deploy/OPERATIONS.md) for restoration and release checks.

## Development and verification

```sh
python -m compileall telegram_library
python -m pytest -q
```

The repository includes Python and frontend GitHub Actions workflows. Both passed for the Phase 6 release candidate. Check the latest workflow results before deployment. V7.1 includes Python tests, HTML contract checks and a JavaScript syntax workflow. Browser playback, Docker deployment, load testing and live recovery still require manual verification.

Known limitations: browser codec support, filename-based filters and grouping, browser-local favorites, no adaptive transcoding, no automatic backups, and history based on saved progress rather than a complete activity log.

## Release history

| Version | Focus |
| --- | --- |
| V1–V2 | Cinematic interface, metadata and local environment setup |
| V3 | Stability, indexing recovery and readiness |
| V3.1 | Movie versions, parts and series grouping |
| V4 | Advanced player and playback progress |
| V4.1 | Local audio conversion and external playback |
| V5 | Intelligent library, filters and history |
| V6 | Administration and Docker |
| V7 | Mobile-first cinematic visual overhaul |
| V7.1 | Bot recovery, security, playback, monitoring, frontend checks and backup tooling |

Use only media you are authorized to access and distribute.
