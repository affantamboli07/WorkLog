# LMS-controlled sign-in

WorkLog has no signup or local password login. LMS People creates, updates and
disables employee/intern accounts through the existing database synchronization.
Google sign-in can create a Firebase identity record, but it never creates or
approves an EMS account. Unregistered or disabled people cannot enter WorkLog.

## Required configuration

Use .env.example for names; keep real credentials out of Git and container images.
The deployment owner supplies DATABASE_URL for the existing private ems schema,
PGOPTIONS, SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY and the existing Firebase web
configuration. The Supabase key used for the RPC must be public/publishable, not
a service-role secret. Firebase Admin also needs backend credentials, supplied
by the owner using Application Default Credentials/GOOGLE_APPLICATION_CREDENTIALS
or FIREBASE_SERVICE_ACCOUNT_JSON. The JSON private key must never reach JavaScript.

Enable Google sign-in and authorize localhost/the deployment domain in the existing
Firebase project. Firebase emulators are intentionally rejected for this integration
with the central database. Use isolated fake data for local emulator experiments.

## Request flow

1. Google popup returns a Firebase ID token. Django verifies it with Firebase
   Admin including issuer, audience, verified email, Google provider and revocation.
2. Django calls Supabase ems_session() with that same token. Only the central RPC
   binds the Firebase UID to an already approved People record.
3. The existing synced WorkLog account must match the central person_id, UID,
   email, role and active status. No email fallback or local account creation occurs.
4. The secure Django session stores only the UID/email/authentication time, not
   the raw token. Each request reloads account state, rejects UID/email changes or
   access termination and checks Firebase account disablement/session revocation.
5. Availability failures deny protected requests with 503 rather than granting
   access or claiming that the user's credentials were invalid.

Profile details are read-only. Old local creation/edit/deletion/password/activation
routes return 403, password POST login returns 405, and /django-admin/ is unavailable.
Employee mentor lists are scoped to assigned interns. WorkLog project/log permissions
still apply; a trusted database connection does not enforce website-user permissions.

## Administrator accounts

This login path supports centrally provisioned employees/interns. The central RPC's
admin response has no People ID, and is deliberately not used to create/promote a
local administrator. Existing LMS administrators continue managing access in LMS.
A separate reviewed mapping is required before enabling EMS admin sign-in. Do not
solve this by restoring password authentication or manually changing account roles.

## Migrations and deployment

Migration accounts.0003 adopts existing centrally-created identity columns and
creates them normally in a fresh development database. It preserves existing
values and is intentionally irreversible. The deployment owner must apply/review
it using migration credentials; the runtime login cannot alter schema or write
the migration history. Do not run the old standalone SQL script. Startup no longer
executes migrate, and Render uses an owner-supplied Supabase connection instead of
creating a separate database. Production retains the base SSL/search-path options.

Install from pyproject/uv.lock (`uv sync --frozen`); Docker and Render include
Firebase Admin. Do not deploy a development .env or use the postgres owner account
as the runtime connection.

## Verification

Run `uv run pytest`, `uv run ruff check .`, and `uv run python manage.py check
--settings=config.settings.test`. Tests use SQLite memory and mocked Firebase/
central service responses. They do not prove real Google sign-in, network access,
Firebase IAM credentials or production domain configuration. Those require a real
approved account on the configured deployment. Test first login, invalid/unverified/
non-Google/disabled identities, account creation denial, UID changes, local password
denial, and central deactivation while signed in.
