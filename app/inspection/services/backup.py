"""Online SQLite backup (no downtime), used by `manage.py backup_db` and the API."""
import sqlite3
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.utils import timezone


def create_backup(keep=30):
    """Copy the database to DATA_DIR/backup/ and keep the newest `keep` copies."""
    dst_dir = Path(settings.DATA_DIR) / "backup"
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst_path = dst_dir / f"inspection_{timezone.localtime():%Y%m%d_%H%M%S}.sqlite3"

    connection.ensure_connection()      # reuse Django's own SQLite connection
    dst = sqlite3.connect(dst_path)
    try:
        with dst:
            connection.connection.backup(dst)
    finally:
        dst.close()

    for old in sorted(dst_dir.glob("inspection_*.sqlite3"))[:-keep]:
        old.unlink()
    return dst_path
