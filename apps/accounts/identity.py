"""Read-only helpers for centrally-synced company identities in ems.accounts_user."""

from django.db import connection


def _accounts_user_table() -> str:
    """Return schema-qualified table name on PostgreSQL and unqualified name on SQLite tests."""
    if connection.vendor == "postgresql":
        return "ems.accounts_user"
    return "accounts_user"


def get_synced_people() -> list[dict]:
    """Return all centrally-synced people in ems.accounts_user ordered by person_code."""
    table = _accounts_user_table()
    with connection.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT
                id,
                person_id,
                person_code,
                full_name,
                email,
                role,
                department,
                designation,
                phone,
                is_active,
                firebase_uid
            FROM {table}
            WHERE person_id IS NOT NULL
            ORDER BY person_code
            """
        )
        columns = [column[0] for column in cursor.description]
        return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]


def get_active_account(firebase_uid: str) -> dict | None:
    """Look up an active, centrally-synced account strictly by server-verified firebase_uid."""
    if not firebase_uid:
        return None
    table = _accounts_user_table()
    with connection.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT id, person_id, person_code, full_name, email, role
            FROM {table}
            WHERE firebase_uid = %s
              AND person_id IS NOT NULL
              AND is_active = true
            """,
            [firebase_uid],
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [column[0] for column in cursor.description]
        return dict(zip(columns, row, strict=True))
