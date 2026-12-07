# -*- coding: utf-8 -*-
"""راه‌انداز یکپارچه RoadMonitor: مهاجرت DB، scheduler و Teltonika TCP + Flask."""
import os, threading, sqlite3, subprocess, sys
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))
DB_PATH = os.environ.get("ROADMONITOR_DB_PATH", os.path.join(BASE_DIR, "roadmonitor.db"))

from migrate_production import migrate


def ensure_base_database():
    """Create the base and feature schemas before production-only migration."""
    conn = sqlite3.connect(DB_PATH)
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.close()
    required = {"users", "projects", "settings", "machines", "gps_points"}
    if not required.issubset(tables):
        print("[setup] Base database is missing; initializing it first...")
        subprocess.check_call([sys.executable, os.path.join(BASE_DIR, "setup_database.py")])
        tables = required

    # A source-only checkout starts with the base schema only. Apply the
    # project's idempotent feature migrations in dependency order once.
    feature_tables = {"work_patterns", "analyzed_stops", "telegram_settings", "roles", "alert_rules", "anpr_events", "machine_type_settings"}
    if not feature_tables.issubset(tables):
        scripts = [
            "migrate_work_patterns.py", "migrate_v2.py", "migrate_v3.py",
            "migrate_v4.py", "migrate_v5.py", "migrate_v6.py", "migrate_v7.py",
            "migrate_v8.py", "migrate_v9.py", "migrate_v10.py", "migrate_v11.py",
            "migrate_v12.py",
        ]
        for script in scripts:
            subprocess.check_call([sys.executable, os.path.join(BASE_DIR, script)])


def main():
    ensure_base_database()
    migrate()
    from teltonika_server import start_server
    t = threading.Thread(target=start_server, name="teltonika-server", daemon=True)
    if os.environ.get("ROADMONITOR_DISABLE_TELTONIKA") != "1":
        t.start()
    from main import app
    host = os.environ.get("ROADMONITOR_HOST", "0.0.0.0")
    port = int(os.environ.get("ROADMONITOR_PORT", "5050"))
    try:
        from waitress import serve
        print(f"🚀 Starting production server (Waitress) on http://{host}:{port}")
        serve(app, host=host, port=port, threads=8)
    except ImportError:
        print(f"⚠️ Waitress not installed, falling back to Flask dev server on http://{host}:{port}")
        app.run(host=host,
            port=int(os.environ.get("PORT", os.environ.get("ROADMONITOR_PORT", "5050"))),
            debug=False, use_reloader=False)

if __name__ == "__main__":
    main()
