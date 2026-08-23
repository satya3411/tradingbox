import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


def _default_database_path() -> Path:
    home_dir = os.getenv("HOME")
    if home_dir and os.getenv("WEBSITE_SITE_NAME"):
        return Path(home_dir) / "data" / "tradingbox.db"

    return Path("tradingbox.db")


def _sqlite_database_url(path: Path) -> str:
    return f"sqlite:///{path.resolve().as_posix()}"


DATABASE_PATH = Path(os.getenv("CREDITS_DB_PATH", str(_default_database_path())))
DATABASE_URL = os.getenv("DATABASE_URL", _sqlite_database_url(DATABASE_PATH))

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False}
    if DATABASE_URL.startswith("sqlite")
    else {},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row

    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_user_columns() -> None:
    inspector = inspect(engine)
    if not inspector.has_table("users"):
        return

    columns = {column["name"] for column in inspector.get_columns("users")}
    dialect = engine.dialect.name

    with engine.begin() as connection:
        if "credits" not in columns:
            statement = (
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS credits INTEGER NOT NULL DEFAULT 0"
                if dialect == "postgresql"
                else "ALTER TABLE users ADD COLUMN credits INTEGER NOT NULL DEFAULT 0"
            )
            connection.execute(text(statement))

        if "email" not in columns:
            statement = (
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS email VARCHAR(255)"
                if dialect == "postgresql"
                else "ALTER TABLE users ADD COLUMN email VARCHAR(255)"
            )
            connection.execute(text(statement))

        if dialect == "postgresql":
            connection.execute(
                text(
                    """
                    UPDATE users
                    SET email = 'user_' || id::text || '@local.tradingbox'
                    WHERE email IS NULL OR btrim(email) = ''
                    """
                )
            )
            connection.execute(text("ALTER TABLE users ALTER COLUMN email SET NOT NULL"))
        else:
            connection.execute(
                text(
                    """
                    UPDATE users
                    SET email = 'user_' || id || '@local.tradingbox'
                    WHERE email IS NULL OR trim(email) = ''
                    """
                )
            )

        broker_columns = {
            "broker_user_id": "VARCHAR(80)",
            "broker_access_token": "VARCHAR(4096)",
            "broker_refresh_token": "VARCHAR(4096)",
            "broker_feed_token": "VARCHAR(4096)",
            "broker_token_updated_at": "TIMESTAMP",
        }
        for column_name, column_type in broker_columns.items():
            if column_name not in columns:
                statement = (
                    f"ALTER TABLE users ADD COLUMN IF NOT EXISTS {column_name} {column_type}"
                    if dialect == "postgresql"
                    else f"ALTER TABLE users ADD COLUMN {column_name} {column_type}"
                )
                connection.execute(text(statement))

        alert_columns = {
            "alert_email": "VARCHAR(255)",
            "alert_mobile": "VARCHAR(32)",
            "alert_send_email": "BOOLEAN NOT NULL DEFAULT TRUE"
            if dialect == "postgresql"
            else "INTEGER NOT NULL DEFAULT 1",
            "alert_send_mobile": "BOOLEAN NOT NULL DEFAULT FALSE"
            if dialect == "postgresql"
            else "INTEGER NOT NULL DEFAULT 0",
        }
        for column_name, column_type in alert_columns.items():
            if column_name not in columns:
                statement = (
                    f"ALTER TABLE users ADD COLUMN IF NOT EXISTS {column_name} {column_type}"
                    if dialect == "postgresql"
                    else f"ALTER TABLE users ADD COLUMN {column_name} {column_type}"
                )
                connection.execute(text(statement))

        connection.execute(
            text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email)")
        )


def initialize_database() -> None:
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS UserCredits (
                user_id TEXT PRIMARY KEY,
                credits_used INTEGER NOT NULL DEFAULT 0,
                last_reset TEXT NOT NULL,
                paid_credits INTEGER NOT NULL DEFAULT 0
            )
            """
        )

        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(UserCredits)").fetchall()
        }
        if "paid_credits" not in columns:
            connection.execute(
                "ALTER TABLE UserCredits ADD COLUMN paid_credits INTEGER NOT NULL DEFAULT 0"
            )
        if "purchased_credits" in columns:
            connection.execute(
                """
                UPDATE UserCredits
                SET paid_credits = purchased_credits
                WHERE paid_credits = 0
                  AND purchased_credits > 0
                """
            )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS PaymentEvents (
                provider TEXT NOT NULL,
                event_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (provider, event_id)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS AdvancedSignals (
                symbol TEXT PRIMARY KEY,
                elliott_levels TEXT NOT NULL,
                volatility_signal TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS ix_advanced_signals_updated_at
            ON AdvancedSignals (updated_at)
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                user_id INTEGER,
                alert_price REAL NOT NULL,
                direction TEXT NOT NULL CHECK(direction IN ('above', 'below')),
                status TEXT NOT NULL CHECK(status IN ('active', 'triggered')) DEFAULT 'active'
            )
            """
        )
        alert_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(alerts)").fetchall()
        }
        if "user_id" not in alert_columns:
            connection.execute("ALTER TABLE alerts ADD COLUMN user_id INTEGER")

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS ix_alerts_symbol_status
            ON alerts (symbol, status)
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS ix_alerts_user_status
            ON alerts (user_id, status)
            """
        )

    from app.models.models import User  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _ensure_user_columns()