# Telegram Streaming

Private single-admin media library. Website login uses WEB_USER, WEB_PASSWORD_1 and WEB_PASSWORD_2.

## Configure locally

Install Python dependencies, then run:

```sh
python -m pip install -r requirements.lock
python -m telegram_library.env_setup
```

Enter your Telegram API credentials, phone, verification code and optional 2FA password locally. Select a channel and enter comma-separated bot tokens. Add bots to the channel before running setup; private channels may require publishing a new post during bot verification. The script verifies access and writes .env atomically. Never commit or share .env: it contains account and bot session credentials.

## Deploy

Import the generated .env values into Render's Environment settings (not GitHub). Keep DATA_DIR=/var/data if a persistent disk is attached; otherwise use a writable directory. Keep the generated SETUP_SECRET stable. Start command: python -m telegram_library. The server automatically connects and indexes on startup. Sign in with the three WEB credentials. No browser Telegram authentication is needed. If a Telegram session expires, rerun local setup and replace the environment values. Changing channels requires a fresh catalogue database or separate DATA_DIR. Without a persistent disk the catalogue is rebuilt and website sessions may expire on restart.

Local browser access requires HTTPS because the website cookie is secure. Tests: python -m pytest -q.

## Browser-friendly playback copies

Install FFmpeg and FFprobe on your own machine. Find the original Telegram message ID from the final number in its post link. For example, for message ID 42, run:

```sh
python -m telegram_library.prepare_video "Film.mkv" 42
```

Upload the resulting `playback-42.mp4` to the same channel as a file and preserve its filename. The catalogue pairs the copy with message 42 and keeps the original as the download. If several copies exist, the latest is used. The tool copies compatible H.264 video and stereo AAC where possible and converts other streams as needed. It includes the first video and first audio track. Conversion runs on your machine.

The server checks for new posts approximately every five minutes while running and reconciles edits and deletions with a full scan approximately once per day. **Refresh catalogue** starts a full scan on demand.

## IMDb-linked metadata

Set `OMDB_API_KEY` in the Render service environment to enable movie and series metadata. The key stays on the server. The library uses [OMDb](https://www.omdbapi.com/), an independent IMDb-linked provider. Review the [terms](https://www.omdbapi.com/legal.htm) and [key limits](https://www.omdbapi.com/apikey.aspx) before enabling it. OMDb lists its free key at 1,000 requests per day and its content under CC BY-NC 4.0.

Including the release year or IMDb ID in the filename improves matching. For an ambiguous or incorrect match, set `IMDB_OVERRIDES` to a JSON mapping such as `{"42":"tt0133093"}`, where 42 is the original Telegram message ID. Playback and downloads work with metadata disabled or unavailable.


### V4.1 compatibility

Direct playback remains available. For unsupported audio, install FFmpeg locally and run:

```sh
python -m telegram_library.prepare_video movie.mkv 123 --audio-only
```

Replace 123 with the original Telegram message ID. Upload the resulting playback-123.mp4 to the same channel and refresh the catalogue. H.264/yuv420p video is copied unchanged, and unsupported audio tracks are converted to stereo AAC. For incompatible video omit --audio-only to allow full conversion. External player links are private bearer URLs, valid for four hours, revocable from the watch page, and invalidated on restart or logout. Avoid sharing or logging them. No live FFmpeg transcoding runs on Render.


### V6 administration and Docker

Open Settings → Admin dashboard to view worker health, indexing, stream counters, storage and uptime. All sessions and external links can be revoked. Application HTTP access logging is disabled to reduce bearer-link leakage; hosting proxies may still log URLs.

Docker: `docker build -t telegram-library .` then `docker run --env-file .env -p 8080:8080 -v telegram-data:/data -e DATA_DIR=/data telegram-library`. Use HTTPS via a reverse proxy for secure login cookies. Back up the data volume while the service is stopped, and keep the original .env separately in secure storage. Restore only to the same channel configuration. Do not expose the data volume publicly.
