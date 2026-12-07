# Security deployment checklist

This source package intentionally excludes operational SQLite databases, backups, generated reports, ANPR images, and Python bytecode.

Before starting the service:

1. Copy `.env.example` to `.env` or export the variables through the service manager.
2. Set a unique `ROADMONITOR_SECRET_KEY` of at least 32 random bytes.
3. Set `ROADMONITOR_INITIAL_ADMIN_PASSWORD` before the first database initialization.
4. Run `setup_database.py` once, then run `run.py`.
5. Use HTTPS and set `ROADMONITOR_COOKIE_SECURE=1`.
6. Configure a secret in the ANPR settings and send it as `X-Webhook-Secret`.
7. Restrict the Teltonika port with a firewall/VPN and register every IMEI before connecting a device.
8. Never commit `.db`, backups, reports, tokens, or `.env` files.
9. Rotate any Telegram token that has ever been stored in a public repository.

The ANPR webhook and Teltonika receiver are data-ingestion surfaces. They should remain behind a reverse proxy/firewall and should be rate-limited in production.
