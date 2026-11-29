"""Transactional, checksum-verified PostgreSQL migration runner."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path


class MigrationDriftError(RuntimeError):
    """Raised when an applied migration no longer matches its recorded checksum."""


def apply_migrations(dsn: str, directory: Path | None = None) -> list[str]:
    """Apply ordered SQL migrations exactly once, atomically with their ledger entry."""
    try:
        import psycopg
    except ImportError as exc:
        raise RuntimeError("install the 'postgres' extra to run database migrations") from exc

    migration_dir = directory or Path(__file__).resolve().parents[1] / "database" / "migrations"
    applied: list[str] = []
    with psycopg.connect(dsn, autocommit=False) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(731904221)")
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    migration_name TEXT PRIMARY KEY,
                    checksum_sha256 CHAR(64) NOT NULL,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            )
        connection.commit()

        for path in sorted(migration_dir.glob("*.sql")):
            sql = path.read_text(encoding="utf-8")
            checksum = hashlib.sha256(sql.encode("utf-8")).hexdigest()
            with connection.transaction():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_xact_lock(731904221)")
                    cursor.execute(
                        "SELECT checksum_sha256 FROM schema_migrations WHERE migration_name = %s",
                        (path.name,),
                    )
                    row = cursor.fetchone()
                    if row:
                        if row[0].strip() != checksum:
                            raise MigrationDriftError(f"applied_migration_changed:{path.name}")
                        continue
                    cursor.execute(sql)
                    cursor.execute(
                        """
                        INSERT INTO schema_migrations (migration_name, checksum_sha256)
                        VALUES (%s, %s)
                        """,
                        (path.name, checksum),
                    )
            applied.append(path.name)
    return applied


def main() -> None:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL is required")
    for migration in apply_migrations(dsn):
        print(f"applied: {migration}")


if __name__ == "__main__":
    main()
