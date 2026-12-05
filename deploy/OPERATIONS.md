# Deployment and recovery

Use the Render Blueprint and local environment setup described in the README. Import the generated environment into Render, keep SETUP_SECRET stable, and mount persistent storage at /var/data with DATA_DIR=/var/data. Never publish the environment or database backups. Use /healthz for liveness and /readyz for readiness. Deploys interrupt active streams.

## Backup

Stop the service or otherwise stop all database writers before making a coordinated backup. Run from a trusted shell with access to the data directory:

```sh
python -m telegram_library.backup /var/data /secure/backups/library-2026-12-05
```

The destination must not exist. The command creates verified SQLite snapshots of portal.db and catalogue.db, not media or environment secrets. Store the environment separately in encrypted storage. Backups contain private catalogue information and session records; protect access. This is manual tooling, not a scheduled backup service.

## Restore

Stop the service. Keep the existing data directory intact as a rollback copy. Verify both backup databases using SQLite integrity_check. Copy both snapshot files into a fresh data directory with no old WAL or SHM sidecars. Use the matching channel, SETUP_SECRET and environment configuration. Delete restored browser sessions before starting:

```sh
python -c "import sqlite3; c=sqlite3.connect('/var/data/portal.db'); c.execute('DELETE FROM sessions'); c.commit(); c.close()"
```

Start the service, verify readiness, sign in, check catalogue and history, then test playback and download. If recovery fails, stop the service and return to the previous directory. Metadata cache can be rebuilt. Do not restore over live databases.

## Release gate

- Python tests and frontend syntax checks pass.
- Verify mobile and desktop login, search, details, playback, seeking, native controls and external link revocation.
- Verify admin resource metrics and catalogue refresh.
- Verify a backup and restore on a separate test installation.
- Confirm Docker build and deployment readiness.
- Only mark stable after these checks. CI alone does not prove live playback.
