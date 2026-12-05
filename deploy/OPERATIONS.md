# Render deployment

Use a Render Blueprint linked to the repository containing render.yaml. The blueprint requests one paid web service and a persistent disk mounted at /var/data. Enter WEB_USER, WEB_PASSWORD_1 and WEB_PASSWORD_2 as dashboard secrets. The blueprint generates SETUP_SECRET. Preserve this secret in your password manager. Restoring encrypted setup data requires the same key.

Open the service's HTTPS URL. Enter the username and both passwords. On first use, enter a library title, Telegram API ID, API hash and international phone number. Enter the Telegram login code and, when requested, the Telegram two-step verification password. Select a channel from the account's dialogs or enter its unique title, marked channel ID or @username. For duplicate names use the marked ID.

Add an authorized bot to the channel in Telegram and submit its token in the wizard. For a fresh private-channel peer, publish a test post while verification is running. Repeat for additional bots, then select Finish setup. The initial scan runs in the web service. Refresh catalogue starts a new scan and keeps the previous catalogue readable until completion. Uploaded files appear regardless of extension. Browser playback depends on the video container and codecs. Every indexed file can be downloaded.

The persistent disk holds portal.db and catalogue.db. portal.db contains encrypted setup data and hashes of browser session tokens. Login codes and Telegram two-step passwords are transient. Web login uses a secure browser-session cookie with a 24-hour server-side expiry. Changing any web login credential invalidates existing browser sessions on restart. Changing SETUP_SECRET requires recovering or replacing the encrypted setup state.

Use /healthz for Render health checks. /api/metrics requires an authenticated browser session. A deploy interrupts active streams on this single-instance service. Reopening the library after startup reuses the saved Telegram setup. A restart during an OTP challenge requires requesting a new code.

## Backup and recovery

Take consistent SQLite backups of both databases during a quiet period using SQLite's backup API, or stop all writers and copy the entire data directory with any sidecar files. Protect the backup and keep a separate backup of SETUP_SECRET. Restore both databases and the matching key together, preserving the current files separately. Verify the restored catalogue and portal with SQLite integrity_check before starting the application. Browser session records also belong to the backup. Rotate a web password after restoring to invalidate previously issued browser sessions.

## Existing installations

Portal setup uses its own encrypted Telegram sessions. An existing catalogue for the same channel can be reused when placed under DATA_DIR; complete the web wizard once to authorize the new sessions. The standalone python -m telegram_library.index and python -m telegram_library.provision commands use separate local session files. For a systemd installation, configure the same portal secrets in .env and serve the loopback app through an HTTPS reverse proxy.
