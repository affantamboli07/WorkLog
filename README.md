# WorkLog — Employee Management System

A lightweight, server-rendered daily work-log system built with **Python 3.12+ / Django 5.2**, Bootstrap 5, and PostgreSQL (SQLite in development). No JavaScript framework and no frontend build step.

## Features

### Employees & interns
- Personal dashboard: time-aware greeting, today's entry status, monthly stats, recent entries, and mentor card (for interns).
- Record one entry per day: date (no future dates), title, description, hours spent (`0.5`–`24.0`).
- Save as **draft**, **submit for approval**, or withdraw a submitted entry back to draft.
- Edit or delete own entries — approved entries are locked (read-only).
- Filter own entries by status (`all` / `DRAFT` / `SUBMITTED` / `APPROVED`) with pagination.
- Update profile and change password.

### Admins
- Admin dashboard: active users, pending approvals (with one-click approve), who hasn't logged today, and recent audit activity.
- All-logs view with filters by employee, status, date range, and text search.
- User management: create Admin / Employee / Intern accounts, assign mentors to interns, edit details, activate/deactivate accounts (never yourself).
- Reports: per-employee totals for any date range, with Excel-friendly UTF-8 CSV export (with BOM).
- Django admin at `/django-admin/` including read-only `AuditLog` inspection.

## Quick start (development)

```powershell
uv sync
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver
```

Open <http://127.0.0.1:8000/>.

## Running tests and checks

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe manage.py check
```

## Configuration (environment variables)

| Variable | Default | Notes |
|---|---|---|
| `SECRET_KEY` | insecure dev key | **Required in prod**, ≥ 50 chars, must not start with `django-insecure` |
| `DATABASE_URL` | SQLite `db.sqlite3` | **Required in prod**; e.g. `postgres://user:pass@host:5432/worklog` |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | **Required in prod**, comma-separated |
| `TIME_ZONE` | `UTC` | Any IANA time zone |
| `DEBUG` | `False` (`True` in `dev.py`) | Never enable in prod |
| `SECURE_SSL_REDIRECT` | `True` in prod | Set `False` only for HTTP-only local smoke tests |

## Deployment

- **Docker:** `docker build -t worklog .` then run with `SECRET_KEY`, `DATABASE_URL`, and `ALLOWED_HOSTS`.
- **Render:** Push to GitHub and deploy via the included `render.yaml` Blueprint.
- **Manual Linux / PaaS:** Use `Procfile` or run `migrate`, `collectstatic`, and `gunicorn config.wsgi:application`.
