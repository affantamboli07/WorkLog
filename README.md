# WorkLog - LMS-managed employee and intern work tracking

WorkLog is a Django 5.2 application with projects, phases, tasks, daily logs,
approvals and reports. Firebase Google sign-in authenticates existing approved
employees/interns. LMS People is the source of truth for profiles, roles and access.
There is no EMS signup, local password login or independent account administration.

Read [the integration and deployment guide](docs/CENTRAL_SIGN_IN.md) before setup.

## Setup

1. Install dependencies with `uv sync --frozen`.
2. Copy `.env.example` to a private `.env` and obtain values from the owner.
3. The owner configures Firebase Admin credentials on the backend host. Firebase
   web settings alone are insufficient for revocation checks.
4. Use the supplied private Supabase EMS connection and search path. Do not run
   migrations with the runtime account or rerun the standalone SQL snapshot.
5. Run `uv run python manage.py runserver` and open http://localhost:8000.

The LMS administrator must save a valid Google email and enable portal access
for the People profile. First sign-in binds its verified UID through the central
RPC; no account is created by the login endpoint. Administrator-specific EMS
identity mapping is separate; ordinary People profiles cannot grant admin access.

## Checks

```powershell
uv run pytest
uv run ruff check .
uv run python manage.py check --settings=config.settings.test
```

Tests use isolated SQLite memory, fake records and mocked remote identity services.
Production Google sign-in/domain/IAM configuration still requires a real approved
account test after deployment.

## Deployment

Use Docker, Render or Gunicorn with `config.settings.prod`, a strong SECRET_KEY,
approved ALLOWED_HOSTS and the existing Supabase connection. Runtime startup does
not apply migrations. The owner applies reviewed migrations separately. The
identity-field migration adopts columns already created by the central schema;
it creates them in a fresh isolated development database and preserves existing
values. TLS and the EMS search path remain configured in production settings.
