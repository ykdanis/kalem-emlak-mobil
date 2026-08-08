import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "kalem_emlak.db"

MAX_FAILED_ATTEMPTS = 5
LOCK_MINUTES = 30


def _connect():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_security_database() -> None:
    with _connect() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                user_name TEXT NOT NULL DEFAULT '',
                user_role TEXT NOT NULL DEFAULT '',
                action TEXT NOT NULL,
                entity_type TEXT NOT NULL DEFAULT '',
                entity_id INTEGER,
                details TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS login_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL COLLATE NOCASE,
                role TEXT NOT NULL,
                success INTEGER NOT NULL DEFAULT 0,
                attempted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_login_attempts_user_time
            ON login_attempts(username, role, attempted_at)
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_audit_logs_created_at
            ON audit_logs(created_at)
            """
        )
        connection.commit()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_sqlite_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def get_lock_remaining_seconds(username: str, role: str) -> int:
    username = username.strip()
    if not username:
        return 0

    cutoff = (_utc_now() - timedelta(minutes=LOCK_MINUTES)).strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT success, attempted_at
            FROM login_attempts
            WHERE username = ?
              AND role = ?
              AND attempted_at >= ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (username, role, cutoff, MAX_FAILED_ATTEMPTS),
        ).fetchall()

    if len(rows) < MAX_FAILED_ATTEMPTS:
        return 0

    if any(bool(row["success"]) for row in rows):
        return 0

    newest = _parse_sqlite_time(rows[0]["attempted_at"])
    unlock_at = newest + timedelta(minutes=LOCK_MINUTES)
    remaining = int((unlock_at - _utc_now()).total_seconds())
    return max(0, remaining)


def record_login_attempt(username: str, role: str, success: bool) -> None:
    with _connect() as connection:
        connection.execute(
            """
            INSERT INTO login_attempts(username, role, success)
            VALUES (?, ?, ?)
            """,
            (username.strip(), role, 1 if success else 0),
        )
        connection.commit()


def log_event(
    user_id,
    user_name: str,
    user_role: str,
    action: str,
    entity_type: str = "",
    entity_id=None,
    details: str = "",
) -> None:
    try:
        with _connect() as connection:
            connection.execute(
                """
                INSERT INTO audit_logs(
                    user_id, user_name, user_role, action,
                    entity_type, entity_id, details
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    user_name or "",
                    user_role or "",
                    action,
                    entity_type or "",
                    entity_id,
                    details or "",
                ),
            )
            connection.commit()
    except sqlite3.Error:
        # Güvenlik kaydı ana işlemi bozmasın; yönetici panelinde hata görülebilir.
        pass


def load_audit_logs(limit: int = 300):
    safe_limit = max(1, min(int(limit), 1000))
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT id, user_id, user_name, user_role, action,
                   entity_type, entity_id, details, created_at
            FROM audit_logs
            ORDER BY id DESC
            LIMIT ?
            """,
            (safe_limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def load_customer_view_summary(limit_days: int = 30):
    safe_days = max(1, min(int(limit_days), 365))

    with _connect() as connection:
        summary_rows = connection.execute(
            """
            SELECT
                user_id,
                user_name,
                entity_id AS customer_id,
                details AS customer_name,
                DATE(created_at, 'localtime') AS view_date,
                COUNT(*) AS view_count,
                GROUP_CONCAT(
                    TIME(created_at, 'localtime'),
                    ', '
                ) AS view_times
            FROM audit_logs
            WHERE action = 'Müşteri görüntülendi'
              AND entity_type = 'Müşteri'
              AND created_at >= DATETIME(
                    'now',
                    ? || ' days'
              )
            GROUP BY
                user_id,
                user_name,
                entity_id,
                details,
                DATE(created_at, 'localtime')
            ORDER BY
                view_date DESC,
                view_count DESC,
                user_name COLLATE NOCASE,
                customer_name COLLATE NOCASE
            """,
            (f"-{safe_days}",),
        ).fetchall()

    return [dict(row) for row in summary_rows]


def load_customer_view_details(
    employee_id: int,
    customer_id: int,
    view_date: str,
):
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT
                id,
                user_id,
                user_name,
                entity_id AS customer_id,
                details AS customer_name,
                DATETIME(created_at, 'localtime') AS viewed_at
            FROM audit_logs
            WHERE action = 'Müşteri görüntülendi'
              AND entity_type = 'Müşteri'
              AND user_id = ?
              AND entity_id = ?
              AND DATE(created_at, 'localtime') = ?
            ORDER BY created_at ASC
            """,
            (
                employee_id,
                customer_id,
                view_date,
            ),
        ).fetchall()

    return [dict(row) for row in rows]


def mask_phone(value: str) -> str:
    raw = "".join(ch for ch in (value or "") if ch.isdigit())
    if len(raw) < 6:
        return value or ""
    return f"{raw[:4]} *** ** {raw[-2:]}"


def mask_email(value: str) -> str:
    value = value or ""
    if "@" not in value:
        return value
    local, domain = value.split("@", 1)
    visible = local[:2] if len(local) >= 2 else local[:1]
    return f"{visible}***@{domain}"
