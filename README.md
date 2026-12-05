# Telegram Media Library

A private web library for browsing and downloading files and streaming browser-compatible videos from a Telegram channel. Sign in with a username and two passwords, connect Telegram through the setup wizard, and add a bot with access to your channel. Once indexing finishes, returning sessions go directly to the searchable catalogue.

## Deploy on Render

1. Push this repository to GitHub and select it when creating a Render Blueprint. The included [render.yaml](render.yaml) configures a paid web service and persistent storage at `/var/data`.
2. Set `WEB_USER`, `WEB_PASSWORD_1`, and `WEB_PASSWORD_2` as deployment secrets. Render generates `SETUP_SECRET` for this Blueprint. Preserve it with your backups.
3. Open the service's HTTPS URL and sign in. The wizard asks for the library title, Telegram API ID and hash, phone number, login code, and two-step verification password when enabled.
4. Select the channel. Add a bot with access to it, then finish setup to start indexing.

The catalogue and encrypted Telegram setup are stored on the persistent disk. See the [operations guide](deploy/OPERATIONS.md) for setup details, recovery, and backups.

## Local development

The test suite was verified with Python 3.14.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.lock
python -m pytest -q
```

To run the app, copy [.env.example](.env.example) to `.env`, set the three login variables, and generate a stable random `SETUP_SECRET` with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Start it with `python -m telegram_library`. It listens on loopback port 8080 by default. Use a local HTTPS reverse proxy for browser sign-in, which uses a secure cookie.

Tests use simulated Telegram clients and temporary databases. Live Telegram authorization and playback require a configured channel and bot.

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
